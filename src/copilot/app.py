"""FastAPI application: /healthz, POST /v1/chat, POST /v1/confirm/{plan_id}.

Uniform error shape: {"error": {"code": str, "message": str}, "correlation_id": str}.
AgentResult.to_dict() emits only non-empty fields.

Auth gate: when COPILOT_SERVICE_TOKEN is set both action endpoints require
  Authorization: Bearer <token>. Missing / wrong token → 401. When unset a
  loud startup WARNING is logged and requests are allowed through (dev mode).
"""

import hmac
import json
import logging
import re
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from copilot import admin_panel, llm, observability, trace
from copilot.trace_http import TraceMiddleware
from copilot import ext_routes, extension_admin, feedback_cases, ui_agent, ui_page_model
from copilot.principal import (
    Principal,
    PrincipalError,
    TokenRateLimiter,
    legacy_identity,
    make_resolve_principal,
    personal_identity,
    reject_ext_session_ref,
)
from copilot.actions import close_shared_adapter, init_shared_adapter
from copilot.auth import verify_user_token
from copilot.config import load_config, validate_config
from copilot.action_manifest import MAX_REQUEST_TOOLS, ManifestError, build_request_tools
from copilot.chain import MAX_TOOL_RESULTS, sanitize_tool_results
from copilot.ui_agent import (
    MAX_UI_TOOL_RESULTS,
    UI_TOOL_NAMES,
    DomSnapshotModel,
    UiChallengePage,
    UiOriginDenied,
    UiSnapshotError,
    count_ui_results,
    parse_snapshot,
)
from copilot.guardrails import hash_challenge, make_challenge_code
from copilot.history import sanitize_history
from copilot.dashboard import DASHBOARD_HTML
from copilot.graph import run_chat, run_confirm, run_revise
from copilot.knowledge import init_knowledge_index
from copilot.knowledge.embedder import FastEmbedEmbedder
from copilot.result import (
    STATUS_ANSWERED,
    STATUS_EXECUTE,
    STATUS_NEEDS_CONFIRMATION,
    STATUS_NEEDS_VERIFICATION,
    STATUS_REFUSED,
    AgentResult,
)
from copilot.store import InMemoryPlanStore

logger = logging.getLogger(__name__)

# ── Service-token auth ────────────────────────────────────────────────────────


class _AuthError(Exception):
    pass


async def verify_service_token(
    authorization: str = Header("", alias="Authorization"),
) -> None:
    """FastAPI dependency: require Bearer <service_token> when token is configured.

    Reads config freshly here so tests can override env vars without restarting.
    """
    cfg = load_config()
    if not cfg.service_token:
        # No token configured — allow through (dev). WARNING already emitted at startup.
        return
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        raise _AuthError("missing_token")
    token = authorization[len(prefix):]
    if token != cfg.service_token:
        raise _AuthError("invalid_token")


async def verify_admin_token(
    authorization: str = Header("", alias="Authorization"),
) -> None:
    """Admin auth: a valid Bearer token is REQUIRED even in dev (unlike /v1/chat).

    No header → 401; no service token configured → 401 (admin cannot be
    authenticated on an unconfigured instance); token mismatch → 401.
    """
    cfg = load_config()
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        raise _AuthError("missing_token")
    token = authorization[len(prefix):]
    # Constant-time compare; empty configured token can never match (fail closed).
    if not cfg.service_token or not hmac.compare_digest(token, cfg.service_token):
        raise _AuthError("invalid_token")


# Personal extension tokens (wa_pt_…) when COPILOT_EXTENSION_ENABLED, else verify_service_token
# verbatim. Every chat/confirm/revise/events endpoint depends on this.
resolve_principal = make_resolve_principal(verify_service_token)
# Same authentication for /v1/events, but telemetry never spends the token's request budget.
resolve_principal_uncounted = make_resolve_principal(verify_service_token, count_rate=False)


# ── Lifespan ──────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = load_config()
    validate_config(cfg)  # Fail fast on insecure config (raises RuntimeError).
    # Site-profile store (Phase 4): Postgres when DATABASE_URL is set, else in-memory (drafts
    # are ephemeral). Warm the DB-ACTIVATED profile into the singleton BEFORE resolving/logging
    # site_profile(), so an env/file profile still wins but an activated draft takes effect.
    from copilot.profile_store import InMemorySiteProfileStore, PgSiteProfileStore
    from copilot.site_profile import set_db_active_profile, site_profile

    app.state.profile_store = (
        PgSiteProfileStore(cfg.database_url) if cfg.database_url else InMemorySiteProfileStore()
    )
    # Personal extension tokens (open-web extension): Pg when DATABASE_URL is set (required in
    # prod with the extension on), else in-memory. Rate limiter is per-process.
    from copilot.token_store import InMemoryExtensionTokenStore, PgExtensionTokenStore

    app.state.token_store = (
        PgExtensionTokenStore(cfg.database_url) if cfg.database_url else InMemoryExtensionTokenStore()
    )
    app.state.token_limiter = TokenRateLimiter()
    # Extension accounts, daily quota counters and account history (PR1b).
    from copilot.accounts import InMemoryAccountStore, PgAccountStore

    app.state.account_store = PgAccountStore(cfg.database_url) if cfg.database_url else InMemoryAccountStore()
    app.state.ext_limits = ext_routes.ExtLimits()
    # Admins of the /admin/users page (admin_panel.py).
    from copilot.admin_users import InMemoryAdminStore, PgAdminStore

    app.state.admin_store = PgAdminStore(cfg.database_url) if cfg.database_url else InMemoryAdminStore()
    app.state.admin_limits = admin_panel.AdminLimits()
    app.state.case_buffer = feedback_cases.CaseBuffer()
    try:
        active = await app.state.profile_store.get_active()
        if active is not None:
            set_db_active_profile(active)
    except Exception as exc:
        logger.warning(
            "Active site-profile warm-load failed (%s); using env/default.", type(exc).__name__
        )
    # Log the active site identity ONLY — name/domain, never the framing body.
    _profile = site_profile()
    if _profile.name or _profile.domain:
        logger.info("Site profile active: name=%r domain=%r", _profile.name, _profile.domain)
    else:
        logger.info("No site profile configured; using default framing.")
    if not cfg.service_token:
        logger.warning(
            "COPILOT_SERVICE_TOKEN is not set. All requests are allowed through. "
            "Set a strong token before deploying to production."
        )
    init_shared_adapter(cfg.host_api_base_url)
    # Build one embedder and reuse it for both retrieval and (Pg mode) the crawler.
    app.state.embedder = None
    try:
        embedder = FastEmbedEmbedder(cfg.embed_model)
        init_knowledge_index(cfg, embedder=embedder)
        app.state.embedder = embedder
    except Exception:
        logger.warning(
            "Knowledge index initialization failed (e.g. fastembed not installed); "
            "questions will abstain until it is available.",
            exc_info=True,
        )
    # Plan store: Postgres when DATABASE_URL is set (survives restarts, atomic claim
    # across workers), else the single-process in-memory store for dev/tests.
    if cfg.database_url:
        from copilot.db import ensure_schema
        from copilot.store import PgPlanStore

        try:
            ensure_schema(cfg.database_url)
        except Exception as exc:
            # Log only the exception type — a psycopg error can embed the DSN (creds).
            logger.warning("Schema ensure failed (%s); DB may be unreachable.", type(exc).__name__)
        app.state.store = PgPlanStore(cfg.database_url)
    else:
        app.state.store = InMemoryPlanStore()
    yield
    await close_shared_adapter()


# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="copilot", version="0.1.0", lifespan=lifespan)

# CORS is required for the embedded widget: it runs on the host site's origin and
# calls this API cross-origin. Middleware must be attached at app-creation time,
# so COPILOT_CORS_ORIGINS is read at import — a change requires a restart (unlike
# the service token, which is re-read per request). Empty → no CORS headers:
# same-origin and server-to-server callers are unaffected, browsers are blocked.
_cors_origins = load_config().cors_origins
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(_cors_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
        max_age=600,
    )

# Experiment trace log (copilot.trace): a pass-through unless COPILOT_TRACE is set. Added
# last so it is the OUTERMOST layer: it sees every request (CORS preflights included) and
# injects X-Correlation-ID before any endpoint reads it.
app.add_middleware(TraceMiddleware)


def _error(code: str, message: str, cid: str, status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message}, "correlation_id": cid},
    )


@app.exception_handler(_AuthError)
async def auth_error_handler(request: Request, exc: _AuthError) -> JSONResponse:
    cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    return _error(str(exc), "Unauthorized", cid, 401)


@app.exception_handler(PrincipalError)
async def principal_error_handler(request: Request, exc: PrincipalError) -> JSONResponse:
    cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    trace.event("auth.rejected", meta={"code": exc.code, "status": exc.status})
    return _error(exc.code, exc.message, cid, exc.status)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    trace.event("http.invalid_request", meta={"n_errors": len(exc.errors())},
                content={"errors": [{"loc": e.get("loc"), "type": e.get("type")} for e in exc.errors()[:20]]})
    return _error("invalid_request", "Request body is invalid", cid, 422)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


# ── Request / response models ─────────────────────────────────────────────────


class HostContextModel(BaseModel):
    session_ref: str = ""
    user_ref: str = ""
    page_url: str = ""
    # Short-lived host-signed user JWT (CDP-style). Verified server-side (auth.py);
    # its signature — not this field's presence — is what grants authenticated status.
    auth_token: str = ""
    # The user's REAL host-session token (e.g. the site's own login bearer). The
    # aud=copilot JWT above authenticates the user TO the co-pilot, but the host's
    # own API rejects it; api_token is the host-native token forwarded on action
    # calls so the host API authenticates them as the user. Never logged/persisted.
    api_token: str = ""
    # The user's roles as asserted by the HOST BACKEND. TRUSTED ONLY in
    # host_delegated mode (the caller is the backend itself, behind the
    # service-token gate); ignored in dispatch mode, where roles come exclusively
    # from the verified user JWT.
    roles: list[str] = []

    # Callers serialize optional fields as JSON null (e.g. page_url on a page
    # with no URL); a null must degrade to the field's default, not 422 — a
    # rejected confirm request would otherwise waste the caller's attempt.
    @field_validator("session_ref", "user_ref", "page_url", "auth_token", "api_token", mode="before")
    @classmethod
    def _null_str_to_default(cls, v: object) -> object:
        return "" if v is None else v

    @field_validator("roles", mode="before")
    @classmethod
    def _null_roles_to_default(cls, v: object) -> object:
        return [] if v is None else v


class HistoryTurn(BaseModel):
    # A prior conversation turn, client-supplied. UNTRUSTED — server-sanitized via
    # history.sanitize_history before it ever reaches a prompt (role coerced to
    # user/assistant, control chars stripped, text clamped). Wire format: the
    # widget bundle sends {role, text}; the pinned planner contract (and the
    # steam-clone m2.4 backend) says {role, content}. Both are accepted —
    # `content` fills `text` when `text` is absent/empty — because a turn arriving
    # under the other key would otherwise be SILENTLY dropped by sanitize_history,
    # killing follow-up referent resolution with no error anywhere.
    role: str = ""
    text: str = ""

    @model_validator(mode="before")
    @classmethod
    def _accept_content_alias(cls, data: object) -> object:
        if isinstance(data, dict):
            if not data.get("text") and isinstance(data.get("content"), str):
                data = {**data, "text": data["content"]}
            data = {k: ("" if v is None else v) for k, v in data.items() if k in ("role", "text")}
        return data


class ToolResultModel(BaseModel):
    """Slice B: one tool the HOST already executed for this same message (chain.py).

    Provenance is the host backend; content is untrusted data. `output` is whatever JSON
    the tool returned — kept as-is so "$result:<i>.<field>" refs resolve verbatim.
    """

    plan_id: str = ""
    tool_name: str = ""
    args: dict = {}
    ok: bool = True
    output: Any = None

    @field_validator("plan_id", "tool_name", mode="before")
    @classmethod
    def _null_str_to_default(cls, v: object) -> object:
        return "" if v is None else v

    @field_validator("args", mode="before")
    @classmethod
    def _null_args_to_default(cls, v: object) -> object:
        return {} if v is None else v

    @field_validator("ok", mode="before")
    @classmethod
    def _null_ok_to_default(cls, v: object) -> object:
        return True if v is None else v


class ToolSpecModel(BaseModel):
    """One entry of a per-request tool catalog (host_delegated): the HOST sends exactly
    the tools this user may use right now. Same shape as a manifest action minus
    method/path. Validated structurally here; semantically by build_request_tools."""

    model_config = ConfigDict(extra="ignore")
    name: str
    description: str = ""
    sensitivity: str = "L2"
    args: list[dict] = []
    consequences: list[str] = []
    roles: list[str] | None = None  # accepted, ignored — the host already filtered


def _request_tools(specs: "list[ToolSpecModel] | None") -> "dict | None":
    """None when the host sent no catalog (static registry applies); else {name: Action}.
    Raises _ChatError("invalid_tools") on a malformed catalog."""
    if specs is None:
        return None
    try:
        return build_request_tools([t.model_dump() for t in specs])
    except ManifestError as exc:
        raise _ChatError("invalid_tools", f"tools: {exc}") from exc


class ChatRequest(BaseModel):
    message: str
    host_context: HostContextModel = HostContextModel()
    # Per-request tool catalog (host_delegated). Absent/null → static registry.
    tools: list[ToolSpecModel] | None = Field(default=None, max_length=MAX_REQUEST_TOOLS)
    # Slice B tool chaining: outputs of tools the host executed earlier in THIS turn's loop.
    # max_length is the DoS ceiling (422); absent/null → [] → no chaining (today's behaviour).
    # Up to MAX_UI_TOOL_RESULTS are accepted only alongside a dom_snapshot (_cap_without_snapshot).
    tool_results: list[ToolResultModel] = Field(default_factory=list, max_length=MAX_UI_TOOL_RESULTS)
    # DOM-agent: the page's interactive elements. Validated always; used only when
    # COPILOT_UI_AGENT_ENABLED=true, otherwise dropped (ui_agent.py).
    dom_snapshot: DomSnapshotModel | None = None
    # The last few prior turns, so follow-ups ("its price", "buy that one") resolve. max_length
    # is only a DoS ceiling (over-limit → 422); the server trims to the configured N regardless,
    # so a well-behaved client never approaches it.
    history: list[HistoryTurn] = Field(default_factory=list, max_length=20)

    @field_validator("host_context", mode="before")
    @classmethod
    def _null_ctx_to_default(cls, v: object) -> object:
        return HostContextModel() if v is None else v

    @field_validator("history", mode="before")
    @classmethod
    def _null_history_to_default(cls, v: object) -> object:
        return [] if v is None else v

    @field_validator("tool_results", mode="before")
    @classmethod
    def _null_tool_results_to_default(cls, v: object) -> object:
        return [] if v is None else v

    # The raw dom_snapshot object as sent. DomSnapshotModel ignores unknown keys, so the Page Model
    # v2 fields (extension only, ui_page_model.py) survive only here. Never set from the body itself.
    _dom_snapshot_raw: dict | None = PrivateAttr(default=None)

    @model_validator(mode="wrap")
    @classmethod
    def _keep_raw_snapshot(cls, data: Any, handler: Any) -> "ChatRequest":
        model = handler(data)
        raw = data.get("dom_snapshot") if isinstance(data, dict) else None
        model._dom_snapshot_raw = raw if isinstance(raw, dict) else None
        return model

    @model_validator(mode="after")
    def _cap_without_snapshot(self) -> "ChatRequest":
        if self.dom_snapshot is None and len(self.tool_results) > MAX_TOOL_RESULTS:
            raise ValueError(f"tool_results: at most {MAX_TOOL_RESULTS} without a dom_snapshot")
        return self


class ConfirmRequest(BaseModel):
    host_context: HostContextModel = HostContextModel()
    code: str = ""
    # Optional fresh per-request catalog: if sent and it lacks the plan's action, refuse.
    tools: list[ToolSpecModel] | None = Field(default=None, max_length=MAX_REQUEST_TOOLS)

    # L2 confirms carry no verification code; tolerate an explicit JSON null
    # (and a null host_context) the same way an omitted field is tolerated.
    @field_validator("code", mode="before")
    @classmethod
    def _null_code_to_default(cls, v: object) -> object:
        return "" if v is None else v

    @field_validator("host_context", mode="before")
    @classmethod
    def _null_ctx_to_default(cls, v: object) -> object:
        return HostContextModel() if v is None else v


class ReviseRequest(BaseModel):
    """User-edited args for a pending plan (slice D: editable confirm params).

    The edit becomes a brand-new plan through full validation in run_revise —
    this request can never mutate the pending plan in place.
    """

    args: dict = {}
    tools: list[ToolSpecModel] | None = Field(default=None, max_length=MAX_REQUEST_TOOLS)
    host_context: HostContextModel = HostContextModel()

    @field_validator("args", mode="before")
    @classmethod
    def _null_args_to_default(cls, v: object) -> object:
        return {} if v is None else v

    @field_validator("host_context", mode="before")
    @classmethod
    def _null_ctx_to_default(cls, v: object) -> object:
        return HostContextModel() if v is None else v


class CrawlRequest(BaseModel):
    base_url: str
    # Optional crawl scopes (path globs). Exclude wins over include; empty include
    # means "everywhere". Example: include ["/docs/*", "/faq*"], exclude ["/cart*"].
    include_paths: list[str] = []
    exclude_paths: list[str] = []
    # Merge the built-in DEFAULT_EXCLUDE_PATHS lexicon (cart/login/search/…) into
    # the excludes. Opt out for a site whose real docs live under those paths.
    use_default_scopes: bool = True
    # Bypass the content-hash short-circuit and re-chunk/re-embed every fetched page.
    # Needed to re-apply gate/chunker changes to an already-crawled corpus.
    force: bool = False


class IngestDocument(BaseModel):
    url: str
    title: str = ""
    content: str
    content_format: str = "text"  # "text" / "markdown" (as-is) or "html" (converted)


class IngestRequest(BaseModel):
    # Logical site/domain for this batch; when empty it is derived from the first
    # document's URL host. Ingest never fetches, so a private/localhost host is fine.
    site: str = ""
    documents: list[IngestDocument]


class SiteProfileDraftRequest(BaseModel):
    # Operator's description of the site/assistant (required); the drafter frames the profile
    # around it. sample_query optionally seeds a KB retrieval so the draft sees real site content.
    description: str = ""
    sample_query: str = ""


class ProcedureDraftRequest(BaseModel):
    # A partner document (markdown/plain text) to turn into reviewable procedures.
    text: str = Field("", max_length=20000)
    title: str = Field("", max_length=200)


class UiGuideUploadRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ui_guide: dict
    base_version: int | None = None


class UiGuideFetchRequest(BaseModel):
    # No url field on purpose: the fetch URL is derived from COPILOT_SITE_ORIGIN only.
    model_config = ConfigDict(extra="ignore")
    base_version: int | None = None


# ── Chat core (shared by /v1/chat and /v1/chat/stream) ─────────────────────────


class _ChatError(Exception):
    """A chat-pipeline failure carrying the client-facing (code, message)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = message


CHALLENGE_HEADER = "X-Copilot-Challenge"


def _mint_challenge(session_ref: str, cfg: Any) -> tuple[str, str]:
    """(code, digest) for a new L3 plan. Only in host_delegated mode: the caller is
    the trusted host backend, which delivers the code to the user out-of-band and
    receives it in a response HEADER — never the body, so a proxy that forwards the
    JSON to the widget verbatim cannot leak it. In dispatch mode the widget talks
    to us directly, so no challenge is minted (dev stub / prod hard-refuse apply)."""
    if cfg.execution_mode != "host_delegated":
        return "", ""
    code = make_challenge_code()
    return code, hash_challenge(code, session_ref, cfg.verify_pepper)


def _stamp_verification_channel(result: AgentResult, code: str, cfg: Any) -> None:
    """Tell the widget how the user gets their code (presentation only)."""
    if result.status == STATUS_NEEDS_VERIFICATION and result.plan is not None:
        if result.plan.get("ui"):
            # An L3 page step: confirmed with the fixed code guardrails.UI_L3_CODE (run_confirm).
            result.plan["verification_channel"] = "ui_fixed_code"
            return
        result.plan["verification_channel"] = "host_delivered" if code else (
            "dev_code" if cfg.dev_mode else "unavailable"
        )


async def _describe_ui_steps(
    request: Request, tool_results: list[dict[str, Any]], session_ref: str
) -> list[dict[str, Any]]:
    """Extension only: name each executed page step ("filled "Search" = "polo"") from the STORED
    plan (owner-checked), so the next step knows what is already done. The widget's own report is
    never used for this. Any miss leaves the entry as it was. Returns {tool, route, controls} of
    each successful step, in order, for plan_node's cycle check."""
    prior: list[dict[str, Any]] = []
    for item in tool_results:
        if item.get("source") != "widget" or not item.get("plan_id"):
            continue
        try:
            plan = await request.app.state.store.get_plan(item["plan_id"], session_ref)
        except Exception:
            continue
        step = ui_agent.describe_stored_step(plan or {})
        if step:
            item["step"] = step
        spec = (plan or {}).get("tool_spec") or {}
        if item.get("ok") is True and spec.get("kind") == "ui":
            prior.append({
                "tool": plan.get("action_name", ""),
                "route": spec.get("page_route", ""),
                "controls": [ui_agent.control_key(e) for e in spec.get("elements", [])],
            })
    return prior


async def _last_ui_step(request: Request, tool_results: list[dict[str, Any]], session_ref: str) -> dict[str, Any] | None:
    """Summary of the previous UI step, read from the STORED plan (owner-checked), so plan_node
    can refuse an identical repeat. Only a successful widget-reported last result qualifies, so a
    failed step can be retried. Any miss is silent: the guard simply does not apply."""
    last = tool_results[-1] if tool_results else None
    if not last or last.get("source") != "widget" or last.get("ok") is not True or not last.get("plan_id"):
        return None
    try:
        plan = await request.app.state.store.get_plan(last["plan_id"], session_ref)
    except Exception:
        return None
    spec = plan.get("tool_spec") or {}
    if spec.get("kind") != "ui":
        return None
    return {
        "tool": plan.get("action_name", ""),
        "fingerprints": [e.get("fingerprint", "") for e in spec.get("elements", [])],
        "args": plan.get("action_args") or {},
        # For the after-navigation repeat check: what was clicked (href-free) and on which page.
        "route": spec.get("page_route", ""),
        "controls": [ui_agent.control_key(e) for e in spec.get("elements", [])],
        # For the unapplied-filter check (plan_node): the frozen elements, structure only.
        "elements": spec.get("elements", []),
    }


def _log_chat_usage(req: ChatRequest, cid: str, result: "AgentResult | None") -> None:
    """Emit the per-request LLM usage line (counts only). Never fails a chat."""
    try:
        from copilot.site_profile import site_profile

        ui = load_config().ui_agent_enabled and req.dom_snapshot is not None
        plan = result.plan if result is not None and result.plan else {}
        observability.log_llm_usage(
            cid,
            llm.current_usage(),
            mode="ui" if ui else "api",
            ui_step=count_ui_results([t.model_dump() for t in req.tool_results]) + 1 if ui else 0,
            guide=bool(ui and site_profile().ui_guide is not None),
            status=(result.status if result is not None else "") or "error",
            tool=(result.tool_name if result is not None else "") or plan.get("action_name", ""),
        )
    except Exception as exc:
        logger.warning("llm usage logging failed (%s)", type(exc).__name__)


async def _run_chat_and_persist(
    req: ChatRequest, request: Request, cid: str, issue_challenge: bool = True,
    principal: Principal | None = None,
) -> tuple[AgentResult, str]:
    """`_chat_and_persist` wrapped in per-request LLM usage accounting (llm.start_usage)."""
    token = llm.start_usage()
    result: AgentResult | None = None
    # Extension steps are kept in memory for a while so a later 👎 can store what the agent saw.
    turn = feedback_cases.turn_of(cid) if principal is not None and principal.kind == "personal" else None
    case_token = trace.case_start() if turn else None
    try:
        result, challenge_code = await _chat_and_persist(req, request, cid, issue_challenge, principal)
        return result, challenge_code
    finally:
        if case_token is not None:
            _buffer_case_step(request, principal, cid, turn[0], req, result, trace.case_end(case_token))
        _log_chat_usage(req, cid, result)
        if principal is not None and principal.kind == "personal":
            await _record_personal(request, principal, req, result)
        llm.end_usage(token)


def _buffer_case_step(request: Request, p: Principal, cid: str, turn_id: str, req: ChatRequest,
                      result: "AgentResult | None", events: list[dict]) -> None:
    """Never fails a chat."""
    try:
        buf = getattr(request.app.state, "case_buffer", None)
        if buf is None:
            return
        body = req.model_dump(mode="json", exclude_none=True)
        if req._dom_snapshot_raw is not None:
            body["dom_snapshot"] = req._dom_snapshot_raw
        step = feedback_cases.build_step(cid, body, result.to_dict() if result is not None else None, events)
        buf.add(p.user_ref, turn_id, step)
    except Exception as exc:
        logger.warning("feedback case buffering failed (%s)", type(exc).__name__)


def _is_new_message(req: ChatRequest) -> bool:
    """A request without tool_results starts a user turn; with them it continues a UI loop."""
    return not req.tool_results


async def _record_personal(request: Request, p: Principal, req: ChatRequest, result: "AgentResult | None") -> None:
    """Quota counters (messages + billed cost) and account history. Never fails a chat."""
    try:
        usage = llm.current_usage()
        store = request.app.state.account_store
        new = _is_new_message(req)
        await ext_routes.record_usage(store, p, new, getattr(usage, "cost_usd", 0.0) if usage else 0.0)
        await ext_routes.record_history(store, p, req.message if new else None, result, load_config())
    except Exception as exc:
        logger.warning("extension usage/history recording failed (%s)", type(exc).__name__)


async def _personal_quota_gate(request: Request, p: Principal, req: ChatRequest) -> None:
    if p.kind == "personal":
        await ext_routes.check_quota(request.app.state.account_store, p, load_config(), _is_new_message(req))


async def _chat_and_persist(
    req: ChatRequest, request: Request, cid: str, issue_challenge: bool = True,
    principal: Principal | None = None,
) -> tuple[AgentResult, str]:
    """Run the chat graph and, for L2/L3, persist the plan and stamp its plan_id.

    Returns (result, challenge_code): the code is non-empty only for an L3 plan in
    host_delegated mode when `issue_challenge` is True (the JSON endpoint). The
    streaming endpoint passes False — an SSE body has no per-result header to carry
    the code safely — so a stream-issued L3 plan falls back to the dev stub / prod
    hard-refuse. Identical result payload behind both endpoints (contract
    streaming-v1). Raises `_ChatError` on failure.
    """
    cfg_auth = load_config()
    hc = req.host_context.model_dump()
    hc.pop("auth_token", None)
    hc.pop("api_token", None)
    p = principal or Principal("open")
    if p.kind == "personal":
        # Personal extension token: the TOKEN decides who and which session — body identity,
        # roles and host tools are ignored/refused (plan rev 2 §3.1).
        hc.pop("roles", None)
        if req.tools:
            raise _ChatError("invalid_tools", "tools: not accepted with a personal token")
        ident = personal_identity(p, cfg_auth)
        hc["session_ref"], hc["user_ref"] = ident.session_ref, ident.user_ref
        authenticated, auth_user_ref, auth_roles, auth_bearer = True, ident.user_ref, [], ""
        trace.update(session=ident.session_ref, user=ident.user_ref)
    else:
        # roles never ride in the state host_context (dict[str,str], logged); the
        # trusted copy (host_delegated only) goes into auth_roles below.
        hc_roles = hc.pop("roles", None) or []
        if cfg_auth.execution_mode == "host_delegated":
            # ADR-0005 Option A: the caller IS the host backend (behind the
            # service-token gate — see validate_config), so host_context identity and
            # roles are trusted verbatim; user JWTs are retired in this mode. An empty
            # user_ref is a guest: docs Q&A works, action features refuse.
            authenticated = bool(hc.get("user_ref"))
            auth_user_ref = hc.get("user_ref", "")
            auth_roles = [str(r) for r in hc_roles]
            auth_bearer = ""
        else:
            # Verify the host-signed user JWT (fail-closed to guest). Authenticated
            # identity comes from the VERIFIED claims — the untrusted
            # host_context.user_ref is overridden so action identifiers can never be
            # spoofed. The JWT itself is stripped from the state host_context (never
            # carried into nodes/logs). Gating is opt-in: enforced only once an auth
            # public key is configured; until then the service stays open (mirrors
            # the COPILOT_SERVICE_TOKEN dev default).
            auth = verify_user_token(req.host_context.auth_token, cfg_auth)
            authenticated = auth.authenticated or not cfg_auth.auth_public_key
            if auth.authenticated:
                hc["user_ref"] = auth.user_ref
            auth_user_ref = auth.user_ref
            auth_roles = list(auth.roles)
            # Bearer forwarded on host API calls (execute_node) so the host
            # authenticates the action AS THE USER. Prefer the host-native session
            # token (api_token); fall back to the aud=copilot JWT for hosts not yet
            # supplying one. Only a VERIFIED caller's token is forwarded; never
            # logged or persisted.
            auth_bearer = (
                req.host_context.api_token or req.host_context.auth_token
                if auth.authenticated
                else ""
            )
        ident = legacy_identity(req.host_context.session_ref, hc.get("user_ref", ""), auth_roles,
                                auth_bearer, authenticated, cfg_auth, p)
    session_ref = ident.session_ref
    scoped_tools = _request_tools(req.tools) if ident.tools_allowed else {}
    snapshot = None
    if cfg_auth.ui_agent_enabled and req.dom_snapshot is not None:
        try:
            raw_snapshot = req.dom_snapshot.model_dump()
            if (ident.policy is not None and ident.policy.mode == "extension"
                    and ui_page_model.is_v2(req._dom_snapshot_raw)):
                # Page Model v2: the extension's page text, facts and selection (PR3).
                snapshot = ui_page_model.parse_v2(req._dom_snapshot_raw, cfg_auth, ident.policy)
            else:
                snapshot = (parse_snapshot(raw_snapshot, cfg_auth) if ident.policy is None
                            else parse_snapshot(raw_snapshot, cfg_auth, ident.policy))
        except (UiOriginDenied, UiChallengePage) as exc:
            # Extension policy refusals: answered before any LLM call, never a 422.
            code = "ui_challenge_page" if isinstance(exc, UiChallengePage) else "ui_origin_denied"
            trace.event("ui.snapshot_refused", meta={"refusal_code": code})
            return AgentResult(status=STATUS_REFUSED, refusal_code=code), ""
        except UiSnapshotError as exc:
            raise _ChatError("invalid_dom_snapshot", f"dom_snapshot: {exc}") from exc
        if scoped_tools and any(n in UI_TOOL_NAMES for n in scoped_tools):
            raise _ChatError("invalid_tools", "tools: ui_* names are reserved")
    state: dict[str, Any] = {
        "message": req.message,
        "host_context": hc,
        # Per-request catalog (host-filtered) or None → static registry. Request-only.
        "tools": scoped_tools,
        "tool_specs": {name: a.spec for name, a in (scoped_tools or {}).items() if a.spec},
        # Prior turns for referent resolution. Sanitized HERE and placed ONLY in the ephemeral
        # state — never merged into hc (logged) or the persisted plan. Empty when the feature is
        # off (history_max_turns=0) or nothing survives sanitizing.
        "history": sanitize_history(
            [t.model_dump() for t in req.history],
            cfg_auth.history_max_turns,
            cfg_auth.history_max_chars,
        ),
        # Slice B: host-executed tool outputs for chaining. Sanitized here, ephemeral state
        # only (never hc/logs/persisted plan) — see chain.py.
        "tool_results": sanitize_tool_results(
            [t.model_dump() for t in req.tool_results],
            limit=cfg_auth.max_ui_steps if snapshot else MAX_TOOL_RESULTS,
            widget=snapshot is not None,
            notes=snapshot is not None and snapshot.get("v") == 2,
        ),
        "authenticated": authenticated,
        "auth_user_ref": auth_user_ref,
        "auth_roles": auth_roles,
        "auth_bearer": auth_bearer,
        "correlation_id": cid,
        # Origin policy for THIS caller (None = embedded legacy rule). EPHEMERAL, never logged:
        # read by classify/plan for guide scoping and the extension S3 rule.
        "ui_policy": ident.policy,
    }
    if snapshot is not None:
        # Untrusted page data: request-only state (never hc / logs / the persisted plan).
        state["dom_snapshot"] = snapshot
        if snapshot.get("v") == 2:
            state["ui_prior_steps"] = await _describe_ui_steps(request, state["tool_results"], session_ref)
        last_step = await _last_ui_step(request, state["tool_results"], session_ref)
        if last_step is not None:
            state["ui_last_step"] = last_step
    try:
        result, final_state = await run_chat(state)
    except Exception as exc:
        raise _ChatError("internal_error", "An internal error occurred") from exc

    challenge_code = ""
    if result.status in (STATUS_NEEDS_CONFIRMATION, STATUS_NEEDS_VERIFICATION):
        store = request.app.state.store
        cfg = load_config()
        internal_plan = final_state.get("plan") or {}
        verify_hash = ""
        # An L3 PAGE step takes the fixed UI code, never a host-delivered challenge.
        if result.status == STATUS_NEEDS_VERIFICATION and issue_challenge and internal_plan.get("adapter") != "ui":
            challenge_code, verify_hash = _mint_challenge(session_ref, cfg)
        try:
            plan_id = await store.create_plan(
                action_name=internal_plan.get("action_name", ""),
                action_args=internal_plan.get("action_args", {}),
                sensitivity_level=internal_plan.get("sensitivity", 1),
                session_ref=session_ref,
                correlation_id=cid,
                ttl_seconds=cfg.plan_ttl_seconds,
                verify_hash=verify_hash,
                tool_spec=(final_state.get("tool_specs") or state["tool_specs"]).get(internal_plan.get("action_name", "")),
            )
        except Exception as exc:
            raise _ChatError("internal_error", "Failed to persist plan") from exc
        if result.plan is None:
            result.plan = {}
        result.plan["plan_id"] = plan_id
        _stamp_verification_channel(result, challenge_code, cfg)

    elif result.status == STATUS_EXECUTE:
        # host_delegated L1 descriptor: persist an already-CLAIMED plan row so the
        # host backend gets a plan_id for audit correlation. Claiming immediately
        # keeps the row inert for /v1/confirm (single-use semantics: any confirm
        # attempt on it refuses with plan_not_pending).
        store = request.app.state.store
        cfg = load_config()
        internal_plan = final_state.get("plan") or {}
        try:
            plan_id = await store.create_plan(
                action_name=internal_plan.get("action_name", ""),
                action_args=internal_plan.get("action_args", {}),
                sensitivity_level=internal_plan.get("sensitivity", 1),
                session_ref=session_ref,
                correlation_id=cid,
                ttl_seconds=cfg.plan_ttl_seconds,
                tool_spec=(final_state.get("tool_specs") or state["tool_specs"]).get(internal_plan.get("action_name", "")),
            )
            await store.claim_plan(plan_id, session_ref)
        except Exception as exc:
            raise _ChatError("internal_error", "Failed to persist plan") from exc
        result.plan_id = plan_id

    return result, challenge_code


def _sse(event: str, data: dict[str, Any]) -> str:
    """Format one SSE message: an explicit event name + single-line JSON data."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _token_pieces(text: str, group: int = 8) -> list[str]:
    """Split the final answer into a few delta strings that re-concatenate exactly.

    KNOWN v1 DEVIATION from streaming-v1 server rule 1 ("stream tokens from the
    answerer as they arrive from the LLM"): the LLM client is non-streaming and the
    critic loop must complete before the answer is authoritative, so the graph runs
    to completion and its final answer is chunked here instead. Client-observable
    behavior stays compliant — `token` deltas then an authoritative `result`. A
    contract amendment describing this v1 chunking is RAISED TO THE MANAGER (the
    contract is pinned/manager-owned; not edited here). Leading AND trailing
    whitespace ride with each word so `"".join(pieces)` reproduces `text` verbatim
    for any input (not only the pre-stripped answers generate_node produces today).
    """
    words = re.findall(r"\s*\S+\s*", text)
    if not words:
        return [text] if text else []
    return ["".join(words[i:i + group]) for i in range(0, len(words), group)]


# ── Endpoints ─────────────────────────────────────────────────────────────────


@app.post("/v1/chat")
async def chat(
    req: ChatRequest,
    request: Request,
    x_correlation_id: str = Header("", alias="X-Correlation-ID"),
    principal: Principal = Depends(resolve_principal),
) -> JSONResponse:
    cid = x_correlation_id or str(uuid.uuid4())
    reject_ext_session_ref(principal, req.host_context.session_ref, load_config())
    await _personal_quota_gate(request, principal, req)
    try:
        result, challenge_code = await _run_chat_and_persist(req, request, cid, principal=principal)
    except _ChatError as exc:
        return _error(exc.code, exc.message, cid, 422 if exc.code in ("invalid_tools", "invalid_dom_snapshot") else 500)
    headers = {CHALLENGE_HEADER: challenge_code} if challenge_code else None
    return JSONResponse(content=result.to_dict(), headers=headers)


@app.post("/v1/chat/stream")
async def chat_stream(
    req: ChatRequest,
    request: Request,
    x_correlation_id: str = Header("", alias="X-Correlation-ID"),
    principal: Principal = Depends(resolve_principal),
) -> StreamingResponse:
    """SSE server side of contract streaming-v1.

    Emits `token` deltas for the L1 question path, then exactly one terminal
    `result` (the AUTHORITATIVE post-critic AgentResult, same shape as /v1/chat)
    — or a terminal `error` on failure. Action/other intents emit no tokens
    (confirm cards are not streamable text). Same auth + request model as /v1/chat.
    """
    cid = x_correlation_id or str(uuid.uuid4())
    reject_ext_session_ref(principal, req.host_context.session_ref, load_config())
    await _personal_quota_gate(request, principal, req)

    async def event_stream() -> Any:
        # The WHOLE body is guarded so server rule 3 (never leave a stream open
        # without a terminal event) holds structurally — token streaming and
        # result.to_dict() are deterministic today, but a future change to either
        # can't silently drop the terminal event.
        try:
            result, _ = await _run_chat_and_persist(req, request, cid, issue_challenge=False, principal=principal)
            # Tokens only for the answered (L1 question) path; the client discards
            # them once `result` arrives, so an abstain that contradicts them is fine.
            if result.status == STATUS_ANSWERED and result.answer:
                for piece in _token_pieces(result.answer):
                    yield _sse("token", {"text": piece})
            yield _sse("result", result.to_dict())
        except _ChatError as exc:
            yield _sse("error", {"error": {"code": exc.code, "message": exc.message}, "correlation_id": cid})
        except Exception:
            yield _sse("error", {"error": {"code": "internal_error", "message": "An internal error occurred"}, "correlation_id": cid})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/v1/confirm/{plan_id}")
async def confirm(
    plan_id: str,
    req: ConfirmRequest,
    request: Request,
    x_correlation_id: str = Header("", alias="X-Correlation-ID"),
    principal: Principal = Depends(resolve_principal),
) -> JSONResponse:
    cid = x_correlation_id or str(uuid.uuid4())
    reject_ext_session_ref(principal, req.host_context.session_ref, load_config())

    # Confirming an action executes it — require an authenticated caller (defense in
    # depth; a guest can never obtain a plan_id since plan_node refuses guests). The
    # verified user_ref overrides host_context so the executed call is bound to the
    # real identity, not a spoofable one.
    cfg_auth = load_config()
    hc = req.host_context.model_dump()
    hc.pop("auth_token", None)
    hc.pop("api_token", None)
    hc_roles = hc.pop("roles", None) or []
    policy = None
    if principal.kind == "personal":
        # The token owns the session: a plan made under another token is simply not found.
        if req.tools:
            return _error("invalid_tools", "tools: not accepted with a personal token", cid, 422)
        ident = personal_identity(principal, cfg_auth, at_confirm=True)
        hc["session_ref"], hc["user_ref"] = ident.session_ref, ident.user_ref
        trace.update(session=ident.session_ref, user=ident.user_ref)
        bearer, roles, policy = None, None, ident.policy
    elif cfg_auth.execution_mode == "host_delegated":
        # ADR-0005 Option A: the caller is the host backend (service-token gate) —
        # host_context identity/roles trusted verbatim, no user JWT, no bearer to
        # forward (nothing is dispatched). Empty user_ref → not an authenticated
        # user context → refuse, mirroring the JWT path's fail-closed behavior.
        if not hc.get("user_ref"):
            return _error("authentication_required", "Sign in to use this feature", cid, 401)
        bearer = None
        # Always role-gated in this mode: the backend asserts the roles, and an
        # action with allowed_roles refuses when none are supplied (fail closed).
        roles: tuple[str, ...] | None = tuple(str(r) for r in hc_roles)
    else:
        auth = verify_user_token(req.host_context.auth_token, cfg_auth)
        if cfg_auth.auth_public_key and not auth.authenticated:
            return _error("authentication_required", "Sign in to use this feature", cid, 401)
        if auth.authenticated:
            hc["user_ref"] = auth.user_ref
        # Forward the host-native session token (api_token) so the executed action hits
        # the host API as the user; fall back to the aud=copilot JWT if none supplied.
        bearer = (req.host_context.api_token or req.host_context.auth_token) if auth.authenticated else None
        # Verified roles for the role gate; None when the caller isn't
        # role-verified (open/dev mode) so the gate is skipped.
        roles = auth.roles if auth.authenticated else None

    store = request.app.state.store

    try:
        result = await run_confirm(
            plan_id=plan_id,
            host_context=hc,
            code=req.code or None,
            store=store,
            correlation_id=cid,
            bearer=bearer,
            roles=roles,
            tools={} if principal.kind == "personal" else _request_tools(req.tools),
            policy=policy,
        )
    except _ChatError as exc:
        return _error(exc.code, exc.message, cid, 422)
    except Exception:
        return _error("internal_error", "An internal error occurred", cid, 500)

    return JSONResponse(content=result.to_dict())


@app.post("/v1/revise/{plan_id}")
async def revise(
    plan_id: str,
    req: ReviseRequest,
    request: Request,
    x_correlation_id: str = Header("", alias="X-Correlation-ID"),
    principal: Principal = Depends(resolve_principal),
) -> JSONResponse:
    """Replace a pending plan's args with user-edited values (slice D).

    Same auth boundary as /v1/confirm: revising leads to execution one click
    later, so the caller must be an authenticated user context. run_revise owns
    the security order (validate edit → consume old plan → create new plan).
    """
    cid = x_correlation_id or str(uuid.uuid4())
    reject_ext_session_ref(principal, req.host_context.session_ref, load_config())

    cfg_auth = load_config()
    hc = req.host_context.model_dump()
    hc.pop("auth_token", None)
    hc.pop("api_token", None)
    hc_roles = hc.pop("roles", None) or []
    policy = None
    if principal.kind == "personal":
        if req.tools:
            return _error("invalid_tools", "tools: not accepted with a personal token", cid, 422)
        ident = personal_identity(principal, cfg_auth, at_confirm=True)
        hc["session_ref"], hc["user_ref"] = ident.session_ref, ident.user_ref
        trace.update(session=ident.session_ref, user=ident.user_ref)
        roles, policy = None, ident.policy
    elif cfg_auth.execution_mode == "host_delegated":
        if not hc.get("user_ref"):
            return _error("authentication_required", "Sign in to use this feature", cid, 401)
        roles: tuple[str, ...] | None = tuple(str(r) for r in hc_roles)
    else:
        auth = verify_user_token(req.host_context.auth_token, cfg_auth)
        if cfg_auth.auth_public_key and not auth.authenticated:
            return _error("authentication_required", "Sign in to use this feature", cid, 401)
        if auth.authenticated:
            hc["user_ref"] = auth.user_ref
        roles = auth.roles if auth.authenticated else None

    store = request.app.state.store

    try:
        challenge_code, verify_hash = _mint_challenge(hc.get("session_ref", ""), cfg_auth)
        result = await run_revise(
            plan_id=plan_id,
            new_args=dict(req.args),
            host_context=hc,
            store=store,
            correlation_id=cid,
            roles=roles,
            verify_hash=verify_hash,
            tools={} if principal.kind == "personal" else _request_tools(req.tools),
            policy=policy,
        )
    except _ChatError as exc:
        return _error(exc.code, exc.message, cid, 422)
    except Exception:
        return _error("internal_error", "An internal error occurred", cid, 500)

    # The minted code is only meaningful if the replacement is an L3 plan (run_revise
    # stores the digest only then); otherwise it is discarded and no header is sent.
    if result.status != STATUS_NEEDS_VERIFICATION:
        challenge_code = ""
    _stamp_verification_channel(result, challenge_code, cfg_auth)
    headers = {CHALLENGE_HEADER: challenge_code} if challenge_code else None
    return JSONResponse(content=result.to_dict(), headers=headers)


# ── Experiment trace: client events + admin read-back ─────────────────────────


class ClientEventModel(BaseModel):
    """One client-side event (widget or extension): what the user did or what the UI saw."""

    kind: str = Field(pattern=r"^[a-z][a-z0-9_.]{0,47}$")
    ts: float = 0.0                                   # client clock, epoch ms or s (informational)
    data: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _cap(self) -> "ClientEventModel":
        if len(json.dumps(self.data, default=str)) > 4096:
            raise ValueError("event data too large")
        return self


class ClientEventsRequest(BaseModel):
    source: str = Field("widget", pattern=r"^(widget|extension|bench)$")
    session_ref: str = Field("", max_length=128)
    user_ref: str = Field("", max_length=128)
    client_version: str = Field("", max_length=32)
    events: list[ClientEventModel] = Field(max_length=50)


@app.post("/v1/events")
async def client_events(
    req: ClientEventsRequest,
    principal: Principal = Depends(resolve_principal_uncounted),
) -> Response:
    """Fire-and-forget client telemetry for the experiment trace. 204 always (also when the
    trace is off, so clients need no feature detection). Event data is untrusted and stored
    as data only, under `client.<kind>`; it never reaches the agent."""
    if trace.enabled():
        if principal.kind == "personal":  # the token, not the body, says who sent the events
            trace.update(session=principal.session_ref, user=principal.user_ref, client=req.source)
        else:
            trace.update(session=req.session_ref, user=req.user_ref, client=req.source)
        for ev in req.events:
            trace.event(f"client.{ev.kind}", meta={"source": req.source, "client_ts": ev.ts,
                                                   "client_version": req.client_version},
                        content={"data": ev.data})
    return Response(status_code=204)


@app.get("/v1/admin/traces")
async def admin_traces(
    cid: str = "",
    session: str = "",
    since: float = 0.0,
    kinds: str = "",
    limit: int = 500,
    _auth: None = Depends(verify_admin_token),
) -> JSONResponse:
    """Read back trace events from COPILOT_TRACE_LOG, filtered (cid, session, since, kind prefixes)."""
    events = await run_in_threadpool(trace.read_events, cid=cid, session=session, since=since,
                                     kinds=kinds, limit=limit)
    return JSONResponse(content={"events": events, "count": len(events), "level": trace.level()})


@app.post("/v1/admin/crawl")
async def admin_crawl(
    req: CrawlRequest,
    request: Request,
    x_correlation_id: str = Header("", alias="X-Correlation-ID"),
    _auth: None = Depends(verify_admin_token),
) -> JSONResponse:
    cid = x_correlation_id or str(uuid.uuid4())
    cfg = load_config()
    if not cfg.database_url:
        return _error("db_unavailable", "Crawler requires DATABASE_URL", cid, 503)
    embedder = getattr(request.app.state, "embedder", None)
    if embedder is None:
        return _error("embedder_unavailable", "Embedder is not available", cid, 503)

    from urllib.parse import urlsplit

    from copilot.crawl.crawler import PgCrawlSink, crawl_site
    from copilot.crawl.fetcher import HttpFetcher
    from copilot.crawl.ssrf import SsrfError

    dsn = cfg.database_url
    domain = urlsplit(req.base_url).netloc.lower()
    # Record a live run row so the monitoring dashboard can watch this crawl progress
    # (the crawl runs in a threadpool, so concurrent GET /v1/admin/runs polls see it).
    run_id = ""
    try:
        run_id = await run_in_threadpool(observability.create_run, dsn, req.base_url, domain)
    except Exception:
        logger.warning("crawl_run bookkeeping unavailable; crawl proceeds untracked.")

    def on_progress(**counters: int) -> None:
        if run_id:
            observability.update_run(dsn, run_id, **counters)

    if cfg.crawl_allow_private:
        logger.warning(
            "CRAWL_ALLOW_PRIVATE is on: SSRF guard relaxed for %s — private/loopback "
            "hosts are reachable. Development only.", domain,
        )
    fetcher = HttpFetcher(cfg.crawl_timeout, cfg.crawl_user_agent, allow_private=cfg.crawl_allow_private)
    try:
        result = await run_in_threadpool(
            crawl_site,
            req.base_url,
            fetch=fetcher,
            sink=PgCrawlSink(dsn),
            embedder=embedder,
            max_pages=cfg.crawl_max_pages,
            user_agent=cfg.crawl_user_agent,
            progress=on_progress,
            allow_private=cfg.crawl_allow_private,
            include_paths=tuple(req.include_paths),
            exclude_paths=tuple(req.exclude_paths),
            use_default_scopes=req.use_default_scopes,
            knowledge_gate=cfg.crawl_knowledge_gate,
            knowledge_margin=cfg.crawl_knowledge_margin,
            force=req.force,
        )
    except SsrfError as exc:
        if run_id:
            await run_in_threadpool(observability.fail_run, dsn, run_id, f"ssrf_rejected: {exc}")
        return _error("ssrf_rejected", str(exc), cid, 400)
    except Exception:
        if run_id:
            await run_in_threadpool(observability.fail_run, dsn, run_id, "crawl_failed")
        return _error("crawl_failed", "Crawl failed", cid, 500)
    finally:
        await run_in_threadpool(fetcher.close)

    if run_id:
        d = result.as_dict()
        await run_in_threadpool(
            observability.finish_run,
            dsn,
            run_id,
            # discovered = fetched + errored (skipped is a subset of fetched, not separate)
            urls_discovered=result.pages_fetched + len(result.errors),
            pages_fetched=result.pages_fetched,
            pages_skipped=result.pages_skipped,
            chunks_indexed=result.chunks_indexed,
            errors=list(d["errors"]),
            urls_filtered=result.urls_filtered,
        )

    return JSONResponse(content={"result": result.as_dict(), "correlation_id": cid})


@app.post("/v1/admin/ingest")
async def admin_ingest(
    req: IngestRequest,
    request: Request,
    x_correlation_id: str = Header("", alias="X-Correlation-ID"),
    _auth: None = Depends(verify_admin_token),
) -> JSONResponse:
    """Push host-provided documents directly into the corpus (no crawl, no fetch).

    The right path for SPA / private / localhost sites the crawler can't reach.
    Stored through the same sink/hash/chunk pipeline as crawled content.
    """
    cid = x_correlation_id or str(uuid.uuid4())
    cfg = load_config()
    if not cfg.database_url:
        return _error("db_unavailable", "Ingest requires DATABASE_URL", cid, 503)
    embedder = getattr(request.app.state, "embedder", None)
    if embedder is None:
        return _error("embedder_unavailable", "Embedder is not available", cid, 503)
    if not req.documents:
        return _error("empty_ingest", "No documents provided", cid, 400)

    from urllib.parse import urlsplit

    domain = req.site.strip().lower() or urlsplit(req.documents[0].url).netloc.lower()
    if not domain:
        return _error("invalid_site", "Could not determine a site (pass `site` or absolute URLs)", cid, 400)

    from copilot.crawl.crawler import PgCrawlSink
    from copilot.ingest import ingest_documents

    dsn = cfg.database_url
    docs = [d.model_dump() for d in req.documents]

    run_id = ""
    try:
        run_id = await run_in_threadpool(observability.create_run, dsn, domain, domain, "ingest")
    except Exception:
        logger.warning("ingest run bookkeeping unavailable; ingest proceeds untracked.")

    def on_progress(**counters: int) -> None:
        if run_id:
            observability.update_run(dsn, run_id, **counters)

    try:
        result = await run_in_threadpool(
            ingest_documents,
            domain,
            docs,
            sink=PgCrawlSink(dsn),
            embedder=embedder,
            progress=on_progress,
        )
    except Exception:
        if run_id:
            await run_in_threadpool(observability.fail_run, dsn, run_id, "ingest_failed")
        return _error("ingest_failed", "Ingest failed", cid, 500)

    if run_id:
        d = result.as_dict()
        await run_in_threadpool(
            observability.finish_run,
            dsn,
            run_id,
            urls_discovered=len(docs),
            pages_fetched=result.pages_fetched,
            pages_skipped=result.pages_skipped,
            chunks_indexed=result.chunks_indexed,
            errors=list(d["errors"]),
        )

    return JSONResponse(content={"result": result.as_dict(), "correlation_id": cid})


# ── Observability (read-only, admin-token) + dashboard ─────────────────────────


def _require_db(cid: str) -> JSONResponse | None:
    if not load_config().database_url:
        return _error("db_unavailable", "Observability requires DATABASE_URL", cid, 503)
    return None


app.include_router(extension_admin.build_router(verify_admin_token))
app.include_router(ext_routes.build_ext_router(resolve_principal_uncounted))
_admin_gate = admin_panel.service_token_gate(verify_admin_token)
app.include_router(ext_routes.build_admin_router(_admin_gate))
app.include_router(ext_routes.build_feedback_admin_router(_admin_gate))
app.include_router(admin_panel.build_router())


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard() -> HTMLResponse:
    """The monitoring web app. Public HTML; its data calls carry the admin token."""
    return HTMLResponse(content=DASHBOARD_HTML)


@app.get("/v1/admin/overview")
async def admin_overview(
    request: Request, _auth: None = Depends(verify_admin_token)
) -> JSONResponse:
    cid = str(uuid.uuid4())
    if (err := _require_db(cid)) is not None:
        return err
    data = await run_in_threadpool(observability.overview, load_config().database_url)
    return JSONResponse(content=data)


@app.get("/v1/admin/runs")
async def admin_runs(_auth: None = Depends(verify_admin_token)) -> JSONResponse:
    cid = str(uuid.uuid4())
    if (err := _require_db(cid)) is not None:
        return err
    data = await run_in_threadpool(observability.list_runs, load_config().database_url)
    return JSONResponse(content=data)


@app.get("/v1/admin/plans")
async def admin_plans(_auth: None = Depends(verify_admin_token)) -> JSONResponse:
    cid = str(uuid.uuid4())
    if (err := _require_db(cid)) is not None:
        return err
    data = await run_in_threadpool(observability.list_plans, load_config().database_url)
    return JSONResponse(content=data)


@app.get("/v1/admin/sites/{site_id}/documents")
async def admin_site_documents(
    site_id: str, _auth: None = Depends(verify_admin_token)
) -> JSONResponse:
    cid = str(uuid.uuid4())
    if (err := _require_db(cid)) is not None:
        return err
    data = await run_in_threadpool(observability.list_documents, load_config().database_url, site_id)
    return JSONResponse(content=data)


@app.get("/v1/admin/documents/{document_id}")
async def admin_document(
    document_id: str, _auth: None = Depends(verify_admin_token)
) -> JSONResponse:
    cid = str(uuid.uuid4())
    if (err := _require_db(cid)) is not None:
        return err
    data = await run_in_threadpool(observability.get_document, load_config().database_url, document_id)
    return JSONResponse(content=data)


# ── Site profile: draft → review → activate (F1 Phase 4) ───────────────────────
# The drafter proposes; a human reviews the listed/fetched draft and explicitly activates it.
# Nothing here auto-activates. Works with the in-memory store too (drafts ephemeral).


@app.post("/v1/admin/site-profile/draft")
async def admin_site_profile_draft(
    req: SiteProfileDraftRequest,
    request: Request,
    x_correlation_id: str = Header("", alias="X-Correlation-ID"),
    _auth: None = Depends(verify_admin_token),
) -> JSONResponse:
    """LLM-draft a site profile from the description (+ a KB sample) and store it as a DRAFT."""
    from copilot.profile_drafter import DrafterError, draft_profile
    from copilot.site_profile import profile_to_dict

    cid = x_correlation_id or str(uuid.uuid4())
    if not req.description.strip():
        return _error("invalid_request", "A `description` is required to draft a profile", cid, 400)

    # Seed the drafter with real site content from the KB when available.
    corpus = ""
    try:
        from copilot.knowledge import get_knowledge_index

        results = get_knowledge_index().retrieve(req.sample_query or req.description)
        corpus = "\n\n".join(chunk.text for chunk, _ in results[:4])
    except Exception:
        corpus = ""  # no KB → draft from the description alone

    try:
        profile = await draft_profile(req.description, corpus)
    except DrafterError as exc:
        return _error("draft_failed", str(exc), cid, 502)

    version = await request.app.state.profile_store.save_draft(profile, source="drafted")
    return JSONResponse(
        content={"version": version, "status": "draft", "profile": profile_to_dict(profile)}
    )


@app.post("/v1/admin/procedures/draft")
async def admin_procedures_draft(
    req: ProcedureDraftRequest,
    x_correlation_id: str = Header("", alias="X-Correlation-ID"),
    _auth: None = Depends(verify_admin_token),
) -> JSONResponse:
    """LLM-draft procedures from a partner document. Proposal only: nothing is stored or applied.

    The operator reviews `procedures` (steps listed in `ungrounded_steps` were not found in the
    document), then ingests `markdown` via /v1/admin/ingest and/or uploads `playbooks` through the
    ui-guide draft → activate flow.
    """
    from copilot.procedure_drafter import (
        ProcedureDraftError,
        draft_procedures,
        procedure_to_dict,
        procedures_to_markdown,
        procedures_to_playbooks,
    )

    cid = x_correlation_id or str(uuid.uuid4())
    if not req.text.strip():
        return _error("invalid_request", "A document `text` is required", cid, 400)
    try:
        procs = await draft_procedures(req.text, title=req.title)
    except ProcedureDraftError as exc:
        return _error("draft_failed", str(exc), cid, 502)
    return JSONResponse(content={
        "status": "draft",
        "procedures": [procedure_to_dict(p) for p in procs],
        "markdown": procedures_to_markdown(procs, req.title),
        "playbooks": procedures_to_playbooks(procs),
    })


@app.get("/v1/admin/site-profile")
async def admin_site_profile_list(
    request: Request, _auth: None = Depends(verify_admin_token)
) -> JSONResponse:
    rows = await request.app.state.profile_store.list_versions()
    for r in rows:  # created_at is a datetime → isoformat for JSON
        if r.get("created_at") is not None:
            r["created_at"] = r["created_at"].isoformat()
    return JSONResponse(content={"versions": rows})


async def _save_ui_guide_draft(
    request: Request, base_version: int | None, guide: Any, source: str
) -> int | None:
    """Draft = base profile (given version, else the active one, else the default) + this guide.
    None when `base_version` does not exist. Never activates."""
    import dataclasses

    from copilot.site_profile import DEFAULT_PROFILE

    store = request.app.state.profile_store
    if base_version is not None:
        base = await store.get(base_version)
        if base is None:
            return None
    else:
        base = await store.get_active() or DEFAULT_PROFILE
    return await store.save_draft(dataclasses.replace(base, ui_guide=guide), source=source)


@app.put("/v1/admin/site-profile/ui-guide")
async def admin_ui_guide_upload(
    req: UiGuideUploadRequest, request: Request, _auth: None = Depends(verify_admin_token)
) -> JSONResponse:
    """Store an operator-uploaded Host UI Guide as a DRAFT profile version (human activates)."""
    from copilot.site_profile import SiteProfileError, parse_ui_guide

    cid = str(uuid.uuid4())
    try:
        guide = parse_ui_guide(req.ui_guide)
    except SiteProfileError as exc:
        return _error("invalid_ui_guide", str(exc), cid, 400)
    version = await _save_ui_guide_draft(request, req.base_version, guide, "upload")
    if version is None:
        return _error("not_found", f"No site profile version {req.base_version}", cid, 404)
    return JSONResponse(content={
        "version": version, "status": "draft", "source": "upload", "ui_guide_sha256": guide.content_sha256,
    })


@app.post("/v1/admin/site-profile/ui-guide/fetch-well-known")
async def admin_ui_guide_fetch_well_known(
    req: UiGuideFetchRequest, request: Request, _auth: None = Depends(verify_admin_token)
) -> JSONResponse:
    """Fetch <COPILOT_SITE_ORIGIN>/.well-known/copilot-guide.json into a DRAFT. Admin-triggered
    only (never per chat); the URL is derived from config, so the caller cannot aim the fetch."""
    from copilot.crawl.fetcher import HttpFetcher
    from copilot.crawl.ssrf import SsrfError
    from copilot.site_profile import SiteProfileError, parse_ui_guide

    cid = str(uuid.uuid4())
    cfg = load_config()
    if not cfg.site_origin:
        return _error("site_origin_unset", "COPILOT_SITE_ORIGIN is not set", cid, 400)
    url = cfg.site_origin + "/.well-known/copilot-guide.json"
    fetcher = HttpFetcher(
        timeout=5.0, user_agent=cfg.crawl_user_agent, allow_private=cfg.crawl_allow_private, max_bytes=65536
    )
    try:
        fetched = await run_in_threadpool(fetcher, url)
    except SsrfError as exc:
        return _error("ssrf_rejected", str(exc), cid, 400)
    except Exception as exc:
        return _error("guide_fetch_failed", f"fetch failed ({type(exc).__name__})", cid, 502)
    finally:
        fetcher.close()
    if fetched.status != 200:
        return _error("guide_fetch_failed", f"guide fetch returned HTTP {fetched.status}", cid, 502)
    if fetched.truncated:
        return _error("guide_too_large", "guide exceeds 64 KiB", cid, 413)
    if fetched.content_type.split(";")[0].strip().lower() != "application/json":
        return _error("guide_bad_content_type", "guide must be served as application/json", cid, 502)
    try:
        guide = parse_ui_guide(json.loads(fetched.text))
    except (ValueError, SiteProfileError) as exc:
        return _error("invalid_ui_guide", str(exc), cid, 400)
    version = await _save_ui_guide_draft(request, req.base_version, guide, "well_known")
    if version is None:
        return _error("not_found", f"No site profile version {req.base_version}", cid, 404)
    return JSONResponse(content={
        "version": version, "status": "draft", "source": "well_known",
        "ui_guide_sha256": guide.content_sha256, "url": url,
    })


@app.get("/v1/admin/site-profile/{version}")
async def admin_site_profile_get(
    version: int, request: Request, _auth: None = Depends(verify_admin_token)
) -> JSONResponse:
    from copilot.site_profile import profile_to_dict

    cid = str(uuid.uuid4())
    profile = await request.app.state.profile_store.get(version)
    if profile is None:
        return _error("not_found", f"No site profile version {version}", cid, 404)
    return JSONResponse(content={"version": version, "profile": profile_to_dict(profile)})


@app.post("/v1/admin/site-profile/{version}/activate")
async def admin_site_profile_activate(
    version: int, request: Request, _auth: None = Depends(verify_admin_token)
) -> JSONResponse:
    """Activate a drafted version (the human review gate) and refresh the live singleton."""
    from copilot.profile_store import ProfileNotFound
    from copilot.site_profile import SiteProfileError, render_ui_guide, set_db_active_profile

    cid = str(uuid.uuid4())
    store = request.app.state.profile_store
    # Re-validate the stored draft BEFORE activating: a guide that no longer parses (or renders
    # over its cap) must never go live.
    try:
        profile = await store.get(version)
    except SiteProfileError as exc:
        return _error("invalid_ui_guide", str(exc), cid, 422)
    if profile is None:
        return _error("not_found", f"No site profile version {version}", cid, 404)
    if profile.ui_guide is not None and len(render_ui_guide(profile.ui_guide)) > 6000:
        return _error("invalid_ui_guide", "rendered ui_guide exceeds 6000 chars", cid, 422)
    try:
        previous = await store.get_active()
    except SiteProfileError:
        previous = None
    try:
        await store.activate(version)
    except ProfileNotFound:
        return _error("not_found", f"No site profile version {version}", cid, 404)
    # Take effect immediately (single-worker default). Multi-worker would need a restart / re-read.
    set_db_active_profile(await store.get_active())
    new_sha = profile.ui_guide.content_sha256 if profile.ui_guide is not None else ""
    old_sha = previous.ui_guide.content_sha256 if previous is not None and previous.ui_guide is not None else ""
    return JSONResponse(content={
        "version": version, "status": "active",
        "ui_guide": {"sha256": new_sha, "previous_sha256": old_sha, "changed": new_sha != old_sha},
    })

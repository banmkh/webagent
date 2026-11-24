"""Environment loading for the co-pilot agent.

Keys: OPENROUTER_API_KEY, COPILOT_MODEL, CLASSIFY_MODEL, COPILOT_CLASSIFY_MAX_TOKENS,
      COPILOT_SITE_PROFILE_PATH, COPILOT_SITE_PROFILE,
      COPILOT_HISTORY_MAX_TURNS, COPILOT_HISTORY_MAX_CHARS,
      HOST_API_BASE_URL,
      DEV_VERIFY_CODE, PLAN_TTL_SECONDS, COPILOT_SERVICE_TOKEN, COPILOT_DEV_MODE,
      KNOWLEDGE_DIR, KB_TOP_K, KB_MIN_SCORE, EMBED_MODEL, KB_SOURCE_BASE_URL,
      EVAL_ENABLED, EVAL_MODEL, EVAL_MIN, EVAL_MAX_ATTEMPTS, EVAL_STRONG_SCORE,
      COPILOT_CORS_ORIGINS, DATABASE_URL, CRAWL_MAX_PAGES, CRAWL_TIMEOUT,
      CRAWL_USER_AGENT, CRAWL_ALLOW_PRIVATE, CRAWL_KNOWLEDGE_GATE,
      CRAWL_KNOWLEDGE_MARGIN, COPILOT_UI_AGENT_ENABLED, COPILOT_SITE_ORIGIN,
      COPILOT_UI_STEP_MAX_TOKENS, COPILOT_MAX_UI_STEPS, COPILOT_USAGE_LOG,
      COPILOT_EXTENSION_ENABLED, COPILOT_EXTENSION_ALLOWED_ORIGINS, COPILOT_EXTENSION_DENY_HOSTS,
      COPILOT_EXTENSION_TOKEN_TTL_DAYS, COPILOT_EXTENSION_RATE_PER_MIN, COPILOT_EXTENSION_RATE_PER_DAY,
      COPILOT_PAGE_QA_ENABLED, KB_BACKEND.
Never log the API key or service_token.
"""

import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    openrouter_api_key: str
    model: str
    host_api_base_url: str
    dev_verify_code: str
    plan_ttl_seconds: int
    service_token: str       # Shared-secret bearer for service-to-service auth
    dev_mode: bool           # True = dev/test; False = production enforcement
    # Execution mode (ADR-0005 Option A). "dispatch" (default): the copilot executes
    # actions itself via the ExecutionAdapter (HTTP to HOST_API_BASE_URL).
    # "host_delegated": the copilot is a PLAN-ONLY planner — /v1/chat (L1) and
    # /v1/confirm (L2/L3, post-claim) return {"status":"execute", tool_name, args,
    # plan_id} and the HOST backend executes the tool in-process under the user's
    # own session. In this mode the caller is the host backend itself (behind
    # COPILOT_SERVICE_TOKEN) and host_context.user_ref/roles are trusted verbatim.
    execution_mode: str = "dispatch"
    # Defaults preserve existing positional/keyword Config(...) call sites in tests.
    classify_model: str = ""                     # Classify model override; empty → fall back to `model`
    classify_max_tokens: int = 128               # Own (small) output cap for classify: it emits only a short JSON
                                                 # verdict, so a tiny budget lets classification keep working when
                                                 # credit is too low for a full answer. Bumped 64→128 so the added
                                                 # `standalone_query` follow-up field (conversation memory) can't
                                                 # truncate the routing verdict; still tiny on the free/shim tier.
    # Conversation memory: prior turns are client-supplied, server-sanitized, and injected as a
    # labeled context-only note. These bound the INPUT the small classify model sees per request —
    # real pressure on the unfunded OpenRouter / local claude-shim tier (cf. classify_max_tokens).
    history_max_turns: int = 3                    # Prior turns injected for referent resolution; clamped [0,10] at load.
                                                 # 0 = feature off (kill switch).
    history_max_chars: int = 400                 # Per-turn text cap after sanitize (control chars stripped, then clamp).
    # Slice B tool chaining: per-entry cap on an executed tool's output as rendered into the
    # classify note (the full value is still available to "$result:" refs). Bounds the input
    # the small classify model sees; generated descriptions run ~1-3k chars.
    chain_output_max_chars: int = 6000
    # Real L3 second factor (challenge codes, guardrails.ChallengeVerifier):
    verify_max_attempts: int = 3   # wrong codes before the plan is burned (verification_locked)
    verify_pepper: str = ""        # HMAC key for stored challenge digests; falls back to service_token
    knowledge_dir: str = "helpdesk-vault/knowledge"  # Directory of markdown/text docs for the RAG corpus
    kb_top_k: int = 4                            # Retriever top-K
    kb_min_score: float = 0.3                    # Retriever min cosine-score threshold (below → abstain)
    kb_site_domain: str = ""                     # Pin Pg retrieval to one site's corpus; "" = unscoped (incident 2026-07-16)
    kb_backend: str = "auto"                     # KB_BACKEND: auto (pg iff DATABASE_URL) | memory | pg
    embed_model: str = "BAAI/bge-small-en-v1.5"  # FastEmbedEmbedder model name
    source_base_url: str = ""                    # If set, citations get url = base + chunk.source; empty → no url
    eval_enabled: bool = True                    # Runtime gate for the groundedness/relevance critic loop
    eval_model: str = ""                         # Critic model override; empty → fall back to `model`
    eval_min: int = 3                             # Minimum groundedness/relevance score (1-5) to pass the critic
    eval_max_attempts: int = 1                    # Max regenerate attempts; hard-clamped to [0, 3] at load time
    eval_strong_score: float = 0.75               # Top rag_results score at/above which the critic is skipped
    cors_origins: tuple[str, ...] = ()            # Browser origins allowed to call the API; empty → no CORS headers
    database_url: str = ""                        # Postgres DSN; empty → in-memory plan store + retriever (dev/tests)
    crawl_max_pages: int = 50                     # Hard cap on pages fetched per crawl
    crawl_timeout: float = 10.0                   # Per-fetch timeout (seconds) for the crawler
    crawl_user_agent: str = "copilot-crawler/0.1" # User-Agent sent by the crawler + used for robots.txt rules
    crawl_allow_private: bool = False             # DEV ONLY: allow crawling private/loopback hosts (SSRF guard off)
    crawl_knowledge_gate: bool = True             # Embedding-centroid gate: drop clearly catalog-side pages during crawl
    crawl_knowledge_margin: float = 0.05          # Drop only when keep-vs-drop score < -margin (borderline pages kept)
    # Result narration (see narrate.py): one post-execution LLM call turning the raw API body
    # into a short natural-language answer. OFF by default — +1 LLM call ≈ +5-10 s/action on the
    # free/shim tier. Presentation-only and fail-open; the structured result stays authoritative.
    narrate_results: bool = False                 # NARRATE_RESULTS env; "true"/"1" to enable
    narrate_max_tokens: int = 160                 # Output cap for the narration call
    # User auth (CDP-style signed JWT). Empty public key → auth disabled → every
    # caller is a guest (docs Q&A only; action features refused). See auth.py.
    auth_public_key: str = ""                     # Host's PEM public key that signs user JWTs; empty → guest-only
    auth_issuer: str = ""                         # Expected `iss` claim (verified when set)
    auth_audience: str = ""                       # Expected `aud` claim (verified when set)
    auth_algorithms: tuple[str, ...] = ("EdDSA", "ES256")  # Accepted JWT signature algorithms
    # DOM-agent UI steps (ui_agent.py). Off by default: a dom_snapshot is validated then dropped.
    ui_agent_enabled: bool = False                # COPILOT_UI_AGENT_ENABLED kill switch
    site_origin: str = ""                         # Pinned scheme://host[:port] of the host site; "" = unpinned (dev)
    ui_step_max_tokens: int = 512                 # classify max_tokens only when a snapshot is present
    max_ui_steps: int = 8                         # UI steps per user message; clamped [1, 8]
    usage_log_path: str = ""                      # If set, per-request LLM usage lines are also appended here
    # Open-web extension (principal.py / ui_origin.py). Off by default: with it off, personal
    # `wa_pt_` bearers are ignored and the admin token routes answer 404.
    extension_enabled: bool = False               # COPILOT_EXTENSION_ENABLED
    extension_allowed_origins: tuple[str, ...] = ()  # optional allowlist; empty = any public origin (user grant is the opt-in)
    extension_deny_hosts: tuple[str, ...] = ()    # extra denied hosts (exact or ".suffix"); adds to the built-in list
    extension_token_ttl_days: int = 30            # personal token lifetime, clamped [1, 365]
    extension_rate_per_min: int = 30              # per-token requests per minute, clamped [1, 600]
    extension_rate_per_day: int = 500             # per-token requests per UTC day, clamped [1, 100000]
    page_qa_enabled: bool = False                 # COPILOT_PAGE_QA_ENABLED (personal principals with v2 only)
    # Extension accounts + quota (accounts.py, ext_routes.py). Only active with extension_enabled.
    ext_signup: str = "off"                       # COPILOT_EXT_SIGNUP: off | invite | open
    ext_invite_code: str = ""                     # COPILOT_EXT_INVITE_CODE (required, >= 12 chars, for invite)
    ext_guest_enabled: bool = False               # COPILOT_EXT_GUEST_ENABLED: anonymous device tokens
    ext_quota_account: int = 200                  # messages / UTC day per account (admin may override per account)
    ext_quota_guest: int = 20                     # messages / UTC day per guest device
    ext_guest_daily_cost_usd: float = 1.0         # shared billed-spend cap across ALL guests per UTC day
    ext_guest_mints_per_ip_day: int = 5           # guest tokens one IP may obtain per UTC day
    ext_guest_token_ttl_days: int = 7
    ext_history_days: int = 30                    # server-side account history retention
    feedback_case_days: int = 60                  # 👎 context cases (what the agent saw) retention


ORIGIN_RE = re.compile(r"^https?://[^/?#\s]+$", re.IGNORECASE)


def _normalize_origin(raw: str) -> str:
    """Lower-case a scheme://host[:port] origin (one trailing slash tolerated). Anything else
    (path, query, fragment, other scheme) is returned unchanged for validate_config to reject."""
    value = raw.strip()
    bare = value[:-1] if value.endswith("/") else value
    return bare.lower() if ORIGIN_RE.match(bare) else value


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("true", "1", "yes")


def _clamped(name: str, default: int, lo: int, hi: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = default
    return max(lo, min(hi, value))


def _float(name: str, default: float, lo: float, hi: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw) if raw else default
    except ValueError:
        value = default
    return max(lo, min(hi, value))


def load_config() -> Config:
    dev_mode_raw = os.environ.get("COPILOT_DEV_MODE", "true")
    dev_mode = dev_mode_raw.strip().lower() not in ("false", "0")
    eval_enabled_raw = os.environ.get("EVAL_ENABLED", "true")
    eval_enabled = eval_enabled_raw.strip().lower() not in ("false", "0")
    # Hard clamp: a misconfigured env var can't turn the regenerate loop into a cost-DoS.
    eval_max_attempts = max(0, min(3, int(os.environ.get("EVAL_MAX_ATTEMPTS", "1"))))
    # Auth public key: a file path wins; else an inline PEM (env-friendly \n escapes unwrapped).
    auth_public_key = os.environ.get("COPILOT_AUTH_PUBLIC_KEY", "")
    auth_key_path = os.environ.get("COPILOT_AUTH_PUBLIC_KEY_PATH", "")
    if auth_key_path:
        try:
            with open(auth_key_path, encoding="utf-8") as f:
                auth_public_key = f.read()
        except OSError:
            auth_public_key = ""
    elif "\\n" in auth_public_key:
        auth_public_key = auth_public_key.replace("\\n", "\n")
    auth_algorithms = tuple(
        a.strip() for a in os.environ.get("COPILOT_AUTH_ALGORITHMS", "EdDSA,ES256").split(",") if a.strip()
    ) or ("EdDSA", "ES256")
    return Config(
        openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
        model=os.environ.get("COPILOT_MODEL", "openai/gpt-4o-mini"),
        classify_model=os.environ.get("CLASSIFY_MODEL", ""),
        classify_max_tokens=int(os.environ.get("COPILOT_CLASSIFY_MAX_TOKENS", "128")),
        # Hard clamp [0,10]: a misconfigured env var can't balloon the classify input budget.
        history_max_turns=max(0, min(10, int(os.environ.get("COPILOT_HISTORY_MAX_TURNS", "3")))),
        history_max_chars=max(0, int(os.environ.get("COPILOT_HISTORY_MAX_CHARS", "400"))),
        chain_output_max_chars=max(200, int(os.environ.get("COPILOT_CHAIN_OUTPUT_MAX_CHARS", "6000"))),
        host_api_base_url=os.environ.get("HOST_API_BASE_URL", "http://localhost:8000"),
        dev_verify_code=os.environ.get("DEV_VERIFY_CODE", "000000"),
        verify_max_attempts=max(1, int(os.environ.get("COPILOT_VERIFY_MAX_ATTEMPTS", "3"))),
        verify_pepper=os.environ.get("COPILOT_VERIFY_PEPPER", "") or os.environ.get("COPILOT_SERVICE_TOKEN", ""),
        plan_ttl_seconds=int(os.environ.get("PLAN_TTL_SECONDS", "900")),
        service_token=os.environ.get("COPILOT_SERVICE_TOKEN", ""),
        dev_mode=dev_mode,
        execution_mode=os.environ.get("COPILOT_EXECUTION_MODE", "dispatch").strip().lower(),
        knowledge_dir=os.environ.get("KNOWLEDGE_DIR", "helpdesk-vault/knowledge"),
        kb_top_k=int(os.environ.get("KB_TOP_K", "4")),
        kb_min_score=float(os.environ.get("KB_MIN_SCORE", "0.3")),
        kb_site_domain=os.environ.get("KB_SITE_DOMAIN", "").strip(),
        kb_backend=os.environ.get("KB_BACKEND", "auto").strip().lower() or "auto",
        embed_model=os.environ.get("EMBED_MODEL", "BAAI/bge-small-en-v1.5"),
        source_base_url=os.environ.get("KB_SOURCE_BASE_URL", ""),
        eval_enabled=eval_enabled,
        eval_model=os.environ.get("EVAL_MODEL", ""),
        eval_min=int(os.environ.get("EVAL_MIN", "3")),
        eval_max_attempts=eval_max_attempts,
        eval_strong_score=float(os.environ.get("EVAL_STRONG_SCORE", "0.75")),
        cors_origins=tuple(
            o.strip() for o in os.environ.get("COPILOT_CORS_ORIGINS", "").split(",") if o.strip()
        ),
        database_url=os.environ.get("DATABASE_URL", ""),
        crawl_max_pages=max(1, int(os.environ.get("CRAWL_MAX_PAGES", "50"))),
        crawl_timeout=float(os.environ.get("CRAWL_TIMEOUT", "10.0")),
        crawl_user_agent=os.environ.get("CRAWL_USER_AGENT", "copilot-crawler/0.1"),
        crawl_allow_private=os.environ.get("CRAWL_ALLOW_PRIVATE", "").strip().lower() in ("true", "1", "yes"),
        crawl_knowledge_gate=os.environ.get("CRAWL_KNOWLEDGE_GATE", "true").strip().lower() not in ("false", "0", "no"),
        crawl_knowledge_margin=float(os.environ.get("CRAWL_KNOWLEDGE_MARGIN", "0.05")),
        narrate_results=os.environ.get("NARRATE_RESULTS", "").strip().lower() in ("true", "1", "yes"),
        narrate_max_tokens=max(32, int(os.environ.get("COPILOT_NARRATE_MAX_TOKENS", "160"))),
        auth_public_key=auth_public_key,
        auth_issuer=os.environ.get("COPILOT_AUTH_ISSUER", ""),
        auth_audience=os.environ.get("COPILOT_AUTH_AUDIENCE", ""),
        auth_algorithms=auth_algorithms,
        ui_agent_enabled=os.environ.get("COPILOT_UI_AGENT_ENABLED", "").strip().lower() in ("true", "1", "yes"),
        site_origin=_normalize_origin(os.environ.get("COPILOT_SITE_ORIGIN", "")),
        ui_step_max_tokens=max(128, int(os.environ.get("COPILOT_UI_STEP_MAX_TOKENS", "512"))),
        max_ui_steps=max(1, min(8, int(os.environ.get("COPILOT_MAX_UI_STEPS", "8")))),
        usage_log_path=os.environ.get("COPILOT_USAGE_LOG", "").strip(),
        extension_enabled=_flag("COPILOT_EXTENSION_ENABLED"),
        extension_allowed_origins=tuple(
            _normalize_origin(o) for o in os.environ.get("COPILOT_EXTENSION_ALLOWED_ORIGINS", "").split(",") if o.strip()
        ),
        extension_deny_hosts=tuple(
            h.strip().lower() for h in os.environ.get("COPILOT_EXTENSION_DENY_HOSTS", "").split(",") if h.strip()
        ),
        extension_token_ttl_days=_clamped("COPILOT_EXTENSION_TOKEN_TTL_DAYS", 30, 1, 365),
        extension_rate_per_min=_clamped("COPILOT_EXTENSION_RATE_PER_MIN", 30, 1, 600),
        extension_rate_per_day=_clamped("COPILOT_EXTENSION_RATE_PER_DAY", 500, 1, 100000),
        page_qa_enabled=_flag("COPILOT_PAGE_QA_ENABLED"),
        ext_signup=os.environ.get("COPILOT_EXT_SIGNUP", "off").strip().lower() or "off",
        ext_invite_code=os.environ.get("COPILOT_EXT_INVITE_CODE", "").strip(),
        ext_guest_enabled=_flag("COPILOT_EXT_GUEST_ENABLED"),
        ext_quota_account=_clamped("COPILOT_EXT_QUOTA_ACCOUNT", 200, 1, 100000),
        ext_quota_guest=_clamped("COPILOT_EXT_QUOTA_GUEST", 20, 1, 10000),
        ext_guest_daily_cost_usd=_float("COPILOT_EXT_GUEST_DAILY_COST_USD", 1.0, 0.0, 1000.0),
        ext_guest_mints_per_ip_day=_clamped("COPILOT_EXT_GUEST_MINTS_PER_IP_DAY", 5, 1, 1000),
        ext_guest_token_ttl_days=_clamped("COPILOT_EXT_GUEST_TOKEN_TTL_DAYS", 7, 1, 90),
        ext_history_days=_clamped("COPILOT_EXT_HISTORY_DAYS", 30, 1, 3650),
        feedback_case_days=_clamped("COPILOT_FEEDBACK_CASE_DAYS", 60, 1, 365),
    )


def validate_config(cfg: Config) -> None:
    """Raise RuntimeError on insecure / invalid config combinations.

    Fail fast at startup rather than allow misconfigured production deployments
    to silently degrade security guarantees.
    """
    if cfg.execution_mode not in ("dispatch", "host_delegated"):
        raise RuntimeError(
            f"COPILOT_EXECUTION_MODE must be 'dispatch' or 'host_delegated', "
            f"got {cfg.execution_mode!r}."
        )
    if cfg.execution_mode == "host_delegated" and not cfg.dev_mode and not cfg.service_token:
        raise RuntimeError(
            "COPILOT_EXECUTION_MODE=host_delegated trusts host_context.user_ref/roles "
            "from the caller, so production (COPILOT_DEV_MODE=false) requires "
            "COPILOT_SERVICE_TOKEN to be set — only the authenticated host backend "
            "may supply identity."
        )
    if cfg.kb_backend not in ("auto", "memory", "pg"):
        raise RuntimeError(f"KB_BACKEND must be 'auto', 'memory' or 'pg', got {cfg.kb_backend!r}.")
    if cfg.kb_backend == "pg" and not cfg.database_url:
        raise RuntimeError("KB_BACKEND=pg requires DATABASE_URL.")
    if cfg.site_origin and not ORIGIN_RE.match(cfg.site_origin):
        raise RuntimeError(
            f"COPILOT_SITE_ORIGIN must be scheme://host[:port] (http or https, no path, query "
            f"or fragment), got {cfg.site_origin!r}."
        )
    if cfg.extension_enabled and not cfg.ui_agent_enabled:
        raise RuntimeError(
            "COPILOT_EXTENSION_ENABLED=true requires COPILOT_UI_AGENT_ENABLED=true: the extension "
            "drives the DOM-agent path."
        )
    if cfg.extension_enabled and not cfg.dev_mode and not cfg.service_token:
        raise RuntimeError(
            "COPILOT_EXTENSION_ENABLED in production requires COPILOT_SERVICE_TOKEN: it authenticates "
            "the admin token routes and keeps non-personal callers gated."
        )
    if cfg.extension_enabled and not cfg.dev_mode and not cfg.database_url:
        raise RuntimeError(
            "COPILOT_EXTENSION_ENABLED in production requires DATABASE_URL: personal tokens must "
            "survive restarts and be revocable across workers."
        )
    if cfg.ext_signup not in ("off", "invite", "open"):
        raise RuntimeError(f"COPILOT_EXT_SIGNUP must be off, invite or open, got {cfg.ext_signup!r}.")
    if cfg.ext_signup == "invite" and len(cfg.ext_invite_code) < 12:
        raise RuntimeError("COPILOT_EXT_SIGNUP=invite requires COPILOT_EXT_INVITE_CODE of at least 12 characters.")
    for origin in cfg.extension_allowed_origins:
        if not ORIGIN_RE.match(origin):
            raise RuntimeError(f"COPILOT_EXTENSION_ALLOWED_ORIGINS entry is not scheme://host[:port]: {origin!r}.")
    if cfg.ui_agent_enabled and not cfg.dev_mode and not cfg.site_origin and not cfg.extension_enabled:
        raise RuntimeError(
            "COPILOT_UI_AGENT_ENABLED=true requires COPILOT_SITE_ORIGIN in production "
            "(COPILOT_DEV_MODE=false): the snapshot origin must be pinned to the host site."
        )
    if not cfg.dev_mode:
        if cfg.dev_verify_code == "000000" or len(cfg.dev_verify_code) < 6:
            raise RuntimeError(
                "COPILOT_DEV_MODE=false requires a strong DEV_VERIFY_CODE "
                "(at least 6 characters, not the default '000000'). "
                "Set a strong code or wire a real 2FA verifier before deploying."
            )
        if cfg.crawl_allow_private:
            raise RuntimeError(
                "CRAWL_ALLOW_PRIVATE cannot be enabled in production (COPILOT_DEV_MODE=false): "
                "it disables the crawler's SSRF guard and would allow fetching internal/cloud-"
                "metadata addresses. It is a local-development convenience only."
            )

    # Fail fast on a configured-but-broken site profile (bad JSON, unknown keys, wrong types,
    # oversized fields) rather than surfacing it on the first chat request. Deferred import keeps
    # config.py free of module-load coupling (mirrors actions.py's manifest import). Unconfigured
    # → load_profile() returns None and raises nothing.
    from copilot.site_profile import SiteProfileError, load_profile

    try:
        load_profile()
    except SiteProfileError as exc:
        raise RuntimeError(f"invalid site profile: {exc}") from exc

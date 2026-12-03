"""User management for a signed-in admin: the page /admin/users and its API /v1/admin/panel/*.

  POST /v1/admin/panel/login     {username, password}              → cookie
  POST /v1/admin/panel/logout
  GET  /v1/admin/panel/me                                          → {username, must_change}
  POST /v1/admin/panel/password  {password, new_password}          → new cookie, other sessions end
  GET  /v1/admin/panel/summary                                     → accounts with usage, guests, totals
  *    /v1/admin/panel/accounts  (list, create, PATCH)             → the same handlers as /v1/admin/ext/accounts
  GET  /v1/admin/panel/feedback                                    → the same handler as /v1/admin/ext/feedback

Conversations and stored page cases are never served here. Every change needs the header
`X-WebAgent-Admin: 1` besides the SameSite=Strict cookie: another site cannot send it without a CORS
preflight, which is refused. Until the first password is changed, only me / password / logout work.
"""

from __future__ import annotations

import datetime as _dt
import secrets
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from copilot import trace
from copilot.accounts import ACCOUNT_PREFIX, GLOBAL_GUEST_KEY, GUEST_PREFIX, USERNAME_RE, check_password_or_dummy, normalize_username, utc_day
from copilot.admin_page import ADMIN_HTML
from copilot.admin_users import SESSION_HOURS, Admin, admin_password_problem
from copilot.config import load_config
from copilot.ext_routes import _err, _ip, _json, build_admin_router, build_feedback_admin_router
from copilot.principal import PrincipalError, _Window

COOKIE, COOKIE_PATH, CSRF_HEADER = "wa_admin", "/v1/admin/panel", "X-WebAgent-Admin"
FAILS_PER_IP, FAILS_PER_NAME = 10, 50  # per 15 minutes; the name limit is high so strangers cannot lock the admin out
WEEK_DAYS = 7


class AdminLimits:
    def __init__(self) -> None:
        self.fail = _Window(span=900)

    def blocked(self, ip: str, username: str) -> bool:
        return self.fail.count("ip:" + ip) >= FAILS_PER_IP or self.fail.count("u:" + username) >= FAILS_PER_NAME

    def hit(self, ip: str, username: str) -> None:
        for key in ("ip:" + ip, "u:" + username):
            self.fail.hit(key, per_min=10**9)


async def _enabled() -> None:
    if not load_config().extension_enabled:
        raise HTTPException(status_code=404)


async def _same_site(request: Request) -> None:
    if request.method not in ("GET", "HEAD") and request.headers.get(CSRF_HEADER) != "1":
        raise PrincipalError("csrf", 403, "Missing request header")


async def signed_in(request: Request) -> Admin:
    await _enabled()
    await _same_site(request)
    session = request.cookies.get(COOKIE, "")
    admin = await request.app.state.admin_store.session_admin(session) if session else None
    if admin is None:
        raise PrincipalError("admin_sign_in_required", 401, "Sign in first")
    return admin


async def ready(admin: Admin = Depends(signed_in)) -> Admin:
    if admin.must_change:
        raise PrincipalError("password_change_required", 403, "Change the first password before anything else")
    return admin


def _with_cookie(request: Request, response: Response, session: str) -> Response:
    response.set_cookie(COOKIE, session, max_age=SESSION_HOURS * 3600, path=COOKIE_PATH, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https" or not load_config().dev_mode)
    return response


def _ok(content: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status, content=content, headers={"Cache-Control": "no-store"})


async def summary(request: Request) -> dict:
    """Who uses the extension and how much: counters only, no message text."""
    cfg, store = load_config(), request.app.state.account_store
    now = _dt.datetime.now(tz=_dt.timezone.utc)
    today, since = utc_day(now), utc_day(now - _dt.timedelta(days=WEEK_DAYS - 1))
    use: dict[str, dict[str, Any]] = {}
    for ref, day, messages, cost in await store.usage_since(since):
        u = use.setdefault(ref, {"today": 0, "cost_today": 0.0, "week": 0, "cost_week": 0.0, "last_day": ""})
        u["week"] += messages
        u["cost_week"] += cost
        u["last_day"] = max(u["last_day"], day)
        if day == today:
            u["today"] += messages
            u["cost_today"] += cost
    devices: dict[str, int] = {}
    for t in await request.app.state.token_store.list():
        if t.revoked_at is None and (t.expires_at is None or t.expires_at > now):
            devices[t.user_ref] = devices.get(t.user_ref, 0) + 1
    none = {"today": 0, "cost_today": 0.0, "week": 0, "cost_week": 0.0, "last_day": ""}
    accounts = [{**a.public(), **use.get(a.user_ref, none), "devices": devices.get(a.user_ref, 0),
                 "quota": cfg.ext_quota_account if a.daily_quota is None else a.daily_quota} for a in await store.list()]
    known = {ACCOUNT_PREFIX + a["username"] for a in accounts}
    # Tokens minted by hand (benchmarks, tests) have usage but no account to manage.
    others = [{"user_ref": r, **u} for r, u in sorted(use.items()) if r.startswith(ACCOUNT_PREFIX) and r not in known]
    guests = [u for r, u in use.items() if r.startswith(GUEST_PREFIX) and r != GLOBAL_GUEST_KEY]

    def total(rows: list[dict]) -> dict:
        return {k: round(sum(r[k] for r in rows), 6) for k in ("today", "cost_today", "week", "cost_week")}

    return {
        "accounts": accounts, "others": others, "default_quota": cfg.ext_quota_account, "signup": cfg.ext_signup,
        "guests": {**total(guests), "people_today": sum(g["today"] > 0 for g in guests), "people_week": len(guests),
                   "enabled": cfg.ext_guest_enabled, "daily_cost_cap": cfg.ext_guest_daily_cost_usd},
        "total": total([*accounts, *others, *guests]),
    }


def build_router() -> APIRouter:
    router = APIRouter()
    panel = APIRouter(prefix=COOKIE_PATH)

    @router.get("/admin/users", response_class=HTMLResponse, dependencies=[Depends(_enabled)])
    async def page() -> HTMLResponse:
        nonce = secrets.token_urlsafe(16)
        return HTMLResponse(ADMIN_HTML.replace("__NONCE__", nonce), headers={
            "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; "
                                       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            "X-Frame-Options": "DENY", "Cache-Control": "no-store", "X-Robots-Tag": "noindex"})

    @panel.post("/login", dependencies=[Depends(_enabled), Depends(_same_site)])
    async def login(request: Request) -> Response:
        body = await _json(request) or {}
        username = normalize_username(body["username"]) if isinstance(body.get("username"), str) else ""
        password = body.get("password") if isinstance(body.get("password"), str) else ""
        limits: AdminLimits = request.app.state.admin_limits
        ip = _ip(request)
        if limits.blocked(ip, username):
            return _err("rate_limited", "Too many failed sign-ins; wait 15 minutes", 429)
        store = request.app.state.admin_store
        admin = await store.get(username) if USERNAME_RE.match(username) else None
        if not check_password_or_dummy(password[:256], admin.pw_hash if admin else None) or admin is None:
            limits.hit(ip, username)
            trace.event("admin.login_failed", content={"username": username[:64]})
            return _err("invalid_credentials", "Wrong username or password", 401)
        trace.event("admin.login", content={"username": username})
        return _with_cookie(request, _ok({"username": username, "must_change": admin.must_change}), await store.open_session(username))

    @panel.post("/logout", dependencies=[Depends(signed_in)])
    async def logout(request: Request) -> Response:
        await request.app.state.admin_store.close_session(request.cookies.get(COOKIE, ""))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path=COOKIE_PATH)
        return response

    @panel.get("/me")
    async def me(admin: Admin = Depends(signed_in)) -> JSONResponse:
        return _ok({"username": admin.username, "must_change": admin.must_change})

    @panel.post("/password")
    async def change_password(request: Request, admin: Admin = Depends(signed_in)) -> Response:
        body = await _json(request) or {}
        limits: AdminLimits = request.app.state.admin_limits
        ip = _ip(request)
        if limits.blocked(ip, admin.username):
            return _err("rate_limited", "Too many wrong passwords; wait 15 minutes", 429)
        old = body.get("password") if isinstance(body.get("password"), str) else ""
        if not check_password_or_dummy(old[:256], admin.pw_hash):
            limits.hit(ip, admin.username)
            return _err("invalid_credentials", "The current password is wrong", 403)
        problem = admin_password_problem(body.get("new_password"), admin.username, old)
        if problem:
            return _err("invalid_password", problem, 400)
        store = request.app.state.admin_store
        await store.set_password(admin.username, body["new_password"], must_change=False)
        trace.event("admin.password_changed", content={"username": admin.username})
        return _with_cookie(request, _ok({"username": admin.username, "must_change": False}), await store.open_session(admin.username))

    @panel.get("/summary", dependencies=[Depends(ready)])
    async def get_summary(request: Request) -> JSONResponse:
        return _ok(await summary(request))

    router.include_router(panel)
    router.include_router(build_admin_router(ready, COOKIE_PATH + "/accounts"))
    router.include_router(build_feedback_admin_router(ready, COOKIE_PATH + "/feedback", cases=False))
    return router


def service_token_gate(verify_admin_token: Callable[..., Awaitable[None]]) -> Callable[..., Awaitable[None]]:
    """The gate of the same handlers under /v1/admin/ext/*: extension on, then the service token."""
    from fastapi import Header

    async def gate(authorization: str = Header("", alias="Authorization")) -> None:
        await _enabled()
        await verify_admin_token(authorization)

    return gate

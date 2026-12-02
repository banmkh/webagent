#!/usr/bin/env python3
"""Extension e2e smoke (open-web extension plan rev 2, PR2 B2.5).

Loads the bench build of the extension (`extension/dist-bench`) into Chrome for Testing, serves the
fixture pages from `widget/` on http://127.0.0.1:8080 (a bench origin, so no grant prompt), runs
the stub backend (scripts/ext_e2e_stub.py) and drives each case over the DevTools protocol through
the panel's bench-only `?tab=&autostart=&rid=` hook. No LLM and no real server are involved.

Branded Google Chrome (137+) ignores --load-extension, so this needs Chrome for Testing or
Chromium: CHROME_BIN, else the newest Playwright/Puppeteer download is used. Without one, every
case is reported SKIPPED (exit 0) — the unit suites still gate.

Usage:
  python3 scripts/ext_e2e.py [--out DIR] [--headed] [--only case,case] [--no-build]
Writes DIR/ext_e2e.json, DIR/ext_e2e.md and one panel screenshot per case.
"""
from __future__ import annotations

import argparse
import base64
import functools
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ext_e2e_stub  # noqa: E402

try:
    import websocket  # websocket-client
except ImportError:  # pragma: no cover
    websocket = None

SITE = "http://127.0.0.1:8080"
STUB_PORT = 8765
BACKEND = f"http://127.0.0.1:{STUB_PORT}"
PAGES = f"{SITE}/test-pages"


def find_chrome() -> str | None:
    if os.environ.get("CHROME_BIN"):
        return os.environ["CHROME_BIN"]
    home = Path.home()
    cands = sorted(glob.glob(str(home / ".cache/ms-playwright/chromium-*/chrome-linux*/chrome")))
    cands += sorted(glob.glob(str(home / ".cache/puppeteer/chrome/linux-*/chrome-linux64/chrome")))
    for name in ("chromium", "chromium-browser"):
        if p := shutil.which(name):
            cands.append(p)
    return cands[-1] if cands else None


# ── CDP plumbing ──────────────────────────────────────────────────────────────


class Target:
    """One DevTools websocket (a page or the extension service worker)."""

    def __init__(self, ws_url: str):
        self.ws = websocket.create_connection(ws_url, max_size=None, timeout=30)
        self._id = 0
        self.errors: list[str] = []

    def cmd(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        my = self._id
        self.ws.send(json.dumps({"id": my, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == my:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self._event(msg)

    def _event(self, msg: dict) -> None:
        m = msg.get("method")
        p = msg.get("params", {})
        if m == "Runtime.exceptionThrown":
            self.errors.append(p.get("exceptionDetails", {}).get("text", "exception"))
        elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
            self.errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", [])))

    def ev(self, expr: str, await_promise: bool = True):
        r = self.cmd("Runtime.evaluate", {"expression": expr, "awaitPromise": await_promise, "returnByValue": True})
        if "exceptionDetails" in r:
            raise RuntimeError(f"eval failed: {r['exceptionDetails'].get('text')} :: {expr[:120]}")
        return r.get("result", {}).get("value")

    def wait(self, expr: str, timeout: float = 20.0):
        end = time.time() + timeout
        while time.time() < end:
            try:
                v = self.ev(expr)
                if v:
                    return v
            except RuntimeError:
                pass
            time.sleep(0.2)
        raise TimeoutError(f"timed out waiting for: {expr[:160]}")

    def drain(self) -> None:
        self.ws.settimeout(0.05)
        try:
            while True:
                self._event(json.loads(self.ws.recv()))
        except Exception:
            pass
        finally:
            self.ws.settimeout(30)

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


class Browser:
    def __init__(self, chrome: str, ext_dir: Path, headed: bool, port: int = 9333):
        self.port = port
        self.udd = tempfile.mkdtemp(prefix="ext-e2e-")
        # Load a private COPY of the build: a later `npm run build:bench` (another run, another
        # backend) must never swap the extension under a browser that is still running.
        self.ext_copy = tempfile.mkdtemp(prefix="ext-build-")
        shutil.copytree(ext_dir, self.ext_copy, dirs_exist_ok=True)
        ext_dir = Path(self.ext_copy)
        args = [chrome, "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--no-sandbox",
                f"--remote-debugging-port={port}", "--remote-allow-origins=*", f"--user-data-dir={self.udd}",
                f"--disable-extensions-except={ext_dir}", f"--load-extension={ext_dir}",
                "--host-resolver-rules=MAP online.bank.example 127.0.0.1, MAP shop.e2e.test 127.0.0.1",
                "--window-size=1200,900", "about:blank"]
        if not headed:
            args.insert(1, "--headless=new")
        env = dict(os.environ)
        if headed:
            env.setdefault("DISPLAY", ":0")
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        self.ext_id = self._await_extension()

    def _json(self, path: str, method: str = "GET"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method)
        return json.loads(urllib.request.urlopen(req, timeout=5).read())

    def targets(self) -> list[dict]:
        return self._json("/json/list")

    def _await_extension(self) -> str:
        end = time.time() + 30
        while time.time() < end:
            try:
                for t in self.targets():
                    if t["type"] == "service_worker" and t["url"].startswith("chrome-extension://") and t["url"].endswith("/service-worker.js"):
                        return t["url"].split("/")[2]
            except Exception:
                pass
            time.sleep(0.25)
        raise RuntimeError("extension service worker never appeared (is this Chrome for Testing / Chromium?)")

    def sw(self) -> Target:
        """Attach to the extension service worker, waking it through a panel page if it stopped."""
        for _ in range(2):
            for t in self.targets():
                if t["type"] == "service_worker" and self.ext_id in t["url"]:
                    tg = Target(t["webSocketDebuggerUrl"])
                    tg.cmd("Runtime.enable")
                    tg.wait("typeof chrome.storage === 'object'", 10)  # bindings land just after start
                    return tg
            # The panel page connects a port, which wakes a stopped worker (the options page would not).
            p = self.open(f"chrome-extension://{self.ext_id}/sidepanel.html")
            time.sleep(1.5)
            self.close_target(p)
        raise RuntimeError("service worker target not found")

    def open(self, url: str) -> Target:
        t = self._json("/json/new?" + urllib.parse.quote(url, safe=""), method="PUT")
        tg = Target(t["webSocketDebuggerUrl"])
        tg.target_id = t["id"]  # type: ignore[attr-defined]
        tg.cmd("Runtime.enable")
        tg.cmd("Page.enable")
        return tg

    def close_target(self, tg: Target) -> None:
        try:
            self._json(f"/json/close/{tg.target_id}")  # type: ignore[attr-defined]
        except Exception:
            pass
        tg.close()

    def quit(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        shutil.rmtree(self.udd, ignore_errors=True)
        shutil.rmtree(self.ext_copy, ignore_errors=True)


# ── harness ───────────────────────────────────────────────────────────────────


class Harness:
    def __init__(self, br: Browser, stub: ext_e2e_stub.Stub, out: Path):
        self.br, self.stub, self.out = br, stub, out
        self.console_errors: list[str] = []

    def reset(self, token: str = ext_e2e_stub.GOOD_TOKEN) -> None:
        with self.stub.lock:
            self.stub.log.clear()
            self.stub.pending.clear()
        sw = self.br.sw()
        auth = {"token": token, "kind": "account", "username": "e2e"}
        sw.ev(f"chrome.storage.session.clear().then(() => chrome.storage.local.set({json.dumps({'auth': auth, 'backend': BACKEND})}))")
        sw.close()

    def tab_id(self, url: str) -> int:
        sw = self.br.sw()
        try:
            return sw.wait(f"chrome.tabs.query({{url: {json.dumps(url)}}}).then(t => t.length ? t[0].id : null)", 10)
        finally:
            sw.close()

    def page(self, url: str) -> tuple[Target, int]:
        pg = self.br.open(url)
        pg.wait("document.readyState === 'complete'")
        return pg, self.tab_id(url)

    def panel(self, tab: int, message: str | None, rid: str) -> Target:
        q = {"tab": str(tab)}
        if message:
            q |= {"autostart": message, "rid": rid}
        p = self.br.open(f"chrome-extension://{self.br.ext_id}/sidepanel.html?" + urllib.parse.urlencode(q))
        p.wait("document.querySelector('.panel') !== null")
        return p

    def shot(self, tg: Target, name: str) -> str:
        data = tg.cmd("Page.captureScreenshot", {"format": "png"})["data"]
        path = self.out / f"{name}.png"
        path.write_bytes(base64.b64decode(data))
        return str(path.relative_to(self.out))

    def chats(self) -> list[dict]:
        with self.stub.lock:
            return [r for r in self.stub.log if r["path"] == "/v1/chat"]

    def collect(self, *tgs: Target) -> None:
        for tg in tgs:
            tg.drain()
            self.console_errors += tg.errors

    @staticmethod
    def turns(p: Target) -> list[str]:
        return p.ev("[...document.querySelectorAll('.turn')].map(t => t.dataset.role + ': ' + t.textContent)")


def assert_(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


# ── cases ─────────────────────────────────────────────────────────────────────

# Finished = the LAST turn is an answer or a stop notice and nothing is running (earlier cases'
# turns stay in the worker's conversation, so "any answer exists" is not enough).
DONE = ("(() => { const t = [...document.querySelectorAll('.turn')].at(-1);"
        " return !!t && ['assistant','system'].includes(t.dataset.role) && !document.querySelector('[data-action=stop]') })()")


def e2e_exec_then_navigation_reinjects(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.panel(tab, "e2e:nav go to the cart", "nav")
    p.wait(DONE, 30)
    chats = h.chats()
    assert_(len(chats) == 2, f"expected 2 chat calls, got {len(chats)}; turns={h.turns(p)}")
    assert_(chats[1]["url"].endswith("/ext-cart.html"), f"second snapshot not from the new page: {chats[1]['url']}")
    assert_([c["cid"] for c in chats] == ["ext-nav-s0", "ext-nav-s1"], f"cids {[c['cid'] for c in chats]}")
    shot = h.shot(p, "nav")
    h.collect(p, pg)
    return {"chat_calls": len(chats), "turns": h.turns(p), "shot": shot}


def e2e_sw_stopped_midloop_resumes_from_card(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.panel(tab, "e2e:card add the shirt", "card")
    p.wait("document.querySelector('.card') !== null", 30)
    # Kill the extension worker the way Chrome does when it idles.
    p.cmd("ServiceWorker.enable")
    p.cmd("ServiceWorker.stopAllWorkers")
    time.sleep(1.0)
    h.br.close_target(p)
    p2 = h.panel(tab, None, "card")
    p2.wait("document.querySelector('.card') !== null", 20)
    p2.ev("document.querySelector('[data-action=confirm]').click()", await_promise=False)
    p2.wait(DONE, 30)
    added = pg.ev("document.getElementById('cart-msg').textContent")
    assert_(added == "Added Blue shirt to the cart.", f"click did not land after restart: {added!r}")
    confirms = [r for r in h.stub.log if r["path"].startswith("/v1/confirm/")]
    assert_(len(confirms) == 1, f"expected exactly one confirm, got {len(confirms)}")
    shot = h.shot(p2, "card_after_restart")
    h.collect(p2, pg)
    return {"confirm_calls": len(confirms), "turns": h.turns(p2), "shot": shot}


def e2e_l3_card_fixed_code(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.panel(tab, "e2e:l3 add the shirt", "l3")
    p.wait("document.querySelector('.card.card-l3 input[data-field=l3-code]') !== null", 30)
    p.ev("(() => { const i = document.querySelector('[data-field=l3-code]'); i.value = '123456';"
         " document.querySelector('[data-action=confirm]').click() })()", await_promise=False)
    p.wait("document.querySelector('.card-error') !== null", 20)
    not_yet = pg.ev("document.getElementById('cart-msg').textContent")
    assert_(not_yet != "Added Blue shirt to the cart.", "a wrong code must not run the step")
    card_shot = h.shot(p, "l3_card_wrong_code")
    p.ev("(() => { const i = document.querySelector('[data-field=l3-code]'); i.value = '000000';"
         " document.querySelector('[data-action=confirm]').click() })()", await_promise=False)
    p.wait(DONE, 30)
    added = pg.ev("document.getElementById('cart-msg').textContent")
    assert_(added == "Added Blue shirt to the cart.", f"click did not land after the right code: {added!r}")
    confirms = [r for r in h.stub.log if r["path"].startswith("/v1/confirm/")]
    codes = [r["code"] for r in confirms]
    assert_(codes == ["123456", "000000"], f"unexpected confirm codes: {codes!r}")
    shot = h.shot(p, "l3_card")
    h.collect(p, pg)
    return {"confirm_calls": len(confirms), "codes": codes, "shot": shot, "card_shot": card_shot}


def e2e_react_controlled_input(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.panel(tab, "e2e:react my name is Lan", "react")
    p.wait(DONE, 30)
    greet = pg.ev("document.getElementById('greeting').textContent")
    assert_(greet == "Hello, Lan", f"controlled input state not updated: {greet!r}")
    shot = h.shot(p, "react")
    h.collect(p, pg)
    return {"greeting": greet, "shot": shot}


def e2e_slider_range_drag(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.panel(tab, "e2e:slider points from 0.5 to 2", "slider")
    p.wait(DONE, 30)
    got = pg.ev("document.getElementById('points-out').textContent")
    assert_(got == "0.5-1.9", f"slider ended at {got!r}, not 0.5-1.9; turns={h.turns(p)}")
    last = h.turns(p)[-1]
    assert_("to 1.9 (the closest stop to 2)" in last and "now 1.9" in last, f"outcome not reported: {last!r}")
    stale = p.ev("document.querySelector('[data-banner=stale]') !== null")
    assert_(stale is False, "panel and worker of one build must not show the old-version notice")
    shot = h.shot(p, "slider")
    h.collect(p, pg)
    return {"range": got, "shot": shot}


def e2e_kept_menu_counts_as_a_change(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.panel(tab, "e2e:menu queue it", "menu")
    p.wait(DONE, 30)
    last = h.turns(p)[-1]
    assert_('clicked "Kept menu" | clicked "Queue it"' in last, f"a shown/hidden menu read as no change: {last!r}")
    h.collect(p, pg)
    return {"answer": last}


def e2e_shadow_and_srcdoc_iframe_fill(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.panel(tab, "e2e:deep fill both notes", "deep")
    p.wait(DONE, 30)
    shadow = pg.ev("document.getElementById('shadow-host').shadowRoot.getElementById('sn').value")
    frame = pg.ev("document.getElementById('frame').contentDocument.getElementById('fn').value")
    assert_(shadow == "from-shadow" and frame == "from-frame", f"deep fill failed: shadow={shadow!r} frame={frame!r}")
    shot = h.shot(p, "deep")
    h.collect(p, pg)
    return {"shadow": shadow, "frame": frame, "shot": shot}


def e2e_settle_dynamic_loading(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.panel(tab, "e2e:more load more items", "more")
    p.wait(DONE, 30)
    last = h.turns(p)[-1]
    assert_("no visible change" not in last, f"settle missed the late content: {last}")
    items = pg.ev("document.querySelectorAll('#items li').length")
    assert_(items == 2, f"items not loaded: {items}")
    shot = h.shot(p, "dynamic")
    h.collect(p, pg)
    return {"answer": last, "shot": shot}


def e2e_wrong_token_auth_error(h: Harness) -> dict:
    h.reset(token="wa_pt_e2e_wrong")
    pg, tab = h.page(f"{PAGES}/ext-fixtures.html")
    p = h.br.open(f"chrome-extension://{h.br.ext_id}/sidepanel.html?tab={tab}&autostart=e2e%3Anav&rid=bad")
    p.wait("document.querySelector('.panel') !== null")
    p.wait("document.body.textContent.includes('Sign in') || document.body.textContent.includes('session has expired')", 20)
    chats = h.chats()
    assert_(all(not c["authorized"] for c in h.stub.log), "a request was authorized with the wrong token")
    sw = h.br.sw()
    auth = sw.ev("chrome.storage.local.get('auth').then(v => v.auth || null)")
    sw.close()
    assert_(auth is None, "a rejected token was kept")
    shot = h.shot(p, "wrong_token")
    p.drain()
    pg.drain()
    return {"chat_calls": len(chats), "token_kept": auth is not None, "shot": shot}


def _zero_usage(h: Harness, url: str, name: str, expect: str) -> dict:
    h.reset()
    pg, tab = h.page(url)
    p = h.panel(tab, f"e2e:{name} sign me up", name)
    try:
        p.wait(f"document.body.textContent.includes({json.dumps(expect)})", 20)
    except TimeoutError:
        h.shot(p, f"{name}-FAILED")
        sw = h.br.sw()
        dump = sw.ev("chrome.storage.session.get(null).then(x => JSON.stringify(Object.fromEntries(Object.entries(x).map(([k, v]) => [k, k.startsWith('loop:') ? {phase: v.phase, stop: v.stop, origin: v.origin, message: v.message} : v]))).slice(0, 1500))")
        sw.close()
        raise AssertionError("worker state: " + str(dump))
    chats = h.chats()
    assert_(len(chats) == 0, f"{len(chats)} /v1/chat calls; expected none")
    shot = h.shot(p, name)
    h.collect(p, pg)
    return {"chat_calls": 0, "shot": shot}


def e2e_captcha_handoff_zero_usage_lines(h: Harness) -> dict:
    r = _zero_usage(h, f"{PAGES}/captcha-fixture.html", "captcha", "Only continue if you trust this site")
    r2 = _zero_usage(h, f"{PAGES}/clickfix-fixture.html", "clickfix", "Only continue if you trust this site")
    return {"captcha": r, "clickfix": r2}


def e2e_denied_origin_zero_usage_lines(h: Harness) -> dict:
    return _zero_usage(h, "http://online.bank.example:8080/test-pages/ext-fixtures.html", "denied", "does not work on this kind of site")


def e2e_ungranted_site_grant_button(h: Harness) -> dict:
    h.reset()
    pg, tab = h.page("http://shop.e2e.test:8080/test-pages/ext-fixtures.html")
    p = h.panel(tab, "e2e:nav go", "grant")
    p.wait("document.querySelector('[data-action=grant]') !== null", 20)
    assert_(len(h.chats()) == 0, "uploaded before the site was granted")
    shot = h.shot(p, "grant")
    h.collect(p, pg)
    return {"grant_button": True, "chat_calls": 0, "shot": shot}


def e2e_loads_with_no_console_errors(h: Harness) -> dict:
    p = h.br.open(f"chrome-extension://{h.br.ext_id}/options.html")
    p.wait("document.getElementById('backend').value !== ''")
    sw = h.br.sw()
    h.collect(p, sw)
    errs = [e for e in h.console_errors if "Failed to load resource" not in e]
    assert_(not errs, f"console errors: {errs[:5]}")
    return {"console_errors": len(errs)}


CASES = [
    e2e_exec_then_navigation_reinjects,
    e2e_sw_stopped_midloop_resumes_from_card,
    e2e_l3_card_fixed_code,
    e2e_react_controlled_input,
    e2e_slider_range_drag,
    e2e_kept_menu_counts_as_a_change,
    e2e_shadow_and_srcdoc_iframe_fill,
    e2e_settle_dynamic_loading,
    e2e_wrong_token_auth_error,
    e2e_captcha_handoff_zero_usage_lines,
    e2e_denied_origin_zero_usage_lines,
    e2e_ungranted_site_grant_button,
    e2e_loads_with_no_console_errors,
]


def serve_static(directory: Path, port: int) -> ThreadingHTTPServer:
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(directory))
    handler.log_message = lambda *a, **k: None  # type: ignore[assignment]
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "bench-results" / f"ext-e2e-{time.strftime('%Y%m%d-%H%M%S')}"))
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--no-build", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    only = {s.strip() for s in a.only.split(",") if s.strip()}
    cases = [c for c in CASES if not only or c.__name__ in only]

    chrome = find_chrome()
    if not chrome or websocket is None:
        why = "no Chrome for Testing / Chromium (set CHROME_BIN)" if not chrome else "websocket-client not installed"
        results = [{"case": c.__name__, "status": "SKIPPED", "reason": why} for c in cases]
        return report(out, results, chrome)

    ext = ROOT / "extension"
    if not a.no_build:
        env = dict(os.environ, WEBAGENT_BACKEND=BACKEND)
        subprocess.run(["npm", "run", "build:bench"], cwd=ext, env=env, check=True, stdout=subprocess.DEVNULL)

    static = serve_static(ROOT / "widget", 8080)
    stub_srv, stub = ext_e2e_stub.serve(STUB_PORT)
    br = Browser(chrome, ext / "dist-bench", a.headed)
    h = Harness(br, stub, out)
    results = []
    try:
        for case in cases:
            t0 = time.time()
            try:
                detail = case(h)
                results.append({"case": case.__name__, "status": "PASS", "seconds": round(time.time() - t0, 1), **detail})
            except Exception as e:  # noqa: BLE001 — every failure is reported, the run continues
                results.append({"case": case.__name__, "status": "FAIL", "seconds": round(time.time() - t0, 1),
                                "error": f"{type(e).__name__}: {e}"})
            for t in br.targets():  # close everything but the worker between cases
                if t["type"] == "page":
                    try:
                        br._json(f"/json/close/{t['id']}")
                    except Exception:
                        pass
    finally:
        br.quit()
        stub_srv.shutdown()
        static.shutdown()
    return report(out, results, chrome)


def report(out: Path, results: list[dict], chrome: str | None) -> int:
    (out / "ext_e2e.json").write_text(json.dumps({"chrome": chrome, "results": results}, indent=2, ensure_ascii=False))
    lines = ["# Extension e2e smoke", "", f"Browser: `{chrome or 'none'}`", "", "| case | status | detail |", "|---|---|---|"]
    for r in results:
        detail = r.get("error") or r.get("reason") or ", ".join(f"{k}={v}" for k, v in r.items()
                                                                   if k not in ("case", "status", "turns", "shot"))
        lines.append(f"| {r['case']} | {r['status']} | {str(detail).replace('|', '/')[:160]} |")
    (out / "ext_e2e.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nreport: {out}")
    return 1 if any(r["status"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())

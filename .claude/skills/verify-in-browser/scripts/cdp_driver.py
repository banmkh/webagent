#!/usr/bin/env python3
"""Reusable Chrome DevTools-Protocol harness for visually verifying the co-pilot widget.

Dependency: `websocket-client` (already installed). No Playwright/Puppeteer needed.

Headless by default (screenshots only). Set HEADED=1 to open a visible window on DISPLAY=:0
so the user can watch live — they must ACCEPT the Claude Code permission prompt for it to appear.

Adapt the flow() at the bottom for the scenario you're verifying, copy this file to the
scratchpad, and run it. See ../SKILL.md for the surrounding protocol and pitfalls.
"""
import base64, hashlib, hmac, json, os, subprocess, time, urllib.request
import websocket  # websocket-client

ORIGIN = os.environ.get("ORIGIN", "http://localhost:5173")
PORT = int(os.environ.get("CDP_PORT", "9222"))
HEADED = os.environ.get("HEADED") == "1"
SHOTS = os.environ.get("SHOTS", os.path.join(os.getcwd(), "shots"))
# steam-clone signing secret (backend/.env SECRET_KEY). Override via env if it changes.
SECRET_KEY = os.environ.get(
    "STEAMCLONE_SECRET_KEY",
    "changeme-64char-replace-this-with-a-real-secret-key-before-deploying",
)
os.makedirs(SHOTS, exist_ok=True)


def _b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint_token(user_id, role="dev", username="bob_dev", ttl=3600, scope=None):
    """HS256 {sub,role,username,exp[,scope]} signed with steam-clone SECRET_KEY (no PyJWT needed)."""
    now = int(time.time())
    claims = {"sub": user_id, "role": role, "username": username, "exp": now + ttl}
    if scope:
        claims["scope"] = scope
    h = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    p = _b64u(json.dumps(claims).encode())
    s = _b64u(hmac.new(SECRET_KEY.encode(), h + b"." + p, hashlib.sha256).digest())
    return (h + b"." + p + b"." + s).decode()


class Chrome:
    def __init__(self):
        self.udd = f"/tmp/cdp-profile-{PORT}"
        subprocess.run(["pkill", "-f", f"remote-debugging-port={PORT}"], capture_output=True)
        subprocess.run(["rm", "-rf", self.udd], capture_output=True)
        time.sleep(0.6)
        args = ["google-chrome", "--no-sandbox", "--disable-gpu",
                "--no-first-run", "--no-default-browser-check",
                f"--remote-debugging-port={PORT}", "--remote-allow-origins=*",
                "--window-size=1240,900", f"--user-data-dir={self.udd}", ORIGIN]
        env = dict(os.environ)
        if HEADED:
            env["DISPLAY"] = env.get("DISPLAY", ":0")
        else:
            args.insert(1, "--headless=new")
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        ws_url = self._await_page()
        self.ws = websocket.create_connection(ws_url, max_size=None)
        self._id = 0
        self.cmd("Page.enable"); self.cmd("Runtime.enable")
        self._sn = 0

    def _await_page(self):
        for _ in range(80):
            try:
                ts = json.loads(urllib.request.urlopen(f"http://localhost:{PORT}/json", timeout=1).read())
                pages = [t for t in ts if t["type"] == "page"]
                if pages:
                    return pages[0]["webSocketDebuggerUrl"]
            except Exception:
                pass
            time.sleep(0.25)
        raise RuntimeError("Chrome DevTools page target never appeared")

    def cmd(self, method, params=None):
        self._id += 1
        self.ws.send(json.dumps({"id": self._id, "method": method, "params": params or {}}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == self._id:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result")

    def ev(self, expr, await_promise=False):
        r = self.cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": await_promise})
        if "exceptionDetails" in r:
            raise RuntimeError("JS: " + r["exceptionDetails"].get("text", ""))
        return r["result"].get("value")

    def navigate(self, url):
        self.cmd("Page.navigate", {"url": url})
        for _ in range(80):
            try:
                if self.ev("document.readyState") == "complete":
                    return
            except Exception:
                pass
            time.sleep(0.25)

    def wait(self, cond_js, timeout=20):
        for _ in range(int(timeout * 4)):
            try:
                if self.ev(cond_js):
                    return True
            except Exception:
                pass
            time.sleep(0.25)
        return False

    def shot(self, label):
        self._sn += 1
        data = self.cmd("Page.captureScreenshot", {"format": "png"})["data"]
        fn = os.path.join(SHOTS, f"{self._sn:02d}_{label}.png")
        open(fn, "wb").write(base64.b64decode(data))
        print("  📸", fn)
        return fn

    # ---- widget (shadow DOM) helpers ----
    def open_panel(self):
        self.ev("""(()=>{const h=document.getElementById('copilot-host-root');if(!h)return;
          const b=[...h.shadowRoot.querySelectorAll('button')].find(x=>/Ask co-pilot/.test(x.textContent));b&&b.click();})()""")

    def send_message(self, text):
        self.ev(f"""(()=>{{const sr=document.getElementById('copilot-host-root').shadowRoot;const ta=sr.querySelector('textarea');
          const s=Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype,'value').set;
          s.call(ta,{json.dumps(text)});ta.dispatchEvent(new Event('input',{{bubbles:true}}));}})()""")
        time.sleep(0.6)
        self.ev("""(()=>{const sr=document.getElementById('copilot-host-root').shadowRoot;
          const b=[...sr.querySelectorAll('button')].find(x=>x.textContent.trim()==='Send');b&&b.click();})()""")

    def widget_text(self):
        return self.ev("""(()=>{const h=document.getElementById('copilot-host-root');return h&&h.shadowRoot?h.shadowRoot.textContent:''})()""")

    # ---- page input helpers (React-controlled) ----
    def set_input(self, selector, value):
        self.ev(f"""(()=>{{const el=document.querySelector({json.dumps(selector)});if(!el)return false;
          const s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
          s.call(el,{json.dumps(value)});el.dispatchEvent(new Event('input',{{bubbles:true}}));return true;}})()""")

    def click_text(self, pattern):
        return self.ev(f"""(()=>{{const b=[...document.querySelectorAll('button,a')].find(x=>new RegExp({json.dumps(pattern)},'i').test(x.textContent||''));
          if(b){{b.click();return b.textContent.trim()}}return null;}})()""")

    def close(self):
        try:
            self.ws.close()
        finally:
            self.proc.kill()


def flow():
    """EXAMPLE: log in (token inject), chat 'hello', reload, confirm persistence. Adapt freely."""
    c = Chrome()
    try:
        # login via minted token (swap for a real form login to exercise restore())
        token = mint_token("30227b9a-645f-4a9e-ae06-c8c9af53ce08", "dev", "bob_dev")
        c.navigate(ORIGIN)
        c.ev(f"localStorage.setItem('access_token',{json.dumps(token)})")
        c.navigate(ORIGIN)
        c.wait("!!(window.Copilot&&document.getElementById('copilot-host-root'))")
        c.shot("logged_in")
        c.open_panel(); time.sleep(0.5)
        c.send_message("hello")
        c.wait("document.getElementById('copilot-host-root').shadowRoot.textContent.includes('Hi! I can answer')", 40)
        c.shot("after_chat")
        c.navigate(ORIGIN); c.wait("!!document.getElementById('copilot-host-root')"); c.open_panel(); time.sleep(1)
        c.shot("after_reload")
        print("history survived reload:", "hello" in c.widget_text())
        if HEADED:
            print("leaving window open 10s…"); time.sleep(10)
    finally:
        c.close()


if __name__ == "__main__":
    flow()

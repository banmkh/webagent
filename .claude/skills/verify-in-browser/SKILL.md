---
name: verify-in-browser
description: >-
  Drives a real Chrome over the DevTools Protocol to visually verify the embedded co-pilot
  widget end-to-end in the steam-clone host, screenshotting each step and opening the shots in
  VS Code. Use when the user wants to SEE a browser flow actually work — "show me in Chrome",
  "open the page and try it", "let me watch it", "verify it in the browser", "screenshot that
  state" — or to reproduce/verify co-pilot behaviors against the LIVE stack rather than only
  unit tests: login / logout / re-login, chat persistence, actions, RBAC, widget rendering.
  Covers logging in without a password (mint a steam-clone session token or reset a demo user),
  driving the widget's shadow DOM, and headed (visible) vs headless (screenshots-only) capture.
---

# verify-in-browser

Visually drive and verify the co-pilot widget in a real browser. Two modes:
**headed** (a window opens on the user's screen — they watch live) and **headless**
(no window; screenshots are the only output). Both always save a PNG per step.

## 0. Preconditions (the live stack must be up)

| Service | Where | Must be |
|---|---|---|
| claude-shim (LLM) | `:8096` | running (`scripts/claude_llm_shim.py`) |
| steam-clone backend | `:8000` | bound `0.0.0.0` (NOT `127.0.0.1` — the copilot container can't reach loopback) |
| copilot | `:8095` | healthy container |
| steam-clone frontend | Vite `:5173` | serving `public/copilot-embed.iife.js` |

After re-vendoring the widget bundle, the browser must **hard-reload** to drop the cached script.
See [[helpdesk-claude-shim]] for shim/backend restart steps.

## 1. Use the driver

`scripts/cdp_driver.py` is a dependency-light CDP harness (`websocket-client`, already installed).
Copy it to the scratchpad, adapt the flow at the bottom, run it. Key helpers:
`launch(headed=…)`, `navigate`, `ev(js, await_promise=…)`, `shot(label)`, `open_panel()`,
`send_message(text)`, `mint_token(user_id, role, username)`, `set_input`, `click_text`.

Run headless (reliable, screenshots only):
`python3 cdp_driver.py`

Run **headed** (visible window — the user asked to watch): set `HEADED=1`. This opens Chrome on
`DISPLAY=:0`; the user must **accept** the Claude Code permission prompt for it to appear.

## 2. Logging in (no password needed)

The widget is mounted globally (present on every route, including `/login`).

- **Fast path — mint a token:** `mint_token()` signs an HS256 `{sub,role,username,exp}` with the
  steam-clone `SECRET_KEY` (in `backend/.env`), inject via `localStorage.setItem('access_token', …)`
  then reload → the app is logged in. Get a user id from the DB:
  `docker exec steamclone-pg psql -U user -d steamdb -tAc "SELECT id,username,role FROM users WHERE role='dev' LIMIT 3;"`
- **Faithful path — real form login** (exercises `AuthContext.login → window.Copilot.restore`):
  set a known password once (`UPDATE users SET hashed_password='<bcrypt>' …`), then `set_input`
  the username/password fields (placeholders `your_username` / `••••••••`) and `click_text('Sign In')`.

## 3. Driving the widget (shadow DOM)

The widget lives in a closed-looking shadow root: `document.getElementById('copilot-host-root').shadowRoot`.
- Open: click the button whose text matches `/Ask co-pilot/`.
- Type: use the **native value setter + `input` event** (React-controlled), then click `Send`.
- **Send `"hello"`** for deterministic, LLM-free assertions — it hits the greeting short-circuit
  and returns an instant assistant turn through the real `receive → persist` path.
- Read state: `sessionStorage['copilot_chat:<userRef>']`, or `shadowRoot.textContent`.

## 4. Show the user

`shot('label')` writes `shots/NN_label.png`. Open them in VS Code:
`DISPLAY=:0 code shots/04_step.png shots/` — then tell the user to check their VS Code tabs.
Also `Read` the key screenshot yourself to confirm the UI actually rendered before reporting.

## Pitfalls (learned the hard way)

- `docker exec` a heredoc needs **`-i`** (attach stdin) or the script runs on empty input.
- Headed Chrome needs `--remote-allow-origins=*` or the CDP WebSocket handshake 403s.
- Don't background Chrome with `&`/`nohup` inside a wrapped shell — it garbles exit codes; let the
  Python `subprocess.Popen` own it and `proc.kill()` at the end. Clean stray procs:
  `pkill -f remote-debugging-port=<port>`.
- If the debug port won't bind, an existing Chrome may hold the profile — use a fresh
  `--user-data-dir` and a free port.

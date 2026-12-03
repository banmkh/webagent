"""The page served at /admin/users (admin_panel.py): one file, no external assets, no build step.

Everything from the server is written with textContent, never as HTML. The only state in the browser
is the HttpOnly session cookie. `__NONCE__` is replaced per response (Content-Security-Policy).
"""

ADMIN_HTML = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WebAgent · Quản lý người dùng</title>
<style nonce="__NONCE__">
:root { color-scheme: light dark;
  --bg:#f5f6f8; --card:#fff; --line:#dfe3e8; --txt:#1b2430; --dim:#5d6b7a; --accent:#1f5fbf; --on-accent:#fff;
  --ok:#1c7a43; --bad:#b3261e; --warn:#8a5a00; --warn-bg:#fff4dc; --field:#fff; }
@media (prefers-color-scheme: dark) { :root {
  --bg:#12161c; --card:#1a2029; --line:#2c3542; --txt:#e6ebf1; --dim:#98a6b5; --accent:#7db0ff; --on-accent:#0b1a30;
  --ok:#6fd096; --bad:#ff8f87; --warn:#f0c674; --warn-bg:#33290f; --field:#12161c; } }
* { box-sizing:border-box; }
[hidden] { display:none !important; }
body { margin:0; background:var(--bg); color:var(--txt); font:15px/1.5 system-ui,"Segoe UI",Roboto,sans-serif; }
h1 { font-size:18px; margin:0; } h2 { font-size:16px; margin:0; }
p { margin:0; } .dim { color:var(--dim); } .small { font-size:13px; }
header.top { display:flex; flex-wrap:wrap; align-items:center; gap:8px 12px; padding:12px 20px; background:var(--card); border-bottom:1px solid var(--line); }
.grow { flex:1; }
main { max-width:1200px; margin:0 auto; padding:20px 16px 48px; display:grid; gap:20px; }
main > * { min-width:0; }
button,input,select { font:inherit; color:inherit; }
button { border:1px solid var(--line); background:var(--card); border-radius:8px; padding:7px 13px; cursor:pointer; }
button:hover { border-color:var(--accent); }
button.main { background:var(--accent); border-color:var(--accent); color:var(--on-accent); font-weight:600; }
button.bad { color:var(--bad); }
button:disabled { opacity:.55; cursor:default; }
:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
input,select { background:var(--field); border:1px solid var(--line); border-radius:8px; padding:8px 11px; width:100%; }
label { display:grid; gap:4px; font-weight:600; font-size:14px; } label input { font-weight:400; }
form { display:grid; gap:14px; }
.gate { max-width:400px; margin:10vh auto 0; padding:0 16px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; }
.gate .card { padding:24px; display:grid; gap:16px; }
.kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; }
@media (max-width:560px) { .kpis { grid-template-columns:1fr 1fr; } }
.kpi { padding:14px 16px; } .kpi b { display:block; font-size:24px; font-variant-numeric:tabular-nums; }
.bar { display:flex; flex-wrap:wrap; gap:10px; align-items:center; padding:14px 16px; border-bottom:1px solid var(--line); }
.bar input { width:220px; } .bar select { width:auto; }
.scroll { overflow-x:auto; }
table { width:100%; border-collapse:collapse; }
th,td { text-align:left; padding:10px 16px; border-bottom:1px solid var(--line); vertical-align:middle; white-space:nowrap; }
th { font-size:13px; color:var(--dim); font-weight:600; }
tr:last-child td { border-bottom:0; }
td.num,th.num { text-align:right; font-variant-numeric:tabular-nums; }
td.wrap { white-space:normal; min-width:220px; overflow-wrap:anywhere; }
td.acts button { padding:4px 12px; font-size:14px; }
.menu { display:grid; gap:8px; } .menu button { text-align:left; padding:10px 14px; }
.state-ok { color:var(--ok); } .state-off { color:var(--bad); font-weight:600; } .over { color:var(--warn); font-weight:600; }
.empty { padding:24px 16px; color:var(--dim); }
.msg { border-radius:8px; padding:10px 14px; background:var(--warn-bg); color:var(--warn); }
.err { color:var(--bad); min-height:1.5em; }
dialog { border:1px solid var(--line); border-radius:12px; background:var(--card); color:var(--txt); padding:22px; width:min(440px,calc(100vw - 32px)); }
dialog::backdrop { background:rgba(0,0,0,.45); }
.row { display:flex; gap:10px; justify-content:flex-end; flex-wrap:wrap; }
code.secret { display:block; font:16px/1.4 ui-monospace,Menlo,Consolas,monospace; padding:12px; border:1px dashed var(--line); border-radius:8px; overflow-wrap:anywhere; user-select:all; }
</style>
</head>
<body>
<section id="login" class="gate" hidden>
  <div class="card">
    <h1>Quản lý người dùng WebAgent</h1>
    <form id="loginForm">
      <label>Tên đăng nhập <input name="username" autocomplete="username" autocapitalize="none" required></label>
      <label>Mật khẩu <input name="password" type="password" autocomplete="current-password" required></label>
      <p class="err small" role="alert"></p>
      <button class="main">Đăng nhập</button>
    </form>
  </div>
</section>

<section id="change" class="gate" hidden>
  <div class="card">
    <h1>Đổi mật khẩu</h1>
    <p class="dim small">Ít nhất 12 ký tự. Không được giống tên đăng nhập, tên sản phẩm, mật khẩu cũ hoặc mật khẩu phổ biến.</p>
    <form id="changeForm">
      <input name="username" autocomplete="username" hidden>
      <label>Mật khẩu hiện tại <input name="password" type="password" autocomplete="current-password" required></label>
      <label>Mật khẩu mới <input name="new_password" type="password" autocomplete="new-password" minlength="12" maxlength="128" required></label>
      <label>Nhập lại mật khẩu mới <input name="again" type="password" autocomplete="new-password" required></label>
      <p class="err small" role="alert"></p>
      <div class="row"><button type="button" id="changeBack">Quay lại</button><button class="main">Đổi mật khẩu</button></div>
    </form>
  </div>
</section>

<div id="app" hidden>
  <header class="top">
    <h1>Quản lý người dùng WebAgent</h1><span class="grow"></span>
    <span class="dim small" id="who"></span>
    <button id="refresh">Tải lại</button><button id="toChange">Đổi mật khẩu</button><button id="logout">Đăng xuất</button>
  </header>
  <main>
    <p id="notice" class="msg" role="status" hidden></p>
    <div class="kpis" id="kpis"></div>
    <section class="card">
      <div class="bar">
        <h2>Tài khoản</h2><span class="dim small" id="count"></span><span class="grow"></span>
        <input id="search" type="search" placeholder="Tìm tên" aria-label="Tìm tên tài khoản">
        <select id="filter" aria-label="Lọc theo trạng thái"><option value="">Tất cả</option><option value="on">Đang hoạt động</option><option value="off">Đã khoá</option></select>
        <button class="main" id="create">Tạo tài khoản</button>
      </div>
      <div class="scroll" id="accounts"></div>
    </section>
    <section class="card">
      <div class="bar">
        <h2>Phản hồi của người dùng</h2><span class="grow"></span>
        <select id="fbRating" aria-label="Loại phản hồi"><option value="down">Chưa tốt</option><option value="up">Tốt</option><option value="">Tất cả</option></select>
        <select id="fbDays" aria-label="Khoảng thời gian"><option value="7">7 ngày qua</option><option value="30">30 ngày qua</option><option value="90">90 ngày qua</option></select>
      </div>
      <div class="scroll" id="feedback"></div>
    </section>
  </main>
</div>

<dialog id="dlg"><form id="dlgForm" novalidate></form></dialog>

<script nonce="__NONCE__">
'use strict'
const $ = (id) => document.getElementById(id)
const API = '/v1/admin/panel'
let data = null, me = null

// Build elements; strings always become text nodes, so nothing from the server is read as HTML.
function el(tag, props, ...kids) {
  const e = document.createElement(tag)
  for (const [k, v] of Object.entries(props || {})) {
    if (k === 'class') e.className = v
    else if (k === 'on') e.addEventListener('click', v)
    else if (k in e) e[k] = v
    else e.setAttribute(k, v)
  }
  e.append(...kids.filter((x) => x !== null && x !== undefined).map((x) => (x instanceof Node ? x : String(x))))
  return e
}

const ERRORS = {
  invalid_credentials: 'Sai tên đăng nhập hoặc mật khẩu.',
  rate_limited: 'Sai quá nhiều lần. Hãy đợi 15 phút rồi thử lại.',
  username_taken: 'Tên này đã có người dùng.',
  invalid_username: 'Tên cần 3–64 ký tự: chữ thường không dấu, số và . _ @ + -, bắt đầu bằng chữ hoặc số.',
  not_found: 'Không tìm thấy tài khoản này. Hãy tải lại trang.',
}
const PASSWORD_ERRORS = [
  ['username or the product', 'Mật khẩu quá giống tên đăng nhập hoặc tên sản phẩm.'], ['old one', 'Mật khẩu quá giống mật khẩu cũ.'],
  ['too common', 'Mật khẩu quá phổ biến, dễ đoán.'], ['too few', 'Mật khẩu lặp lại quá ít ký tự.'],
  ['whitespace', 'Mật khẩu không được bắt đầu hoặc kết thúc bằng dấu cách.'], ['characters', 'Mật khẩu cần từ 12 đến 128 ký tự.'],
]

async function api(path, method = 'GET', body) {
  let r
  try {
    r = await fetch(API + path, {
      method, credentials: 'same-origin',
      headers: method === 'GET' ? {} : { 'Content-Type': 'application/json', 'X-WebAgent-Admin': '1' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch { throw new Error('Không kết nối được tới máy chủ.') }
  if (r.status === 204) return null
  const d = await r.json().catch(() => ({}))
  if (r.ok) return d
  const code = d.error?.code ?? '', text = d.error?.message ?? ''
  if (code === 'admin_sign_in_required') { show('login'); throw new Error('Phiên đăng nhập đã hết hạn.') }
  if (code === 'password_change_required') { show('change'); throw new Error('Hãy đổi mật khẩu trước.') }
  if (code === 'invalid_password') throw new Error(PASSWORD_ERRORS.find(([k]) => text.includes(k))?.[1] ?? text)
  if (code === 'invalid_credentials' && path === '/password') throw new Error('Mật khẩu hiện tại không đúng.')
  throw new Error(ERRORS[code] ?? `Lỗi ${r.status}: ${text || 'không rõ nguyên nhân'}`)
}

function show(view) {
  for (const v of ['login', 'change', 'app']) $(v).hidden = v !== view
  if (view !== 'app' && $('dlg').open) $('dlg').close()
  if (view === 'login') { data = null; $('loginForm').username.focus() }
  if (view === 'change') {
    $('changeForm').username.value = me?.username ?? ''
    $('changeBack').hidden = !me || me.must_change
    $('changeForm').password.focus()
  }
}

function submit(form, run) {
  form.addEventListener('submit', async (e) => {
    e.preventDefault()
    const err = form.querySelector('.err'), btn = form.querySelector('button.main')
    err.textContent = ''
    btn.disabled = true
    try { await run(Object.fromEntries(new FormData(form))); form.reset() }
    catch (x) { err.textContent = x.message }
    finally { btn.disabled = false }
  })
}
submit($('loginForm'), async (f) => { me = await api('/login', 'POST', { username: f.username, password: f.password }); await enter() })
submit($('changeForm'), async (f) => {
  if (f.new_password !== f.again) throw new Error('Hai lần nhập mật khẩu mới không giống nhau.')
  me = await api('/password', 'POST', { password: f.password, new_password: f.new_password })
  await enter()
  notice('Đã đổi mật khẩu. Các phiên đăng nhập khác của bạn đã bị đăng xuất.')
})
$('changeBack').addEventListener('click', () => show('app'))
$('toChange').addEventListener('click', () => show('change'))
$('logout').addEventListener('click', async () => { await api('/logout', 'POST').catch(() => {}); me = null; show('login') })
$('refresh').addEventListener('click', () => { notice(''); load() })

async function enter() {
  if (me.must_change) return show('change')
  $('who').textContent = me.username
  show('app')
  await load()
}
function notice(text) { $('notice').textContent = text; $('notice').hidden = !text }

const num = (n) => n.toLocaleString('vi-VN')
const usd = (n) => '$' + n.toLocaleString('vi-VN', { minimumFractionDigits: n && n < 1 ? 3 : 2, maximumFractionDigits: n && n < 1 ? 3 : 2 })
const day = (s) => (s ? new Date(s.length === 10 ? s + 'T00:00:00' : s).toLocaleDateString('vi-VN') : 'Chưa dùng')

async function load() {
  try { data = await api('/summary'); drawKpis(); drawAccounts(); await loadFeedback() }
  catch (x) { if (!$('app').hidden) notice(x.message) }
}

function drawKpis() {
  const t = data.total, g = data.guests
  const kpi = (value, label, sub) => el('div', { class: 'card kpi' }, el('b', {}, value), el('span', {}, label), el('div', { class: 'dim small' }, sub))
  $('kpis').replaceChildren(
    kpi(num(data.accounts.length), 'Tài khoản', `${num(data.accounts.filter((a) => a.today).length)} người dùng hôm nay`),
    kpi(num(t.today), 'Tin nhắn hôm nay', `${num(t.week)} trong 7 ngày qua`),
    kpi(usd(t.cost_today), 'Chi phí hôm nay', `${usd(t.cost_week)} trong 7 ngày qua`),
    kpi(num(g.today), 'Tin nhắn của khách hôm nay', g.enabled
      ? `${num(g.people_today)} khách, ${usd(g.cost_today)} trong trần ${usd(g.daily_cost_cap)} mỗi ngày` : 'Đang tắt dùng thử không cần tài khoản'))
}

const table = (heads, rows) => el('table', {}, el('thead', {}, el('tr', {}, ...heads.map(([t, c]) => el('th', { class: c || '', scope: 'col' }, t)))), el('tbody', {}, ...rows))

function drawAccounts() {
  const q = $('search').value.trim().toLowerCase(), f = $('filter').value
  const rows = data.accounts.filter((a) => a.username.includes(q) && (!f || (f === 'off') === a.disabled))
  $('count').textContent = rows.length === data.accounts.length ? '' : `${rows.length} trên ${data.accounts.length}`
  const others = q || f ? [] : data.others
  if (!rows.length && !others.length) {
    return $('accounts').replaceChildren(el('p', { class: 'empty' }, data.accounts.length ? 'Không có tài khoản nào khớp.' : 'Chưa có tài khoản nào. Bấm "Tạo tài khoản" để thêm người đầu tiên.'))
  }
  $('accounts').replaceChildren(table(
    [['Tên'], ['Trạng thái'], ['Hôm nay / hạn mức', 'num'], ['7 ngày qua', 'num'], ['Chi phí 7 ngày', 'num'], ['Thiết bị', 'num'], ['Dùng gần nhất'], ['Ngày tạo'], ['']],
    [...rows.map((a) => el('tr', {},
      el('td', {}, el('strong', {}, a.username)),
      el('td', { class: a.disabled ? 'state-off' : 'state-ok' }, a.disabled ? 'Đã khoá' : 'Hoạt động'),
      el('td', { class: 'num' + (a.today >= a.quota ? ' over' : '') }, `${num(a.today)} / ${num(a.quota)}`),
      el('td', { class: 'num' }, num(a.week)), el('td', { class: 'num' }, usd(a.cost_week)), el('td', { class: 'num' }, num(a.devices)),
      el('td', {}, a.last_day ? day(a.last_day) : 'Không trong 7 ngày'), el('td', {}, day(a.created_at)),
      el('td', { class: 'acts' }, el('button', { on: () => manage(a), 'aria-label': `Quản lý ${a.username}` }, 'Quản lý')))),
    ...others.map((o) => el('tr', {},
      el('td', {}, o.user_ref.replace('ext-user:', '')), el('td', { class: 'dim' }, 'Token cấp tay'), el('td', { class: 'num' }, num(o.today)),
      el('td', { class: 'num' }, num(o.week)), el('td', { class: 'num' }, usd(o.cost_week)), el('td'), el('td', {}, day(o.last_day)), el('td'), el('td')))]))
}
$('search').addEventListener('input', () => data && drawAccounts())
$('filter').addEventListener('change', () => data && drawAccounts())

const REASONS = { wrong_action: 'thao tác sai', stopped_early: 'dừng sớm', wrong_answer: 'trả lời sai', language: 'sai ngôn ngữ', slow: 'chậm', other: 'khác' }
async function loadFeedback() {
  const d = await api(`/feedback?rating=${$('fbRating').value}&days=${$('fbDays').value}&limit=200`)
  if (!d.feedback.length) return $('feedback').replaceChildren(el('p', { class: 'empty' }, 'Không có phản hồi nào trong khoảng này.'))
  $('feedback').replaceChildren(table([['Lúc'], ['Người dùng'], ['Đánh giá'], ['Website'], ['Lý do và ghi chú']], d.feedback.map((f) => el('tr', {},
    el('td', {}, new Date(f.ts).toLocaleString('vi-VN', { dateStyle: 'short', timeStyle: 'short' })),
    el('td', {}, f.user_ref.startsWith('ext-guest:') ? 'Khách' : f.user_ref.replace('ext-user:', '')),
    el('td', { class: f.rating === 'up' ? 'state-ok' : 'state-off' }, f.rating === 'up' ? 'Tốt' : 'Chưa tốt'),
    el('td', {}, f.origin.replace(/^https?:\/\//, '')),
    el('td', { class: 'wrap' }, [f.reasons.map((r) => REASONS[r] ?? r).join(', '), f.note].filter(Boolean).join(': '))))))
}
for (const id of ['fbRating', 'fbDays']) $(id).addEventListener('change', () => loadFeedback().catch((x) => notice(x.message)))

// ── dialogs ──────────────────────────────────────────────────────────────────
function ask({ title, text, fields = [], action, bad, run }) {
  const form = $('dlgForm')
  const err = el('p', { class: 'err small', role: 'alert' })
  const go = el('button', { class: bad ? 'bad' : 'main' }, action)
  form.replaceChildren(el('h2', {}, title), text ? el('p', { class: 'dim' }, text) : '', ...fields, err,
    el('div', { class: 'row' }, el('button', { type: 'button', on: () => $('dlg').close() }, 'Huỷ'), go))
  form.onsubmit = async (e) => {
    e.preventDefault()
    go.disabled = true
    err.textContent = ''
    try {
      const done = await run(Object.fromEntries(new FormData(form)))
      await load()
      if (done?.password) return showPassword(done)
      $('dlg').close()
      notice(done?.notice ?? '')
    } catch (x) { err.textContent = x.message } finally { go.disabled = false }
  }
  if (!$('dlg').open) $('dlg').showModal()
}
function manage(a) {
  const item = (text, next, props) => el('button', { type: 'button', on: () => next(a), ...props }, text)
  $('dlgForm').onsubmit = (e) => e.preventDefault()
  $('dlgForm').replaceChildren(el('h2', {}, a.username),
    el('div', { class: 'menu' }, item('Đổi hạn mức', askQuota), item('Đặt lại mật khẩu', askReset),
      item(a.devices ? `Đăng xuất ${num(a.devices)} thiết bị` : 'Không có thiết bị nào đang đăng nhập', askSignOut, { disabled: !a.devices }),
      item(a.disabled ? 'Mở khoá tài khoản' : 'Khoá tài khoản', askLock, { class: a.disabled ? '' : 'bad' })),
    el('div', { class: 'row' }, el('button', { type: 'button', on: () => $('dlg').close() }, 'Đóng')))
  $('dlg').showModal()
}
function showPassword({ username, password }) {
  const copy = el('button', { type: 'button', on: async () => {
    try { await navigator.clipboard.writeText(password); copy.textContent = 'Đã sao chép' } catch { copy.textContent = 'Hãy chọn và sao chép tay' }
  } }, 'Sao chép')
  $('dlgForm').onsubmit = (e) => { e.preventDefault(); $('dlg').close() }
  $('dlgForm').replaceChildren(el('h2', {}, `Mật khẩu của ${username}`),
    el('p', { class: 'dim' }, 'Mật khẩu này chỉ hiện một lần. Hãy sao chép và gửi cho người dùng trước khi đóng.'),
    el('code', { class: 'secret' }, password), el('div', { class: 'row' }, copy, el('button', { class: 'main' }, 'Xong')))
}
$('dlg').addEventListener('close', () => $('dlgForm').replaceChildren())

function quotaField(value) {
  return el('label', {}, 'Tin nhắn mỗi ngày', el('input', { name: 'quota', type: 'number', min: 0, max: 100000, step: 1, value: value ?? '', placeholder: `Để trống: mặc định ${data.default_quota}` }))
}
function readQuota(raw) {
  if (raw.trim() === '') return null
  const n = Number(raw)
  if (!Number.isInteger(n) || n < 0 || n > 100000) throw new Error('Hạn mức phải là số nguyên từ 0 đến 100.000.')
  return n
}
const patch = (a, body) => api('/accounts/' + encodeURIComponent(a.username), 'PATCH', body)

$('create').addEventListener('click', () => data && ask({
  title: 'Tạo tài khoản', text: 'Mật khẩu được tạo ngẫu nhiên và chỉ hiện một lần.', action: 'Tạo tài khoản',
  fields: [el('label', {}, 'Tên đăng nhập', el('input', { name: 'username', autocapitalize: 'none', autocomplete: 'off' })), quotaField(null)],
  run: (f) => api('/accounts', 'POST', { username: f.username, daily_quota: readQuota(f.quota) }),
}))
const askQuota = (a) => ask({
  title: `Hạn mức của ${a.username}`, text: `Hôm nay đã dùng ${num(a.today)} tin nhắn.`, fields: [quotaField(a.daily_quota)], action: 'Lưu hạn mức',
  run: async (f) => { await patch(a, { daily_quota: readQuota(f.quota) }); return { notice: `Đã lưu hạn mức của ${a.username}.` } },
})
const askReset = (a) => ask({
  title: `Đặt lại mật khẩu của ${a.username}?`, text: 'Mật khẩu cũ hết hiệu lực và mọi thiết bị của người này bị đăng xuất. Mật khẩu mới được tạo ngẫu nhiên.',
  action: 'Đặt lại mật khẩu', run: () => patch(a, { reset_password: true }),
})
const askSignOut = (a) => ask({
  title: `Đăng xuất mọi thiết bị của ${a.username}?`, text: 'Người này phải đăng nhập lại. Mật khẩu giữ nguyên.', action: 'Đăng xuất thiết bị',
  run: async () => { const r = await patch(a, { sign_out: true }); return { notice: `Đã đăng xuất ${r.revoked_tokens} thiết bị của ${a.username}.` } },
})
const askLock = (a) => ask(a.disabled ? {
  title: `Mở khoá ${a.username}?`, text: 'Người này đăng nhập lại được bằng mật khẩu hiện có.', action: 'Mở khoá',
  run: async () => { await patch(a, { disabled: false }); return { notice: `Đã mở khoá ${a.username}.` } },
} : {
  title: `Khoá ${a.username}?`, text: 'Mọi thiết bị bị đăng xuất ngay và không đăng nhập lại được cho tới khi bạn mở khoá. Dữ liệu được giữ nguyên.', action: 'Khoá tài khoản', bad: true,
  run: async () => { await patch(a, { disabled: true }); return { notice: `Đã khoá ${a.username}.` } },
})

;(async () => {
  try { me = await api('/me'); await enter() }
  catch (x) { if ($('login').hidden && $('change').hidden) { show('login'); $('loginForm').querySelector('.err').textContent = x.message } }
})()
</script>
</body>
</html>
"""

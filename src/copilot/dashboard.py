"""The monitoring dashboard: a single self-contained HTML page served at /dashboard.

Vanilla JS, no build step, no external assets (CSP-friendly). It is served
same-origin from the API, so its fetch() calls to /v1/admin/* need no CORS; it
holds the admin Bearer token in localStorage (dev convenience) and sends it on
every request. All data endpoints are admin-token protected server-side.
"""

DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Copilot Monitor</title>
<style>
  :root {
    --bg:#0f141b; --panel:#161d27; --panel2:#1c2531; --line:#26313f;
    --txt:#e5edf5; --dim:#8ba0b5; --accent:#3ea6ff;
    --ok:#3fb950; --warn:#d29922; --bad:#f85149; --run:#58a6ff;
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--txt);
    font-family:-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; font-size:14px; }
  code,.mono { font-family:"SFMono-Regular",Menlo,Consolas,monospace; }
  header { display:flex; align-items:center; gap:12px; padding:12px 20px;
    background:var(--panel); border-bottom:1px solid var(--line); position:sticky; top:0; z-index:10; }
  header h1 { font-size:16px; margin:0; letter-spacing:.3px; }
  header .logo { width:26px;height:26px;border-radius:6px;background:linear-gradient(135deg,#3ea6ff,#8957e5);
    display:flex;align-items:center;justify-content:center;font-weight:700; }
  header .spacer { flex:1; }
  .pill { font-size:11px; padding:2px 8px; border-radius:10px; font-weight:600; text-transform:uppercase; letter-spacing:.4px; }
  .pill.ok{background:rgba(63,185,80,.15);color:var(--ok);}
  .pill.run{background:rgba(88,166,255,.15);color:var(--run);animation:pulse 1.2s infinite;}
  .pill.failed,.pill.bad{background:rgba(248,81,73,.15);color:var(--bad);}
  .pill.done{background:rgba(63,185,80,.15);color:var(--ok);}
  @keyframes pulse{0%,100%{opacity:1}50%{opacity:.45}}
  input,button{font:inherit;}
  input{background:var(--bg);border:1px solid var(--line);color:var(--txt);padding:7px 10px;border-radius:6px;}
  button{background:var(--accent);border:none;color:#04101f;padding:7px 14px;border-radius:6px;font-weight:600;cursor:pointer;}
  button.ghost{background:transparent;border:1px solid var(--line);color:var(--txt);font-weight:500;}
  button:disabled{opacity:.5;cursor:not-allowed;}
  main{padding:20px;max-width:1280px;margin:0 auto;}
  .kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:20px;}
  .kpi{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;}
  .kpi .n{font-size:26px;font-weight:700;}
  .kpi .l{font-size:11px;color:var(--dim);text-transform:uppercase;letter-spacing:.5px;margin-top:2px;}
  .panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;margin-bottom:20px;overflow:hidden;}
  .panel > h2{font-size:13px;margin:0;padding:12px 16px;border-bottom:1px solid var(--line);
    text-transform:uppercase;letter-spacing:.6px;color:var(--dim);display:flex;align-items:center;gap:8px;}
  .panel .body{padding:6px 0;}
  table{width:100%;border-collapse:collapse;font-size:13px;}
  th,td{text-align:left;padding:9px 16px;border-bottom:1px solid var(--line);vertical-align:middle;}
  th{color:var(--dim);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.4px;}
  tr:last-child td{border-bottom:none;}
  tr.clickable{cursor:pointer;}
  tr.clickable:hover{background:var(--panel2);}
  .bar{height:6px;background:var(--bg);border-radius:4px;overflow:hidden;min-width:90px;}
  .bar > i{display:block;height:100%;background:var(--run);transition:width .4s;}
  .crawlform{display:flex;gap:8px;padding:12px 16px;border-bottom:1px solid var(--line);}
  .crawlform input{flex:1;}
  .muted{color:var(--dim);}
  .cols{display:grid;grid-template-columns:280px 1fr;gap:20px;}
  .sitelist .row{padding:10px 16px;border-bottom:1px solid var(--line);cursor:pointer;}
  .sitelist .row:hover,.sitelist .row.active{background:var(--panel2);}
  .sitelist .row .d{font-weight:600;}
  .sitelist .row .m{font-size:11px;color:var(--dim);}
  .empty{padding:24px 16px;color:var(--dim);text-align:center;}
  .banner{background:rgba(210,153,34,.12);border:1px solid var(--warn);color:#f0c674;
    padding:10px 16px;border-radius:8px;margin-bottom:16px;display:flex;gap:10px;align-items:center;}
  .banner input{flex:1;}
  .modal{position:fixed;inset:0;background:rgba(0,0,0,.6);display:none;align-items:center;justify-content:center;z-index:50;padding:24px;}
  .modal.show{display:flex;}
  .modal .card{background:var(--panel);border:1px solid var(--line);border-radius:12px;max-width:900px;width:100%;
    max-height:86vh;display:flex;flex-direction:column;overflow:hidden;}
  .modal .card > header{background:var(--panel2);}
  .modal .card .content{overflow:auto;padding:16px 20px;}
  .chunk{border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin-bottom:10px;background:var(--bg);}
  .chunk .h{font-size:11px;color:var(--dim);margin-bottom:6px;text-transform:uppercase;letter-spacing:.4px;}
  .chunk pre{margin:0;white-space:pre-wrap;word-break:break-word;font-size:12.5px;line-height:1.5;}
  a.link{color:var(--accent);text-decoration:none;}
  a.link:hover{text-decoration:underline;}
  @media(max-width:900px){.kpis{grid-template-columns:repeat(2,1fr);}.cols{grid-template-columns:1fr;}}
</style>
</head>
<body>
<header>
  <div class="logo">◆</div>
  <h1>Copilot&nbsp;Monitor</h1>
  <span id="conn" class="pill run">connecting</span>
  <div class="spacer"></div>
  <span class="muted mono" id="clock"></span>
  <button class="ghost" onclick="toggleToken()">⚙ Token</button>
</header>
<main>
  <div id="tokenBanner" class="banner" style="display:none">
    <span>Admin token required —</span>
    <input id="tokenInput" type="password" placeholder="COPILOT_SERVICE_TOKEN">
    <button onclick="saveToken()">Save</button>
  </div>

  <div class="kpis" id="kpis"></div>

  <div class="panel">
    <h2>Pipeline runs <span id="runcount" class="muted"></span></h2>
    <div class="crawlform">
      <input id="crawlUrl" placeholder="https://example.com  — start a crawl and watch it run">
      <button id="crawlBtn" onclick="startCrawl()">▶ Start crawl</button>
    </div>
    <div class="body"><div id="runs"></div></div>
  </div>

  <div class="cols">
    <div class="panel">
      <h2>Crawled sites</h2>
      <div class="body"><div id="sites" class="sitelist"></div></div>
    </div>
    <div class="panel">
      <h2>Documents <span id="docsFor" class="muted"></span></h2>
      <div class="body"><div id="docs"></div></div>
    </div>
  </div>

  <div class="panel">
    <h2>Recent actions <span class="muted">(plan / confirm audit)</span></h2>
    <div class="body"><div id="plans"></div></div>
  </div>
</main>

<div class="modal" id="modal" onclick="if(event.target===this)closeModal()">
  <div class="card">
    <header><h1 id="docTitle" style="font-size:14px">Document</h1><div class="spacer"></div>
      <button class="ghost" onclick="closeModal()">✕ Close</button></header>
    <div class="content" id="docContent"></div>
  </div>
</div>

<script>
const $ = s => document.querySelector(s);
let TOKEN = localStorage.getItem('copilot_admin_token') || '';
let activeSite = null;

function toggleToken(){ const b=$('#tokenBanner'); b.style.display = b.style.display==='none'?'flex':'none'; $('#tokenInput').value=TOKEN; }
function saveToken(){ TOKEN=$('#tokenInput').value.trim(); localStorage.setItem('copilot_admin_token',TOKEN); $('#tokenBanner').style.display='none'; tick(); }
function esc(s){ return (s==null?'':String(s)).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }

async function api(path, opts={}){
  const r = await fetch(path, {...opts, headers:{...(opts.headers||{}), 'Authorization':'Bearer '+TOKEN}});
  if(r.status===401){ setConn('unauthorized','failed'); $('#tokenBanner').style.display='flex'; throw new Error('401'); }
  if(!r.ok) throw new Error('HTTP '+r.status);
  return r.json();
}
function setConn(txt, cls){ const e=$('#conn'); e.textContent=txt; e.className='pill '+cls; }

function fmtTime(s){ if(!s) return '—'; const d=new Date(s); return d.toLocaleTimeString(); }
function dur(a,b){ if(!a) return '—'; const end=b?new Date(b):new Date(); const ms=end-new Date(a);
  if(ms<0) return '—'; const s=Math.round(ms/1000); return s<60? s+'s' : Math.floor(s/60)+'m '+(s%60)+'s'; }

function renderKpis(t){
  const items=[['sites','Sites'],['documents','Documents'],['chunks','Chunks / vectors'],['runs','Crawl runs'],['plans','Actions']];
  $('#kpis').innerHTML = items.map(([k,l])=>`<div class="kpi"><div class="n">${t[k]??0}</div><div class="l">${l}</div></div>`).join('');
}

function renderRuns(runs){
  $('#runcount').textContent = runs.length ? `(${runs.length})` : '';
  if(!runs.length){ $('#runs').innerHTML='<div class="empty">No crawl runs yet. Start one above.</div>'; return; }
  const rows = runs.map(r=>{
    const disc=r.urls_discovered||0, done=(r.pages_fetched||0)+(r.pages_skipped||0);
    const pct = disc? Math.min(100,Math.round(done/disc*100)) : (r.status==='done'?100:0);
    return `<tr>
      <td><span class="pill ${r.status}">${r.status}</span></td>
      <td class="mono">${esc(r.domain||r.base_url)}${r.kind==='ingest'?' <span class="pill" style="background:rgba(137,87,229,.18);color:#b083f0;font-size:9px">ingest</span>':''}</td>
      <td><div class="bar"><i style="width:${pct}%"></i></div><span class="muted" style="font-size:11px">${done}/${disc||'?'} pages</span></td>
      <td>${r.pages_fetched||0} fetched · ${r.pages_skipped||0} skipped${r.urls_filtered?` · <span class="muted">${r.urls_filtered} filtered</span>`:''}</td>
      <td>${r.chunks_indexed||0} chunks</td>
      <td class="muted mono">${fmtTime(r.started_at)} · ${dur(r.started_at,r.finished_at)}</td>
    </tr>${r.error?`<tr><td></td><td colspan="5" class="muted" style="font-size:11px">⚠ ${esc(r.error)}</td></tr>`:''}`;
  }).join('');
  $('#runs').innerHTML = `<table><thead><tr><th>Status</th><th>Target</th><th>Progress</th><th>Pages</th><th>Indexed</th><th>Started · Duration</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function renderSites(sites){
  if(!sites.length){ $('#sites').innerHTML='<div class="empty">No sites crawled.</div>'; return; }
  $('#sites').innerHTML = sites.map(s=>`<div class="row ${activeSite===s.id?'active':''}" onclick="selectSite('${s.id}','${esc(s.domain)}')">
    <div class="d mono">${esc(s.domain)}</div>
    <div class="m">${s.documents} docs · ${s.chunks} chunks · last ${fmtTime(s.last_fetched)}</div></div>`).join('');
  if(!activeSite && sites.length){ const f=sites.find(s=>s.documents>0)||sites[0]; selectSite(f.id, f.domain); }
}

async function selectSite(id, domain){
  activeSite=id; $('#docsFor').textContent='· '+domain;
  document.querySelectorAll('.sitelist .row').forEach(r=>r.classList.remove('active'));
  try{
    const docs = await api(`/v1/admin/sites/${id}/documents`);
    if(!docs.length){ $('#docs').innerHTML='<div class="empty">No documents.</div>'; return; }
    $('#docs').innerHTML = `<table><thead><tr><th>URL</th><th>Title</th><th>Chunks</th><th>Fetched</th></tr></thead><tbody>${
      docs.map(d=>`<tr class="clickable" onclick="openDoc('${d.id}')">
        <td class="mono">${esc(d.url)}</td><td>${esc(d.title||'—')}</td>
        <td>${d.chunks}</td><td class="muted mono">${fmtTime(d.fetched_at)}</td></tr>`).join('')}</tbody></table>`;
  }catch(e){ $('#docs').innerHTML='<div class="empty">'+esc(e.message)+'</div>'; }
  renderSitesActive();
}
function renderSitesActive(){ document.querySelectorAll('.sitelist .row').forEach(r=>{
  if(r.getAttribute('onclick').includes("'"+activeSite+"'")) r.classList.add('active'); }); }

async function openDoc(id){
  const m=$('#modal'); m.classList.add('show'); $('#docContent').innerHTML='<div class="empty">Loading…</div>';
  try{
    const d = await api(`/v1/admin/documents/${id}`);
    const doc=d.document||{};
    $('#docTitle').textContent = doc.title || doc.url || 'Document';
    const head = `<p class="muted mono">${esc(doc.domain||'')} · <a class="link" href="${esc(doc.url)}" target="_blank" rel="noopener">${esc(doc.url)}</a> · fetched ${fmtTime(doc.fetched_at)} · ${(d.chunks||[]).length} chunks</p>`;
    const chunks = (d.chunks||[]).map(c=>`<div class="chunk"><div class="h">chunk #${c.ord}${c.title?' · '+esc(c.title):''}</div><pre>${esc(c.text)}</pre></div>`).join('') || '<div class="empty">No chunks (document had no extractable content).</div>';
    $('#docContent').innerHTML = head + chunks;
  }catch(e){ $('#docContent').innerHTML='<div class="empty">'+esc(e.message)+'</div>'; }
}
function closeModal(){ $('#modal').classList.remove('show'); }

function renderPlans(plans){
  if(!plans.length){ $('#plans').innerHTML='<div class="empty">No actions yet.</div>'; return; }
  const lvl={1:'L1',2:'L2',3:'L3'};
  $('#plans').innerHTML = `<table><thead><tr><th>Action</th><th>Level</th><th>Args</th><th>Claimed</th><th>Session</th><th>Created</th></tr></thead><tbody>${
    plans.map(p=>`<tr><td class="mono">${esc(p.action_name)}</td>
      <td><span class="pill ${p.sensitivity>=3?'bad':p.sensitivity>=2?'run':'ok'}">${lvl[p.sensitivity]||p.sensitivity}</span></td>
      <td class="mono muted" style="font-size:12px">${esc(JSON.stringify(p.action_args))}</td>
      <td>${p.claimed?'✓ used':'pending'}</td>
      <td class="mono muted">${esc(p.session_ref||'—')}</td>
      <td class="muted mono">${fmtTime(p.created_at)}</td></tr>`).join('')}</tbody></table>`;
}

let crawling=false;
async function startCrawl(){
  const url=$('#crawlUrl').value.trim(); if(!url) return;
  if(crawling) return; crawling=true; $('#crawlBtn').disabled=true; $('#crawlBtn').textContent='● Crawling…';
  try{
    await api('/v1/admin/crawl',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({base_url:url})});
  }catch(e){ if(e.message!=='401') alert('Crawl error: '+e.message); }
  finally{ crawling=false; $('#crawlBtn').disabled=false; $('#crawlBtn').textContent='▶ Start crawl'; activeSite=null; tick(); }
}

async function tick(){
  if(!TOKEN){ setConn('no token','failed'); $('#tokenBanner').style.display='flex'; return; }
  try{
    const [ov, runs, plans] = await Promise.all([
      api('/v1/admin/overview'), api('/v1/admin/runs'), api('/v1/admin/plans')
    ]);
    setConn('live','ok');
    renderKpis(ov.totals); renderRuns(runs); renderSites(ov.sites); renderPlans(plans);
  }catch(e){ if(e.message!=='401') setConn('error','failed'); }
}

setInterval(()=>{ $('#clock').textContent=new Date().toLocaleTimeString(); }, 1000);
setInterval(tick, 2500);
tick();
</script>
</body>
</html>
"""

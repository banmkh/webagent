#!/usr/bin/env python3
"""Write DIR/review.html: every answer with its screenshots, for a person to label without seeing the
judges. Labels stay in the browser; "Tải nhãn" saves human.json, which goes next to runs.json."""
import base64
import html
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Chấm tay WebVoyager</title><style>
body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:980px;padding:0 16px 80px;color:#1b1f24;background:#fff}
header{position:sticky;top:0;background:#fff;border-bottom:1px solid #d5dae0;padding:10px 0;display:flex;gap:16px;align-items:center;z-index:1}
article{border:1px solid #d5dae0;border-radius:8px;padding:16px;margin:20px 0}article.done{border-color:#3b7a57}
h2{font-size:17px;margin:0 0 6px}.meta{color:#59636e;font-size:14px}.ans{white-space:pre-wrap;background:#f4f6f8;padding:10px 12px;border-radius:6px}
.shots{display:flex;gap:8px;overflow-x:auto}.shots img{height:230px;border:1px solid #d5dae0}label{margin-right:18px}button{padding:7px 14px;font:inherit}
</style></head><body><header><b>Chấm tay</b><span id="n"></span><button id="save">Tải nhãn (human.json)</button></header>
<p>Chọn <b>Đạt</b> chỉ khi câu trả lời làm <b>trọn vẹn</b> yêu cầu và đúng với ảnh trang. Làm thiếu một phần, sai một chi tiết hoặc chỉ hướng dẫn bạn tự tìm là <b>Không đạt</b>.
Đáp án tham khảo của bộ đề có từ 2023–2024, trang đã thay đổi nên có thể khác.</p>@@
<script>
const K='wv-labels-%%',L=JSON.parse(localStorage.getItem(K)||'{}'),A=[...document.querySelectorAll('article')];
function paint(){document.getElementById('n').textContent=Object.keys(L).length+' / '+A.length;A.forEach(a=>a.classList.toggle('done',a.id in L))}
A.forEach(a=>a.querySelectorAll('input').forEach(i=>{i.checked=String(L[a.id])===i.value;i.onchange=()=>{L[a.id]=+i.value;localStorage.setItem(K,JSON.stringify(L));paint()}}));
document.querySelectorAll('img').forEach(i=>i.onclick=()=>window.open(i.src));
document.getElementById('save').onclick=()=>{const u=URL.createObjectURL(new Blob([JSON.stringify(L,null,1)],{type:'application/json'}));const x=document.createElement('a');x.href=u;x.download='human.json';x.click()};paint()
</script></body></html>"""


def main() -> int:
    out = Path(sys.argv[1])
    ref = {t["id"]: t for f in ("sample.json", "sample2.json") for t in json.loads((HERE / f).read_text())["tasks"]}
    parts = []
    for r in json.loads((out / "runs.json").read_text()):
        if r["outcome"] != "answered" or not r["answer"].strip():
            continue  # a failure by protocol
        shots = sorted((out / "shots" / r["id"].replace(" ", "_")).glob("*.png"), key=lambda p: int(p.stem))
        imgs = "".join(f'<img alt="Ảnh {i + 1}" src="data:image/png;base64,{base64.b64encode(p.read_bytes()).decode()}">' for i, p in enumerate(shots))
        e = html.escape
        steps = " → ".join(r["steps"]) or "không có bước thao tác"
        parts.append(f'<article id="{e(r["id"])}"><h2>{e(r["message"])}</h2><p class="meta">{e(r["id"])} · {e(r["final_url"][:140])}<br>Các bước: {e(steps)}</p>'
                     f'<div class="ans">{e(r["answer"])}</div><p class="meta">Đáp án tham khảo ({e(ref[r["id"]]["ref_type"])}): {e(ref[r["id"]]["ref_answer"])}</p>'
                     f'<div class="shots">{imgs}</div><p><label><input type="radio" name="{e(r["id"])}" value="1"> Đạt</label>'
                     f'<label><input type="radio" name="{e(r["id"])}" value="0"> Không đạt</label></p></article>')
    (out / "review.html").write_text(PAGE.replace("@@", "\n".join(parts)).replace("%%", out.resolve().parent.name + "-" + out.name))
    print(len(parts), "answers →", out / "review.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())

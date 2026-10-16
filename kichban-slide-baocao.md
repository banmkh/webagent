# Kịch bản slide báo cáo — Xây dựng framework trợ lý AI đa tác tử nhúng vào website, hỗ trợ hỏi đáp và thực thi hành động có kiểm soát bảo mật (Sitekick, 10 phút)

> Tài liệu gồm phần **nội dung trên slide** (chữ hiện lên màn hình) và **lời thoại** (phần nói) cho
> từng slide. Số liệu lấy từ repo `helpdesk` (README, `FUTURE.md`, `helpdesk-vault/`, `nghiemthut8.md`)
> tại thời điểm 02/10/2026.

---

## 0. Tính số slide tối thiểu

| Căn cứ | Giá trị |
|---|---|
| Thời lượng | 10 phút = 600 giây |
| Nhịp nói hợp lý | khoảng 60–90 giây/slide (dưới 60 s người nghe chưa kịp đọc, trên 90 s slide bị "đứng") |
| Số slide theo thời lượng | 600 / 90 ≈ **7** (tối thiểu) … 600 / 60 = 10 (tối đa) |
| Số mục bắt buộc | 7 mục (tên đề tài, mục tiêu, công nghệ, kiến trúc, kết quả hiện tại, khó khăn, kết quả mong đợi), mỗi mục ít nhất 1 slide → **7** |
| Mục nặng cần tách | **Kiến trúc** (thành phần + giao tiếp liên hệ thống + luồng agent/bảo mật) → +2, **Kết quả hiện tại** (tính năng + số liệu) → +1 |

**Kết luận: tối thiểu 10 slide**, trung bình 60 giây/slide. Đây là mức trần của khung 60–90 s, nên lời
thoại phải bám sát thời gian bên dưới. Phần kiến trúc chiếm khoảng 3,5 phút vì đây là trọng tâm kỹ thuật.
Chi tiết sâu hơn (endpoint, payload mẫu) nằm ở **Phụ lục A**, dùng làm slide dự phòng khi trả lời câu hỏi,
không trình chiếu trong 10 phút. Phần hỏi đáp nằm ngoài 10 phút, nên câu "Cảm ơn / Q&A" ghép vào cuối slide 10.

| # | Slide | Mục | Thời gian | Lũy kế |
|---|---|---|---|---|
| 1 | Tên đề tài | Tên đề tài | 0:30 | 0:30 |
| 2 | Bài toán & mục tiêu | Mục tiêu | 0:50 | 1:20 |
| 3 | Công nghệ sử dụng | Công nghệ | 0:40 | 2:00 |
| 4 | Kiến trúc tổng thể: toàn cảnh hệ thống | Kiến trúc | 1:15 | 3:15 |
| 5 | Giao tiếp với hệ thống khác | Kiến trúc | 1:20 | 4:35 |
| 6 | Luồng agent: đồ thị LangGraph 9 node | Kiến trúc | 1:10 | 5:45 |
| 7 | Kết quả hiện tại: tính năng | Kết quả hiện tại | 1:05 | 6:50 |
| 8 | Kết quả hiện tại: số liệu & demo | Kết quả hiện tại | 0:55 | 7:45 |
| 9 | Khó khăn đang vướng mắc | Khó khăn | 1:15 | 9:00 |
| 10 | Kết quả mong đợi & kết luận | Kết quả mong đợi | 1:00 | **10:00** |

---

## Slide 1 — Tên đề tài (0:30)

**Trên slide**
- Dòng nhỏ: BÁO CÁO ĐỀ TÀI · SITEKICK
- **Tên đề tài:** Xây dựng framework trợ lý AI đa tác tử nhúng vào website, hỗ trợ hỏi đáp và thực thi hành động có kiểm soát bảo mật
- Phụ đề: *Hỏi đáp có trích dẫn · Thực thi hành động thay người dùng · Kiểm soát bảo mật 3 tầng*
- Người thực hiện: Đoàn Vũ Thiên Ban · Giảng viên hướng dẫn: ThS. Nguyễn Hữu Tình

**Lời thoại**
> Em chào thầy cô và các anh chị. Em là Đoàn Vũ Thiên Ban. Hôm nay em xin báo cáo đề tài "Xây dựng framework trợ lý AI đa tác tử nhúng vào website, hỗ trợ hỏi đáp và thực thi hành động có kiểm soát bảo mật".
> Sản phẩm của đề tài có tên là Sitekick. Chỉ cần gắn một thẻ script, website sẽ có ngay một trợ lý vừa
> trả lời câu hỏi dựa trên tài liệu của chính site đó, vừa thực hiện thao tác thay người dùng, với cơ chế
> kiểm soát bảo mật ba tầng.

---

## Slide 2 — Bài toán & mục tiêu (0:50)

**Trên slide**
- **Bài toán**
  - Chatbot thông thường chỉ trả lời, không *làm* được việc. Khi cho LLM gọi API thì dễ bị lạm quyền:
    ảo giác tham số, truy cập dữ liệu người khác (IDOR), tự thực hiện thanh toán.
  - Mỗi website phải tự xây trợ lý riêng, tốn chi phí và khó tái sử dụng.
- **Mục tiêu**
  1. **Plug-and-play:** nhúng bằng 1 thẻ script, tự học tài liệu của site (crawl + RAG).
  2. **Trả lời có căn cứ:** có trích dẫn, *từ chối trả lời* khi không chắc (abstain), không bịa.
  3. **Thực thi hành động:** API-first, chạy được chuỗi nhiều bước trong một câu lệnh.
  4. **An toàn mặc định:** mức nhạy cảm do server quyết định, LLM không thể hạ cấp.

**Lời thoại**
> Chatbot hiện nay thường chỉ biết trả lời. Khi cho nó quyền gọi API thì phát sinh rủi ro: model có thể
> bịa tham số hoặc thao tác trên dữ liệu của người khác. Vì vậy đề tài đặt ra bốn mục tiêu: nhúng dễ,
> trả lời có căn cứ, làm được việc, và an toàn ngay từ thiết kế. Mục tiêu thứ tư là xương sống của toàn
> bộ kiến trúc.

---

## Slide 3 — Công nghệ sử dụng (0:40)

**Trên slide** (dạng 4 cột hoặc lưới logo)

| Tầng | Công nghệ |
|---|---|
| Agent backend | Python 3.12 · **FastAPI** · **LangGraph** (`StateGraph`) · OpenAI SDK |
| LLM | OpenRouter (GLM-4.7-flash…) · tự host llama.cpp (Gemma / Qwen) · định tuyến model theo vai trò |
| Tri thức / dữ liệu | **PostgreSQL + pgvector** (HNSW) · embedding `bge-small` (fastembed / ONNX) · crawler robots → sitemap → BFS |
| Widget | TypeScript · Vite · **Preact** · Shadow DOM · SSE streaming |
| Bảo mật | JWT ES256 / HS256 token ngắn hạn · RBAC theo user · mã OTP một lần (HMAC) cho L3 |
| Hạ tầng & quy trình | Docker multi-stage (pytest là CI gate) · Docker Compose · GitHub PR · Obsidian wiki · Claude Code `/orchestrate` |

**Lời thoại**
> Backend dùng FastAPI và LangGraph để mô hình hóa agent thành một đồ thị trạng thái. Lớp LLM được tách
> thành một "seam" duy nhất nên có thể chạy OpenRouter hoặc model tự host mà không phải sửa code. Tri thức
> lưu trong Postgres với pgvector. Widget viết bằng Preact trong Shadow DOM để không đụng CSS của site
> host. Toàn bộ chạy trong Docker, và image chỉ build được khi test pass.

---

## Slide 4 — Kiến trúc tổng thể: toàn cảnh hệ thống (1:15)

**Trên slide:** sơ đồ toàn cảnh đọc từ trái sang phải. Các số ①–⑥ là 6 kênh giao tiếp, chi tiết ở slide 5.

```
   [Người dùng]                                                         [Quản trị viên]
        │                                                ⑥ admin              │
┌─ HỆ THỐNG HOST ─────┐      ┌─ CO-PILOT SERVICE :8095 · tin cậy ─────────┐◀─────┘
│ ① Trang web host    │ ②    │ ┌────────┐ ┌─ Lõi agent (LangGraph) ─────┐ │ prompt ┌─ LLM backend ──────┐
│  ┌ Widget Sitekick ┐│◀────▶│ │Lớp API │ │ classify: phân loại ý định  │ │◀──────▶│ OpenRouter·llama.cpp│
│  │ Shadow DOM, SSE ││ REST │ │ chat   │ │ Câu hỏi  → RAG + critic     │ │ → JSON │ model theo vai trò  │
│  └─────────────────┘│ SSE  │ │ stream │ │ Hành động → plan → guard    │ │        └────────────────────┘
│        ▲ ③ ký token │      │ │ confirm│ └─────────────────────────────┘ │
│        ▼            │ ④⑤   │ │ revise │ ┌ Kho tri thức (RAG) ─────────┐ │  plan  ┌─ Postgres+pgvector ┐
│  Host backend       │◀────▶│ │ admin  │ ├ Action registry + guard ────┤ │◀──────▶│ plan dùng 1 lần    │
│  đăng nhập · RBAC   │ ⑥    │ │ auth   │ └ Execution adapter ──────────┘ │ vector │ chunk + vector HNSW│
│  API, tool, tài liệu│◀─────│ │ CORS   │   API-first · UI-auto (stub)    │        │ site profile · runs│
└─────────────────────┘crawl └─────────────────────────────────────────────┘        └────────────────────┘
```

| Vùng | Gồm những gì | Vai trò |
|---|---|---|
| **Hệ thống host** (bên trái) | Trang web + widget nhúng, host backend | Người dùng tương tác ở đây. Host giữ phiên đăng nhập, ký token, sở hữu API/tool và trang tài liệu |
| **Co-pilot service** (ở giữa, *tin cậy*) | Lớp API → lõi agent → kho tri thức, action registry + guard, execution adapter | Mọi quyết định (mức nhạy cảm, định danh, lời gọi HTTP) nằm ở đây. LLM chỉ đề xuất |
| **Hạ tầng phụ trợ** (bên phải) | LLM backend, Postgres + pgvector, quản trị viên | LLM thay được bằng cấu hình. DB lưu plan và vector. Admin nạp tài liệu và tùy biến trợ lý |

**Lời thoại**
> Đây là toàn cảnh hệ thống, đọc từ trái sang phải. Bên trái là hệ thống của website host: người dùng
> mở trang web, trên đó có widget Sitekick được nhúng bằng một thẻ script. Widget lấy token ngắn hạn từ
> host backend để chứng minh người dùng là ai. Ở giữa là co-pilot service, vùng tin cậy duy nhất. Mọi
> request đi qua lớp API, sau đó lõi agent LangGraph phân loại ý định: câu hỏi đi nhánh RAG có critic
> chấm điểm, yêu cầu hành động thì lập kế hoạch rồi qua guard. Action registry giữ mức L1/L2/L3 phía
> server và chống IDOR. Execution adapter thực hiện lời gọi thật: hôm nay qua API, sau này có thể là tự
> động hóa giao diện. Co-pilot nối với host theo hai chiều. Ở chế độ dispatch, co-pilot gọi API host
> bằng token của user. Ở chế độ host_delegated, host gửi request kèm danh sách tool, nhận bản kế hoạch
> và tự thực thi. Co-pilot cũng crawl trang tài liệu của host. Bên phải là LLM, Postgres và quản trị viên.
> Các số từ 1 đến 6 là sáu kênh giao tiếp, em trình bày ở slide tiếp theo.

---

## Slide 5 — Giao tiếp với hệ thống khác (1:20)

**Trên slide:** bảng 6 kênh tích hợp (mỗi dòng một biểu tượng)

| # | Kênh giao tiếp | Giao thức / định dạng | Mục đích |
|---|---|---|---|
| ① | **Nhúng vào website host** | 1 thẻ `<script data-api-base=… data-accent=… data-title=…>` hoặc `window.Copilot.init({getAuthToken, getApiToken})` | Gắn trợ lý vào site bất kỳ mà không sửa mã nguồn của site |
| ② | **Widget ↔ Co-pilot** | REST JSON `/v1/chat`, **SSE** `/v1/chat/stream` (contract `streaming-v1`), tự lùi về POST thường nếu server chưa hỗ trợ | Chat, stream câu trả lời, xác nhận/sửa plan |
| ③ | **Định danh người dùng** | Host ký **JWT ES256** (aud=copilot, ~5 phút); co-pilot kiểm tra bằng public key, quyền (role) chỉ lấy từ claim | Biết *ai* đang chat mà co-pilot không giữ mật khẩu hay phiên |
| ④ | **Thực thi hành động** | **dispatch**: co-pilot gọi API host, kèm `api_token` HS256 (scope=copilot, 5 phút) của chính user · **host_delegated**: co-pilot trả *descriptor* `{status:"execute", tool_name, args, plan_id}`, host tự chạy rồi gửi lại `tool_results` | Thao tác thật trên hệ thống host, đúng quyền của user |
| ⑤ | **Khai báo năng lực của host** | **Manifest JSON** lúc triển khai (method, path, args, enum, L1/L2/L3) hoặc **catalog `tools` gửi kèm mỗi request** (đã lọc theo quyền user) | Host tự mô tả các tool, co-pilot không cần biết trước nghiệp vụ |
| ⑥ | **Nạp tri thức & quản trị** | `/v1/admin/crawl` (robots → sitemap → BFS, chặn SSRF), `/v1/admin/ingest`, site profile draft → activate, dashboard quan sát | Học tài liệu của site, tùy biến giọng điệu, giám sát |

**Mã OTP cho L3:** co-pilot sinh mã 6 số, trả cho host qua header `X-Copilot-Challenge` (không nằm trong
body). Host gửi mã cho user qua kênh riêng (ví dụ inbox trong app).

**Điểm mấu chốt:** host chỉ cần (1) nhúng script, (2) ký token, (3) mô tả tool bằng JSON. **Không** phải
viết lại backend, và cũng **không** dùng MCP trong runtime (MCP chỉ là hướng mở rộng tương lai).

**Lời thoại**
> Đây là phần trọng tâm: hệ thống nói chuyện với bên ngoài qua sáu kênh. Thứ nhất, site host chỉ cần
> gắn một thẻ script. Thứ hai, widget gọi co-pilot qua REST và SSE theo một contract cố định, và nếu
> server chưa có streaming thì tự lùi về REST. Thứ ba, để biết ai đang chat, host ký một JWT ngắn hạn,
> co-pilot chỉ tin quyền ghi trong token đó. Thứ tư là thực thi, có hai cách: co-pilot tự gọi API của
> host bằng token 5 phút của chính người dùng, hoặc co-pilot chỉ trả bản kế hoạch để host tự chạy rồi
> báo kết quả lại, cách này cho phép xâu chuỗi nhiều bước. Thứ năm, host mô tả các tool của mình bằng
> manifest JSON hoặc gửi danh sách tool theo từng request. Cuối cùng là các API quản trị để crawl tài
> liệu và tùy biến trợ lý. Như vậy, để tích hợp, site host chỉ cần ba việc: nhúng script, ký token, và
> mô tả tool.

---

## Slide 6 — Luồng agent: đồ thị LangGraph 9 node (1:10)

**Trên slide:** giữ đúng đồ thị dưới đây, nhưng vẽ thành 3 làn màu. `classify` là cột bên trái, `respond` là cột bên phải, mỗi node là một hộp có mô tả ngắn.

```
classify ─┬─ action   → build_plan → guard ─┬─ L1 → execute → respond
          │                                  └─ L2/L3 → respond (card xác nhận)
          ├─ question → retrieve → generate → evaluate → manager ─(điểm thấp)→ generate
          │                          └─ abstain → respond
          └─ outlier / greeting / capabilities → respond
```

| Làn | Node | Vai trò |
|---|---|---|
| **Hành động** (cam) | `build_plan` → `guard` → `execute` | Chọn action + tham số, chặn ID do LLM gửi. Guard đọc mức do server đặt: **L1** chạy ngay, **L2/L3** trả card Confirm (L3 thêm OTP) |
| **Câu hỏi / RAG** (xanh) | `retrieve` → `generate` → `evaluate` → `manager` | Tìm chunk → viết câu trả lời có trích dẫn → critic chấm điểm → đủ điểm thì trả lời, ↺ điểm thấp mà còn lượt thì generate lại. ↘ Không đủ căn cứ thì từ chối (abstain) |
| **Khác** (xám) | `outlier` · `greeting` · `capabilities` | Hỏi lại / chào lại / liệt kê tool, không vào RAG hay plan |
| **Kết thúc** | `respond` → END | Trả `AgentResult`: đã trả lời, đã thực thi, cần xác nhận, cần OTP, từ chối, hỏi lại |

**Lời thoại**
> Mỗi câu chat đi qua một đồ thị LangGraph gồm 9 node, đọc từ trái sang phải. Bắt đầu ở classify: LLM
> phân loại ý định và rẽ vào một trong ba làn. Làn trên là hành động: build_plan chọn action và tham số,
> chặn mọi ID do LLM tự đưa; guard đọc mức nhạy cảm do server đặt. L1 thì execute chạy ngay, L2 và L3 thì
> trả card xác nhận, L3 còn cần mã OTP. Làn giữa là câu hỏi: retrieve tìm tài liệu, generate viết câu trả
> lời có trích dẫn, evaluate chấm điểm, manager quyết định trả lời hay sinh lại. Không đủ căn cứ thì từ
> chối chứ không bịa. Làn dưới là các trường hợp còn lại. Tất cả kết thúc ở respond.

---

## Slide 7 — Kết quả hiện tại: tính năng (1:05)

**Trên slide** (checklist ✅)
- ✅ Agent core LangGraph 9 node + bảo mật 3 tầng server-authoritative
- ✅ Knowledge base: crawler an toàn (chặn SSRF) → pgvector → RAG có trích dẫn + từ chối khi thiếu căn cứ + critic loop
- ✅ Widget 1 thẻ `<script>`: Shadow DOM, SSE streaming, theme, lưu hội thoại theo từng user (an toàn khi logout/login)
- ✅ **Chuỗi tool nhiều bước** trong một câu lệnh (ví dụ: *"viết intro cho game rồi tạo game giá 15$"*), tiếp tục chuỗi sau khi user xác nhận
- ✅ **Card xác nhận sửa được** (`/v1/revise`), tham số đi lại qua đầy đủ bước kiểm tra
- ✅ **2FA thật cho L3:** OTP một lần, chỉ lưu HMAC, gửi qua header
- ✅ Catalog tool theo từng request + trả lời "bạn làm được gì?" tức thì, không gọi LLM
- ✅ Site profile: LLM soạn nháp, người duyệt rồi mới kích hoạt
- ✅ Tích hợp thật với website host **steam-clone** (gamer / dev / admin)

**Lời thoại**
> Về kết quả, phần lõi đã hoàn thiện: agent, bảo mật ba tầng, knowledge base với crawler và RAG có trích
> dẫn, và widget nhúng một dòng. Trong tháng gần nhất, hệ thống được tích hợp thật với website steam-clone.
> Người dùng gõ một câu, agent tự chạy chuỗi nhiều tool. Card xác nhận cho phép sửa tham số trước khi
> duyệt, và hành động L3 dùng mã OTP thật thay cho mã dev cố định.

---

## Slide 8 — Kết quả hiện tại: số liệu & demo (0:55)

**Trên slide**

| Chỉ số | Giá trị |
|---|---|
| Pull request đã merge vào `main` | **28** (quy trình feature → PR → CI gate) |
| Test tự động (pytest, chạy trong Docker builder) | **~500 test**, xanh |
| Hành động demo qua ngôn ngữ tự nhiên | 16 kịch bản gamer + luồng dev/admin, kiểm chứng E2E trên Chrome thật |
| Load test | 100 flow người dùng thật, **84/100 đạt** |

**Độ trễ trước và sau tối ưu** (tắt "thinking" + streaming):

| Loại yêu cầu | Trước | Sau |
|---|---|---|
| Hành động đơn giản | ~29 s | **~7 s** |
| Hỏi đáp tài liệu | ~99 s | **~12 s** |
| Chuỗi nhiều bước | không hoàn thành | **~50 s** |
| OpenRouter: classify / "bạn làm được gì?" | — | **1–2 s / <50 ms** |

**Demo / video (nếu có thời gian):** `buy DiRT Rally` → card Verify → nhận mã trong inbox → thực thi.

**Lời thoại**
> Về số liệu: 28 PR đã merge, khoảng 500 test tự động chạy làm cổng CI. Em đã load test 100 luồng người
> dùng thật. Sau khi tắt chế độ "thinking" của model và bật streaming, hành động đơn giản giảm từ 29 giây
> xuống 7 giây, hỏi đáp từ 99 xuống 12 giây, và chuỗi nhiều bước từ chỗ không chạy được nay hoàn thành
> trong khoảng 50 giây. Khi dùng model hosted thì một lượt phân loại chỉ mất 1 đến 2 giây.

---

## Slide 9 — Khó khăn đang vướng mắc (1:15)

**Trên slide**

| Khó khăn | Biểu hiện | Hướng xử lý |
|---|---|---|
| **Độ trễ & timeout của LLM** | Model tự host chạy qua Cloudflare tunnel: trước tối ưu Q&A mất ~99 s, nhiều flow vượt timeout 120 s, lỗi lan theo dây chuyền khi tải tăng. Hiện vẫn còn **16/100 flow lỗi**, sinh nội dung qua tunnel có lúc mất ~4 phút | Đã tắt thinking và bật streaming. Tiếp theo: retry/backoff, nâng timeout hoặc stream end-to-end phía host |
| **Đầu ra LLM không ổn định** | JSON sai chuẩn hoặc có xuống dòng thô, nội dung rỗng hay bị bọc phần reasoning (model free), khoảng 3% lần sinh nội dung lỗi dù đã retry | Parser chịu lỗi, retry một lần, fail-safe về trạng thái hỏi lại người dùng |
| **Phân loại ý định sai với model nhỏ/rẻ** | "Can I sign up as admin?" bị hiểu thành yêu cầu hành động thay vì câu hỏi; mỗi model cho kết quả khác nhau | Bổ sung golden-set đánh giá classify, chỉnh prompt, định tuyến model theo vai trò |
| **Hạ tầng LLM thiếu ổn định** | URL tunnel đổi liên tục, key OpenRouter free-tier có hạn dùng và giới hạn tốc độ (429) | Lệnh `/set-llm` đổi endpoint nhanh, `.env` là nguồn cấu hình duy nhất. Cần key trả phí / GPU ổn định |
| **Hợp đồng tích hợp với host** | Site host chuyển sang điều phối phía server (ADR-0005), phải thiết kế lại contract planner ↔ gateway, có giai đoạn E2E bị dừng chờ chốt contract | Chốt chế độ `host_delegated` + catalog theo request; contract lưu trong `helpdesk-vault/contracts/` |
| **Phạm vi chưa phủ** | Thao tác không có API thì chưa làm được (UI-automation và DOM grounding mới là stub) | Đưa vào lộ trình trung hạn (slide 10) |

**Lời thoại**
> Khó khăn lớn nhất là độ trễ. Em chạy model tự host qua tunnel, nên lúc đầu một câu hỏi mất gần 100 giây
> và nhiều luồng bị timeout. Sau tối ưu đã nhanh hơn nhiều, nhưng vẫn còn 16 trên 100 luồng lỗi. Thứ hai là
> LLM trả về không ổn định: JSON sai, nội dung rỗng. Em phải viết parser chịu lỗi và cơ chế retry, và
> khi không chắc thì hệ thống hỏi lại người dùng chứ không đoán. Thứ ba, model nhỏ đôi khi phân loại sai ý
> định. Về hạ tầng, tunnel và key miễn phí không ổn định. Cuối cùng, phía website host đổi kiến trúc giữa
> chừng nên em phải thiết kế lại hợp đồng tích hợp.

---

## Slide 10 — Kết quả mong đợi & kết luận (1:00)

**Trên slide**
- **Ngắn hạn**
  - Tăng độ bền khi gọi LLM, giảm độ trễ chuỗi nhiều bước xuống dưới 30 s, nâng tỉ lệ đạt load test lên ≥ 95%
  - Rate limiting theo session/site · log có correlation id xuyên suốt · crawl định kỳ (phát hiện thay đổi bằng hash)
- **Trung hạn**
  - **Fallback UI-automation** cho thao tác không có API (điền form, bấm nút)
  - **DOM grounding:** trả lời dựa trên chính trang người dùng đang xem
  - Admin dashboard, multi-tenant (tách corpus theo site), widget i18n / a11y / mobile
- **Dài hạn:** adapter MCP-client (host công bố tool qua MCP) · triển khai cho nhiều website thật

**Kết luận:** Sitekick chứng minh được rằng một trợ lý AI có thể *làm việc* thay người dùng mà vẫn an
toàn. LLM chỉ đề xuất, còn server nắm quyền quyết định.

**Cảm ơn thầy cô / anh chị đã lắng nghe. Q&A**

**Lời thoại**
> Hướng tiếp theo: trước mắt là tăng độ bền và giảm độ trễ của chuỗi nhiều bước. Sau đó là chế độ tự động
> hóa giao diện cho những thao tác host không có API, và khả năng hiểu trang người dùng đang xem. Xa hơn
> là hỗ trợ MCP và triển khai cho nhiều site thật. Tóm lại, Sitekick cho thấy LLM có thể được trao quyền
> hành động, miễn là quyền quyết định cuối cùng luôn nằm ở server. Em xin cảm ơn và sẵn sàng nhận câu hỏi.

---

## Phụ lục A — Kiến trúc chi tiết (slide dự phòng cho Q&A)

### A.1 Luồng tích hợp chế độ `dispatch` (co-pilot tự thực thi)

```
User      Widget                Host backend            Co-pilot                 Host API
 │ đăng nhập ─────────────────────▶│                        │                        │
 │          │ getAuthToken() ──────▶│ JWT ES256 (5')         │                        │
 │          │ getApiToken()  ──────▶│ api_token HS256 (5')   │                        │
 │ "đổi bio"│ POST /v1/chat {message, history, auth_token, api_token} ──▶│           │
 │          │                       │      verify JWT → roles; classify → plan (L2)  │
 │          │◀── needs_confirmation {plan_id, editable_args, consequences} ──│       │
 │ Confirm ▶│ POST /v1/confirm/{plan_id} ───────────────────▶│ claim 1 lần, dựng lại │
 │          │                       │                        │ lời gọi ── PUT … ────▶│
 │          │◀────────────────── executed {result} ─────────│◀──────── 200 ─────────│
```

### A.2 Luồng tích hợp chế độ `host_delegated` (host tự thực thi, có chuỗi bước)

```
Widget        Host backend (:8000)                      Co-pilot planner (:8095)
  │ chat ──────▶│ POST /v1/chat {message, host_context{user_ref, roles},
  │             │                tools[đã lọc theo quyền]}  + service token ───▶│
  │             │◀──── {status:"execute", tool_name:"generate_game_content",     │
  │             │       args, plan_id, chain:true}                               │
  │             │ chạy tool trong phiên user (ghi audit)                         │
  │             │ POST /v1/chat + tool_results[{output}] ───────────────────────▶│
  │             │◀──── needs_confirmation create_game                            │
  │             │      (description = "$result:0.description", chain:false)      │
  │◀ card ──────│                                                                │
  │ Confirm ───▶│ POST /v1/confirm/{plan_id} ───────────────────────────────────▶│
  │             │◀──── {status:"execute", tool_name:"create_game"} → host chạy   │
```

- Trong chế độ này, co-pilot **tin `user_ref/roles` do host gửi** chỉ khi request đi qua cổng
  `COPILOT_SERVICE_TOKEN`. Ở production, thiếu token thì service không khởi động.
- Tham chiếu `$result:i.field` được giải phía server, nên văn bản đã sinh **không bị LLM gõ lại** (tránh
  sai lệch nội dung).
- Spec của tool được chọn được **chụp lại (snapshot) vào plan**, nên confirm/revise không cần gửi lại
  catalog. Nếu catalog mới không còn tool đó thì trả `role_not_permitted`.

### A.3 Ví dụ khai báo hành động (manifest v1)

```json
{
  "name": "topup_wallet",
  "description": "Add funds to the user's wallet.",
  "sensitivity": "L3",
  "method": "POST",
  "path": "/api/wallet/topup",
  "args": [{"name": "amount", "required": true}],
  "body": {"amount": "{amount}"},
  "consequences": ["Add {amount} to your wallet balance"]
}
```

- `{arg}` lấy từ tham số LLM đã qua kiểm tra. `{ctx.user_ref}` chỉ lấy từ ngữ cảnh server, LLM không ghi
  đè được (chống IDOR).
- `enum` giới hạn tập giá trị hợp lệ. Có khối `resolve` để đổi tên → id trước khi gọi API thay đổi dữ liệu.
- Manifest cấu hình sai thì service **dừng ngay khi khởi động** (`ManifestError`), không lặng lẽ chạy tiếp.

### A.4 Bảng endpoint

| Endpoint | Ai gọi | Chức năng |
|---|---|---|
| `POST /v1/chat` · `/v1/chat/stream` | Widget hoặc host backend | Một lượt chat: trả lời, đề xuất hoặc thực thi hành động |
| `POST /v1/confirm/{plan_id}` | Widget hoặc host | Xác nhận plan L2/L3 (L3 kèm mã OTP) |
| `POST /v1/revise/{plan_id}` | Widget hoặc host | Sửa tham số: hủy plan cũ, tạo plan mới qua đầy đủ bước kiểm tra |
| `POST /v1/admin/crawl` · `/ingest` | Quản trị viên | Nạp tài liệu vào kho tri thức |
| `/v1/admin/site-profile/*` | Quản trị viên | Soạn nháp → duyệt → kích hoạt hồ sơ site |
| `GET /v1/admin/overview` · `/runs` · `/plans` · `/dashboard` | Quản trị viên | Quan sát hoạt động |
| `GET /healthz` | Hạ tầng | Kiểm tra liveness |

### A.5 Các bước phân loại bên trong `classify` (slide ẩn "phan-loai")

**Trên slide:** 5 bước theo hàng ngang, rồi rẽ ra 5 kết quả phân loại (theo `src/copilot/nodes/classify.py`).

```
[1 Lời chào?] → [2 Năng lực?] → [3 Dựng prompt] → [4 Gọi LLM] → [5 Kiểm tra]
 không LLM       không LLM       profile+action     temp 0 → JSON   sai/lỗi → outlier
 → chào, dừng    → catalog, dừng  history=ngữ cảnh   category,args        │
                                  + roles đã xác thực                      ▼
      ┌──────────────┬───────────────┬──────────────┬──────────────┬──────────────┐
  question       capabilities      action          done           outlier
  câu nối tiếp →  danh sách tool   action+args →   chỉ khi đang   ngoài phạm vi /
  câu độc lập →   theo role, không  plan → guard;   chuỗi tool:    lỗi → hỏi lại
  RAG             do LLM viết       role, IDOR      tóm tắt, xong
                                    kiểm lại
```

**Nguyên tắc:** không chắc thì hỏi lại, không đoán. Roles chỉ là gợi ý cho LLM, server vẫn cưỡng chế ở plan/guard.

| Bước | Làm gì | Ghi chú kỹ thuật |
|---|---|---|
| 1 · Lời chào? | Cả câu chỉ là lời chào thì chào lại và dừng | Regex, không gọi LLM |
| 2 · Năng lực? | "Bạn làm được gì?" → liệt kê tool user được dùng | Regex, `capabilities.detect`; danh sách render từ catalog, < 50 ms |
| 3 · Dựng prompt | Site profile (framing) → danh sách action → quy tắc JSON; ghi chú history "chỉ là ngữ cảnh"; yêu cầu `standalone_query` nếu là câu nối tiếp; kèm `tool_results` khi đang chuỗi | User turn có `[verified user roles: …]`, lấy từ JWT |
| 4 · Gọi LLM | Trả về JSON `{category, intent, action_name, action_args}` | temperature 0, model riêng cho classify (`CLASSIFY_MODEL`) |
| 5 · Kiểm tra | Category ngoài tập cho phép, JSON hỏng, LLM lỗi → `outlier` | `done` chỉ hợp lệ khi có `tool_results`, có phục hồi JSON lỏng |

---

## Phụ lục B — Câu hỏi có thể gặp

| Câu hỏi | Ý trả lời |
|---|---|
| Nếu LLM bị prompt injection thì sao? | Mức nhạy cảm, định danh và lời gọi HTTP đều do server quyết định. LLM chỉ chọn action và tham số, mà tham số lại bị kiểm tra theo allow-list/enum. |
| Vì sao không dùng MCP để nói chuyện với host? | Action registry nội bộ cho phép kiểm soát mức nhạy cảm phía server. MCP đang được để dành làm adapter tương lai. |
| Khác gì chatbot RAG thông thường? | Có thêm nhánh hành động (thực thi và chạy chuỗi), từ chối trả lời khi thiếu căn cứ, và có critic loop. |
| Chi phí LLM? | Định tuyến model theo vai trò (classify dùng model rẻ), câu chào / "bạn làm được gì?" không tốn lời gọi LLM. Rate limiting nằm trong kế hoạch. |

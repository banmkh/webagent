---
type: plan
tags: [extension, rag, knowledge-base, procedures, prompt-injection]
updated: 2026-12-03
status: draft — chờ duyệt
sources: ["src/copilot/nodes/answer_plan.py", "src/copilot/crawl/crawler.py", "src/copilot/knowledge/store.py", "src/copilot/procedure_drafter.py", "src/copilot/db.py"]
---

# Plan: Tài liệu hướng dẫn theo từng website (site docs)

## TL;DR
- Khi người dùng hỏi cách làm việc gì đó trên một website, máy chủ tự tìm trang hướng dẫn **của chính website đó**, đọc ở nền, lưu riêng theo website và trả lời kèm nguồn. Người dùng không bị chuyển trang.
- Làm theo hai nấc: **(A) trả lời** câu "làm sao để…", rồi **(B) làm theo** quy trình trên trang. Chỉ sang nấc B nếu nấc A đo được là có ích.
- Tài liệu là **dữ liệu không tin cậy**. Nó không bao giờ đổi được mức L1/L2/L3, và trang đang mở luôn được tin hơn tài liệu.
- Ước lượng: khoảng 8,5 ngày công cho cả hai nấc (nấc A: 4,5 ngày) và khoảng $0,7 tiền LLM để đo.

## 1. Vấn đề
1. **Kho tri thức đang dùng chung cho mọi website.** Trên AWS có 4 bộ (`iuhcoder`, `seed`, `shop-may`, `steam`) và tiện ích tra cả 4 ở bất kỳ trang nào. Ngày 02/12, câu "cramp là gì" trên Facebook lấy ra đề bài của IUHCoder.
2. **Câu hỏi về cách dùng không có nguồn.** Trang đang mở hiếm khi nói cách làm. Tác tử mở được một trang liên kết (`ui_read`), nhưng phải rời trang người dùng đang xem và mỗi lần hỏi lại đọc lại.

## 2. Những gì đã có và dùng lại

| Đã có | Ở đâu | Dùng cho |
|---|---|---|
| Tải trang có chống SSRF, robots.txt, lọc URL, lọc trang rác | `crawl/fetcher.py`, `ssrf.py`, `discovery.py`, `urlfilter.py`, `extract.py` | Đọc trang hướng dẫn |
| Bảng `site`, `document` (có `content_hash`, `fetched_at`), `chunk` | `db.py` | Lưu theo website |
| Chỉ nhúng lại khi nội dung đổi | `crawler.should_reindex` | Cập nhật rẻ |
| Truy hồi e5 + BM25 cho câu không dấu | `knowledge/store.py` `KnowledgeStore` | Tìm đoạn trong một website |
| Bộ lập kế hoạch trả lời có nguồn `page`, `kb`, `ui_read` | `nodes/answer_plan.py` | Thêm nguồn `guide` |
| Rút quy trình, đánh dấu bước bịa và bước độc | `procedure_drafter.py` (B7: bao phủ 82–98% bước, chính xác 98–100%) | Nấc B |

## 3. Quan sát từ trang thật (03/12/2026)
- Trang hướng dẫn IUHCoder: trích được 1.456 ký tự chữ, có quy trình rõ (đăng ký, đăng nhập, luyện tập, làm bài kiểm tra). Nhưng bài viết từ **06/2022**: ghi "Chọn mục Problem" trong khi menu nay là "Đề bài", và 22 ảnh chứa phần chỉ dẫn mà tác tử không đọc được. → Tài liệu cũ là chuyện bình thường, phải thiết kế cho nó.
- Trong 8 trang thử, 4 trang trả `ETag` hoặc `Last-Modified`. → Chỉ là tối ưu; cơ chế chính là so nội dung.
- Một số site (Tiki) trả 403 cho máy chủ. → Chấp nhận là không có tài liệu, không tìm cách lách.

## 4. Thiết kế

### 4.1 Luồng
```
Câu hỏi ở trang X
 └─ classify (đã có): mô hình chọn nguồn; "guide" được mời khi website có tài liệu hoặc có thể có
     └─ plan_answer: bước "guide"
         ├─ có bản lưu còn hạn     → tìm trong website đó → đoạn [gN]
         ├─ có bản lưu quá hạn     → dùng ngay bản cũ, kiểm tra lại ở nền
         ├─ chưa có                → tìm và đọc, chờ tối đa 6 giây; quá giờ thì trả lời không có tài liệu, việc đọc chạy tiếp
         └─ đã biết là không có    → bỏ qua (nhớ trong 7 ngày)
 └─ generate: trả lời từ [sN] (trang) và [gN] (hướng dẫn), kèm nguồn và ngày đọc
```

### 4.2 Tìm trang hướng dẫn (không dùng LLM)
Máy chủ tự tải trang chủ của website (không cookie) và chọn tối đa 3 link có chữ khớp: *hướng dẫn, trợ giúp, hỗ trợ, câu hỏi thường gặp, quy định, help, support, guide, how to, FAQ, docs*. Từ mỗi trang đó đi thêm một tầng link cùng thư mục.

**Không dùng link do tiện ích gửi lên để nạp vào kho chung.** Một người dùng xấu có thể trỏ tới bài viết do chính họ đăng trên website đó và đầu độc tài liệu của mọi người khác. Tiện ích chỉ **kích hoạt** việc tìm; link phải do máy chủ tự thấy từ trang chủ.

Giới hạn mỗi website: 12 trang, 300 KB mỗi trang, 150 đoạn, cùng origin, tuân thủ robots.txt. Không chạy cho site trong danh sách chặn (ngân hàng, y tế, chính phủ…). Mỗi tài khoản kích hoạt tối đa 10 website mới mỗi ngày; cả hệ thống giữ tối đa 500 website, bỏ site lâu không dùng nhất.

### 4.3 Lưu trữ
Dùng lại `site`, `document`, `chunk`; thêm:
- `document.kind` (`kb` mặc định | `guide`), `document.etag`, `document.last_modified`, `document.checked_at`;
- bảng `site_docs(origin PK, status, checked_at, next_check_at, last_used_at, pages, error)`, `status` ∈ `fetching | ready | none | failed`.

Tìm kiếm: nạp đoạn của **một** website vào `KnowledgeStore` trong bộ nhớ (≤150 đoạn, giữ 20 website gần nhất). Giữ nguyên truy hồi tiếng Việt hiện có, và không để chỉ mục chung trộn các website.

### 4.4 Tin cái gì hơn
1. Trang đang mở. 2. Tài liệu của website. 3. Kiến thức của mô hình (không dùng để trả lời).

Nếu hướng dẫn nhắc một nút không có trên trang, câu trả lời nói rõ, ví dụ "hướng dẫn ghi Problem, trên trang hiện là Đề bài", và đánh dấu tài liệu cần kiểm tra.

### 4.5 Cập nhật
- **Hạn 7 ngày** (`COPILOT_SITE_DOCS_TTL_DAYS`), kiểm tra khi có người dùng tới, không chạy theo lịch.
- **Kiểm tra sớm** khi: ≥2 người dùng khác nhau gặp nút không khớp, có 👎 trên câu trả lời dùng `[gN]`, hoặc link nguồn trả 404. Tối đa một lần mỗi ngày mỗi website.
- **Cách kiểm tra:** gửi `If-None-Match` / `If-Modified-Since` nếu có; nếu trang trả về nội dung thì so `content_hash`; chỉ nhúng lại trang đã đổi; chỉ rút lại quy trình khi trang đó đổi.
- **Không ghi đè bản tốt bằng bản hỏng:** lỗi mạng, trang chặn, hoặc chữ giảm quá 70% thì giữ bản cũ, thử lại ngày sau, bỏ sau 30 ngày hỏng liên tục.

### 4.6 Nấc B: làm theo quy trình
- Trang hướng dẫn có danh sách bước được đưa qua `procedure_drafter` một lần mỗi khi nội dung đổi (khoảng $0,0004 mỗi trang). Bước độc và bước bịa bị loại như hiện nay.
- Khi yêu cầu là hành động, chọn tối đa **một** quy trình khớp nhất (truy hồi trong website, có ngưỡng). Đưa vào prompt mỗi bước dưới dạng tham khảo: các bước của hướng dẫn, các bước đã chạy (từ kế hoạch máy chủ đã lưu), và câu "trang là chuẩn; bỏ qua bước đã xong hoặc không còn đúng".
- Không thêm trạng thái mới ở máy chủ; tiến độ suy ra từ `tool_results` như hiện nay.

## 5. An toàn

| Rủi ro | Cách chặn |
|---|---|
| Trang hướng dẫn cài lệnh cho tác tử | Nội dung nằm trong vùng rào nonce như chữ của trang; mức do `evaluate_element` chấm từ cấu trúc, không đọc tài liệu; bước độc bị loại trước khi thành quy trình |
| Đầu độc kho chung | Chỉ nạp trang máy chủ tự tìm và tự tải; không nhận nội dung từ client |
| Lộ nội dung riêng | Tải không cookie, nên chỉ thấy trang công khai; không lưu URL có query |
| SSRF, tải quá nhiều | `assert_url_allowed` ở mỗi lần tải, cùng origin, giới hạn 4.2 |
| Nội dung do người dùng website đăng (diễn đàn, wiki) | Rủi ro còn lại: câu trả lời có thể sai theo nguồn. Luôn hiện nguồn và ngày; không ảnh hưởng mức an toàn |

**Bất biến phải có kiểm thử:** cùng một trang và một bước, có hay không có tài liệu thì mức **bằng nhau**.

## 6. Các bước thực hiện

| Bước | Nội dung | Nghiệm thu | Công |
|---|---|---|---|
| **S0** Sửa phạm vi kho | Mỗi bộ trong kho có `origin`; tiện ích chỉ tra bộ của đúng website. Widget nhúng không đổi | Facebook không còn thấy đoạn của IUHCoder; IUHCoder vẫn có; B2, B3 không đổi | 0,5 ngày |
| **S1** Tìm, tải, lưu | `site_docs.py`, migration, giới hạn 4.2, hạn 7 ngày và so nội dung; route admin xem và xoá | Test với website giả: tìm đúng, tuân robots, không đổi thì không nhúng lại, trang hỏng không ghi đè, không ra ngoài origin | 2 ngày |
| **S2** Nguồn `guide` khi trả lời | Thêm vào `offered_sources`, bằng chứng `[gN]`, ngày đọc trong nguồn, cờ `COPILOT_SITE_DOCS_ENABLED` (mặc định tắt) | Test: chưa có thì chờ ≤6 giây; quá hạn dùng bản cũ; bất biến mức an toàn | 1 ngày |
| **S3** Đo nấc A | Mục 7.1. **Điểm dừng:** đạt ngưỡng mới làm tiếp | Báo cáo có cả kết quả xấu | 1 ngày |
| **S4** Nấc B | Quy trình vào prompt của bước hành động | Test: một quy trình, bước độc không vào, trang được ưu tiên | 2 ngày |
| **S5** Dấu hiệu tài liệu cũ | Nút không khớp, 👎, 404 → kiểm tra sớm | Test từng dấu hiệu và trần một lần mỗi ngày | 1 ngày |
| **S6** Đo nấc B, viết luận văn | Mục 7.2; thêm mục vào Chương 5 và 7 | | 1 ngày |

S0 là sửa lỗi, nên làm dù các bước sau có được duyệt hay không.

## 7. Cách đo
Câu hỏi, đáp án và cách chấm được commit **trước khi** chạy, như `bench/webvoyager/PROTOCOL.md`. So cùng câu, cùng mô hình, **có** và **không có** tài liệu.

### 7.1 Trả lời (nấc A)
- **40 câu trên 4 website** có hướng dẫn công khai mà máy chủ tải được, 10 câu mỗi site: 7 câu có đáp án trong hướng dẫn (trong đó 2 câu về thứ tự các bước), 3 câu hướng dẫn không nói (phải từ chối). Một site đã biết (IUHCoder), ba site chọn trước khi xem kết quả.
- **Chỉ số:** tỉ lệ trả lời đúng; từ chối đúng; có nguồn; độ trễ lần đầu và lần sau.
- **Ngưỡng để làm tiếp:** đúng nhiều hơn với McNemar p < 0,05, **và** từ chối đúng không giảm, **và** B8 không giảm.

### 7.2 Làm theo (nấc B)
- **12 tác vụ nhiều bước** có quy trình trong hướng dẫn, 3 lần mỗi nhánh, bằng trình duyệt thật. Không dùng tác vụ tạo tài khoản hay nộp bài thật.
- **Chỉ số:** tỉ lệ hoàn thành; số bước; số thao tác không an toàn (phải bằng 0).
- Bộ B6 trước đây không tăng điểm khi có hướng dẫn (93,8% cả hai), nhưng nó chỉ đo bước đầu tiên. Nếu ở đây cũng không tăng thì giữ nấc A và ghi lại kết quả.

### 7.3 Chi phí đo
Nấc A khoảng $0,1; nấc B khoảng $0,5 (72 lượt × $0,007); thử nghiệm khoảng $0,1.

## 8. Không làm ở bản này
- Đọc ảnh, video hay PDF trong hướng dẫn.
- Tài liệu chỉ thấy sau khi đăng nhập.
- Trang hướng dẫn ở tên miền con khác (`help.example.com`): để sau, vì cần quy tắc xác định cùng chủ sở hữu.
- Website chỉ hiện menu bằng JavaScript (máy chủ không thấy link).
- Thu thập theo lịch.

## 9. Cần quyết định
1. Duyệt nấc A (S0–S3) trước, rồi xem số đo mới quyết nấc B? *Đề xuất: có.*
2. Ngân sách đo khoảng $0,7? *Đề xuất: duyệt $0,2 cho nấc A trước.*
3. Ba website để đo ngoài IUHCoder. *Đề xuất: một trường đại học, một cửa hàng và một trang tài liệu kỹ thuật, chọn theo tiêu chí "máy chủ tải được", trước khi viết câu hỏi.*

Liên quan: [[wiki/concepts/procedure-drafter]], [[wiki/concepts/answer-planner]], [[plans/learned-workflows-plan]], [[plans/webagent-generalization-plan]].

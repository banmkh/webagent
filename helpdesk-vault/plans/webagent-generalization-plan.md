---
type: plan
tags: [extension, dom-agent, evaluation, generalization]
updated: 2026-11-23
status: draft — chờ duyệt
sources: ["bench-results/2026-11-23-gen-suite/gen_tasks.json", "extension/src/page-model.ts", "src/copilot/ui_agent.py", "src/copilot/nodes/answer_plan.py", "extension/src/loop.ts", "widget/src/dom-snapshot.ts"]
---

# Plan: Cải thiện tổng quát cho WebAgent (từ request thật)

## TL;DR
- 46 request thật của người dùng → **20 tác vụ tổng quát hoá** trên 4 site khác loại: tin tức (Yahoo, tiếng Anh), trường đại học (IUH), trang thi lập trình (VNOI), ShopTest.
- Lần chạy đầu: **20/37 đạt**. Các lượt trượt rơi vào **6 nguyên nhân gốc**. Không nguyên nhân nào chỉ đúng riêng cho một site.
- Đã sửa 2 nhóm rẻ nhất (bảng ở mục 3); phần kết quả đo nằm ở mục 4.
- Các hướng còn lại được xếp theo **lợi ích / chi phí** ở mục 5.

## 1. Bộ test
- `bench-results/2026-11-23-gen-suite/gen_tasks.json`: 20 tác vụ, mỗi tác vụ 2 lần chạy.
- Mỗi tác vụ được viết lại từ **một dạng** request thật, không phải chép nguyên văn: hỏi chủ đề, gõ sai, tóm tắt + dịch, điều hướng menu, nhiều ràng buộc, nhu cầu mơ hồ, nhiều món + thanh toán…
- Codeforces bị loại vì Cloudflare chặn (403).

## 2. Nguyên nhân gốc (từ trace)

| # | Nguyên nhân | Tác vụ trượt | Bằng chứng trace |
|---|---|---|---|
| R1 | **Đọc trang hẹp khi câu hỏi không trùng từ nào với trang** (câu hỏi tiếng Việt / trang tiếng Anh, hoặc "tóm tắt trang"): bộ chọn đoạn dừng sau 4 đoạn. Trang tin là chuỗi tiêu đề trống thân bài, nên 4 đoạn ≈ 4 tiêu đề | news_world_topic, news_summarize_vi | `plan_answer` n_hits=4, prompt generate chỉ 329 token → "không tìm thấy" |
| R2 | **Gõ sai chính tả → outlier** ("trng đông") | news_typo_topic | `classify` category=outlier, 2/2 |
| R3 | **Câu trả lời nằm ở trang khác**: model trả lời từ trang hiện tại rồi bỏ cuộc thay vì đi tìm | shop_cheapest_seller_q, uni_admission_q | `generate` → "không tìm thấy", 0 bước UI |
| R4 | **Menu xổ (hover)**: "Tuyển sinh" có `href="#"`, link thật nằm trong submenu bị ẩn (`display:none`), nên không có trong snapshot. Bấm không có tác dụng, chốt chặn lặp dừng lượt | uni_admission_nav, uni_admission_q | 2 lần `ui_click e8` → "bước vừa làm xong" |
| R5 | **Dùng nhầm ô tìm kiếm**: điền "binary search" vào ô *Search contest…* khi người dùng muốn bài tập; sau đó bước không hợp lệ thì bị từ chối luôn | oj_problems_topic | `ui_fill e19` rồi `ui_click e19` → `ui_invalid_step` |
| R6 | **Yêu cầu nhiều phần**: quên món thứ nhất khi chuyển sang món thứ hai; trần 8 bước không đủ cho "2 món + giỏ + thanh toán" | shop_two_items_pay | rep0 bỏ quần jean; rep1 hết 8 bước |
| — | Tiêu chí chấm quá chặt (agent đã gợi ý được đầm dự tiệc kèm giá) | shop_gala_vague | chấm tay: đạt |

## 3. Đã sửa trong lượt này (tổng quát, không gắn site)

| Sửa | Ở đâu | Nhắm vào |
|---|---|---|
| F1. Chuỗi tiêu đề liền nhau (không thân bài) gộp thành một đoạn. Khi **không đoạn nào** trùng từ với câu hỏi thì đọc trang theo thứ tự đến hết ngân sách 12 đoạn / 2000 ký tự, thay vì dừng ở 4 | `extension/src/page-model.ts` (`mergeHeadlines`, `selectSections`) | R1: mọi trang tin / danh sách; câu hỏi khác ngôn ngữ với trang; "tóm tắt / dịch trang này" |
| F2. Bốn luật nhiệm vụ (chỉ với snapshot v2, prompt v1 không đổi byte): đọc chữ gõ sai thành từ gần nhất; câu trả lời ở trang khác thì đi tới trang đó trước; kiểm tra ô tìm kiếm tìm cái gì; nhiều món thì làm xong từng món, không bỏ ràng buộc | `ui_agent.ui_task_rules()` | R2, R3, R5, R6 (phần quên món) |

## 4. Kết quả đo (local, deepseek-v4.1-flash, 2 lần / tác vụ)

| Tác vụ | Trước | Sau | Ghi chú |
|---|---|---|---|
| Tin theo chủ đề / gõ sai / tóm tắt + dịch | 0/6 | 5/6 | 1 lượt gõ sai kết thúc bằng câu dừng thay vì trả lời |
| "Shop nào bán polo rẻ nhất" | 0/2 | 1/2 | lượt còn lại dừng sau khi tìm, chưa trả lời |
| VNOI: bài theo chủ đề | 0/2 | 2/2 | đã vào đúng `/problems`; câu kết chưa đẹp |
| 👎 "1 bộ trang phục nam" (vòng lặp đến hết 8 bước) | 0/3 | 2/2 | thêm F3: chặn vòng A→B→A, trả lời từ trang |
| 👎 "đồng hồ và trang sức" | 0/1 (live) | 3/3 | |
| 👎 "Baso … tổng lượt bán" (outlier) | 0/1 (live) | 2/2 | tổng đúng: 1.364 |
| Đối chứng: lọc shop (polo / jean / ổ cứng / tech) | 10/10 | 10/10 | không lùi |
| IUH tuyển sinh (menu hover) | 0/4 | 0/4 | cần hướng 2 |
| Thêm 2 món rồi mở giỏ | 2/2 | 0/4 | model đếm sai món, có dao động; cần hướng 3 |

- **F3 (thêm sau 👎):** các điểm dừng do lặp cũng được chuyển sang trả lời từ trang. Chi tiết:
  - click lặp A→B→A, hoặc cùng một control bị bấm lần thứ 3 khi người dùng không đếm, thì dừng vòng;
  - mọi điểm dừng do lặp, trên trang v2 có chữ, trả lời từ trang hiện tại, kèm các bước đã làm;
  - regex "người dùng yêu cầu lặp" chỉ bắt số đếm 2–99, nên "1 bộ" hay giá tiền không còn tắt chốt chặn;
  - ghi chú bước thêm số lần ("Count so far: … ×2").
- **Chi phí:** khoảng $0,19 cho mọi lần chạy lại. Tổng của ngân sách $1 là khoảng $0,27.

## 5. Hướng tiếp theo (xếp theo lợi ích / chi phí)

| Ưu tiên | Hướng | Giải quyết | Chi phí ước tính | Ghi chú phạm vi |
|---|---|---|---|---|
| 1 ✅ (2026-11-24) | **Bước không hiệu lực → thử lại có phản hồi** thay vì dừng: khi click không đổi URL/DOM hoặc bước bị `ui_invalid_step`, gửi lại cho model một ghi chú "bước X không có tác dụng / không hợp lệ vì …, chọn cách khác" (tối đa 1 lần / lượt) | R4, R5 | nhỏ: `plan.py` + `chain.tool_results_note` + test | trong phạm vi hiện tại |
| 2 ✅ (2026-11-24, chỉ extension, widget nhúng giữ nguyên) | **Submenu ẩn trong snapshot**: link nằm trong `nav`/`header`, bị ẩn chỉ vì menu chưa hover, được đưa vào snapshot với cờ `menu`. Khi thực thi, link ẩn cùng origin thì điều hướng thẳng theo `href` (server vẫn kiểm L1 theo route) | R4 (mọi site có mega-menu: trường, báo, shop lớn) | vừa: `widget/src/dom-snapshot.ts` (dùng chung với widget nhúng → cần test cả hai), `dom-actions.ts` | **chạm widget nhúng**: cần anh/chị duyệt |
| 3 | **Bộ theo dõi mục tiêu** (goal checklist): ở bước đầu, classify tách request thành danh sách mục nhỏ (món, ràng buộc giá, hành động cuối). Server lưu trong plan store, mỗi bước gửi lại "đã xong: …; còn: …" | R6, D (nhiều ràng buộc) | vừa: thêm 1 trường trong output classify, không thêm lượt gọi LLM | trong phạm vi |
| 4 ✅ (2026-11-24, dạng gõ "tiếp tục") | **Hết trần bước → "Đã làm: …. Tiếp tục?"** với nút Tiếp tục (thay vì "Stopped after 8 steps") | R6 | nhỏ–vừa: `loop.ts` + panel | trong phạm vi |
| 5 | **Hỏi → đi tìm** (answer-by-navigating) chắc chắn hơn luật prompt: khi `generate` trả "không tìm thấy" trên trang v2 và site có ô tìm kiếm / link khớp, tự chuyển thành vòng hành động 1 lần | R3 | vừa: nối `answer_plan` → classify lại; thêm ≤1 lượt gọi LLM | trong phạm vi (mở rộng PR5′) |
| 6 | **Bộ hồi quy đa site từ request thật**: giữ `gen_tasks.json` + thêm mỗi 👎 mới thành 1 tác vụ; chạy trước mỗi deploy (~$0,08 / lượt) | chống lùi | nhỏ | trong phạm vi |
| 7 | So sánh model trên các ca khó (flash vs model lớn hơn cho riêng bước classify) | tất cả | chỉ tốn ngân sách | **cần duyệt ngân sách** |

## Bất biến
- Mức L1/L2/L3 vẫn do server quyết định. Không hướng nào ở trên cho model hạ mức hay thêm nguồn ghi.
- Submenu ẩn (hướng 2) vẫn đi qua `evaluate_element` như link thường.
- Prompt v1 (widget nhúng) giữ nguyên byte; luật mới chỉ áp cho snapshot v2.

## 6. Kiểm chứng tổng quát (2026-11-24): site held-out
Mục tiêu của anh/chị: tối ưu cho mọi site, không cho riêng một website.
- **Luật trung lập:** `ui_task_rules` viết theo các khái niệm chung (item, danh sách, mục, ràng buộc). Test `test_v2_prompts_carry_no_site_specific_words` khóa lại, không cho prompt chứa tên, nhãn hay sản phẩm của một site cụ thể.
- **Site held-out** (chưa từng dùng khi chỉnh): VnExpress, Wikipedia vi/en, Hacker News, MDN, books/quotes.toscrape. 12 tác vụ × 2:

| Bản | Đạt |
|---|---|
| `cc94a06` (trước) | 14/24 |
| + luật trung lập, đọc trang | 16/24 |
| + đọc lại trang theo ngôn ngữ của trang | 18/24 |

- **Các sửa tổng quát thêm** (mỗi sửa nhắm một lớp lỗi, không nhắm site):
  - link menu ẩn đặt cạnh mục menu → IUH 0/4 → 2/2;
  - Enter trong ô tìm kiếm không có nút gửi → VNOI 0/2 → 2/2;
  - bấm lại phần tử bị trang render lại (rebind) → VnExpress 0/4 → 1/2;
  - đánh dấu link trỏ về chính trang hiện tại;
  - thử lại 1 lần sau lỗi bước.
- **Còn mở:**
  - tìm trên MDN (ô tìm kiếm mở dạng modal);
  - đếm món trong yêu cầu nhiều phần (hướng 3);
  - trần 8 bước (hướng 4).

## 7. Kiểm chứng live trên AWS (`1fb26ea`, 24/11)
- VnExpress "Thể thao" 2/2 (trước đó 0/2: header render lại).
- IUH tuyển sinh 2/2, HN Ask 2/2.
- **VNOI bài theo chủ đề 0/2: hết 8 bước.** Model đã tìm đúng ở mục Problems (có Enter), nhưng sau đó mở một bài rồi quay lại tìm lần nữa, thay vì trả lời bằng danh sách. Đây là lớp lỗi "duyệt thay vì trả lời" sau khi danh sách đã hiện, gặp cả trên shop. Hướng 3 (checklist mục tiêu, có tiêu chí "xong") là chỗ sửa đúng. Chặn thêm bằng guard cứng có rủi ro làm hỏng yêu cầu nhiều món.

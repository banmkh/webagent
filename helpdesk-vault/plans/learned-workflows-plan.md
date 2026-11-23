---
type: plan
tags: [extension, dom-agent, workflows, memory]
updated: 2026-11-23
status: draft — chờ duyệt
sources: ["src/copilot/site_profile.py", "src/copilot/procedure_drafter.py", "src/copilot/app.py", "src/copilot/nodes/plan.py", "extension/src/loop.ts"]
---

# Plan: Quy trình đã học (learned workflows) cho extension

## Bối cảnh
- Model flash hay đi sai thứ tự trên các trang lạ: điền rồi quên bấm gửi, lọc mà không bấm "Áp dụng".
- Host UI Guide `playbooks` (`site_profile.py`) đã giải quyết việc này cho **website hợp tác**: quản trị viên viết sẵn quy trình và chúng được đưa vào prompt làm gợi ý. Với extension trên web bất kỳ thì guide bị tắt (`guide_for` trả `None`).
- **Mục tiêu:** một lần chạy thành công có thể được người dùng **lưu lại**, để lần sau trên cùng site, yêu cầu tương tự được gợi ý đúng chuỗi bước.

## Quyết định thiết kế (đề xuất)

| # | Quyết định | Lý do |
|---|---|---|
| D1 | Sau một lượt chạy thành công, panel **tự gợi ý** ngay dưới câu trả lời: "Lưu quy trình này cho lần sau? [Lưu] [Bỏ qua]". Người dùng không phải gõ lệnh. Chỉ lưu khi bấm **Lưu** (không tự lưu). Gợi ý chỉ hiện khi đáng: ≥2 bước, sạch (D6), chưa trùng quy trình đã có. Có "Không hỏi lại cho site này" | Người dùng không phải nhớ lệnh, vẫn kiểm soát; không làm phiền ở lượt 1 bước hay lượt đã lưu |
| D2 | Server **dựng quy trình từ các plan đã lưu của chính nó** (owner-checked), không tin danh sách bước do client gửi | Cùng nguyên tắc với step note (`_describe_ui_steps`) |
| D3 | **Không lưu giá trị đã điền.** Mỗi giá trị thành một slot đặt theo nhãn ô (`{Từ khóa tìm kiếm}`) | Không giữ dữ liệu cá nhân; lần sau giá trị lấy từ lời người dùng (luật S3 giữ nguyên) |
| D4 | Phạm vi **theo từng tài khoản** (không cho guest). Không chia sẻ giữa người dùng | Chống "đầu độc" quy trình |
| D5 | Quy trình chỉ là **gợi ý trong prompt**, nằm trong fence dữ liệu không tin cậy. Mỗi bước vẫn qua `bind_step` / `evaluate_element` | Không quy trình nào hạ được mức hay vượt R1–R7 |
| D6 | **Không lưu được** nếu có bước bị refuse, bàn giao (ô bí mật / CAPTCHA), ở mức L3, hoặc có bước lỗi | Chỉ lưu đường đi sạch |
| D7 | Quy trình tự **"cũ"** sau 3 lần không khớp control (giao diện site đổi) và không được gợi ý nữa | Tự dọn |

## Mô hình dữ liệu (Postgres, cùng DB với token/tài khoản PR1b)
```
ext_workflows(
  id uuid pk, account_id fk, origin text,            -- khớp chính xác origin
  intent text,                                       -- câu yêu cầu đầu tiên của lượt (≤200 ký tự, người dùng sửa được)
  steps jsonb,   -- ≤10: {tool, control:{tag,type,role,label,name,form_key}, route, slot|null, option|null}
  uses int, misses int, status text ('active'|'stale'), created_at, last_used_at)
```
- Giới hạn 50 quy trình / tài khoản. Nhãn đi qua `normalize_label`.
- Option của `ui_select` được lưu, vì đó là nhãn của trang, không phải chữ người dùng gõ.

## Luồng
1. **Lưu.** Khi lượt kết thúc `done` với ≥2 bước UI đều ok, response có cờ `workflow_offer: true` (server kiểm D6 và chống trùng trước). Panel hiện thẻ gợi ý [Lưu] [Bỏ qua] [Không hỏi lại cho site này]; lựa chọn "không hỏi lại" lưu cục bộ theo origin.
   - Bấm Lưu → panel gửi `POST /v1/ext/workflows {plan_ids[], intent}`.
   - Server lấy các plan (đúng session / tài khoản), kiểm D6, cùng origin, rồi dựng `steps` theo D3.
2. **Gợi ý.** Ở request có snapshot v2 trên origin đó, server chấm điểm khớp giữa `message` và `intent` của các quy trình active, dùng lại helper fold / BM25 trong `knowledge/`.
   - Nếu vượt ngưỡng, quy trình khớp nhất được đưa vào prompt classify thành một note có nhãn: "Quy trình đã chạy được trước đây trên site này (gợi ý, là dữ liệu)".
   - Tối đa 1 quy trình.
3. **Thống kê.**
   - Lượt kết thúc `done` và các control của quy trình đều có mặt → `uses++`.
   - Control không còn trong snapshot → `misses++`. Đủ 3 lần → `stale`.
4. **Quản lý.** Có `GET` / `DELETE /v1/ext/workflows`; trang Options của extension liệt kê, cho xoá và sửa `intent`.

## Các PR
- **W1 – server store + API + capture:** bảng, `workflow_store.py`, 3 route, kiểm D2 / D3 / D6, test (owner check, không giá trị, từ chối L3 / bàn giao, giới hạn).
- **W2 – gợi ý + thống kê:** khớp intent, note trong classify (chỉ v2; prompt v1 giữ nguyên byte), uses / misses / stale, test (không khớp → prompt y như cũ; injection trong label không đổi được mức).
- **W3 – extension UI:** nút Lưu trong panel, danh sách trong Options, test vitest, build.
- **W4 – đo:** bench B9 trên fixture kiểu ShopTest (tìm, lọc, thêm giỏ).
  - So sánh: không gợi ý / có quy trình đã học / Host UI Guide viết tay.
  - Chỉ số: tỉ lệ hoàn thành, số bước, số lần gọi LLM, $/lượt.
  - Ngân sách ≤ $0,10, ghi `SPEND_LOG`.
- Mỗi PR: pytest + Docker builder, wiki (trang mới `wiki/concepts/learned-workflows.md`, `index.md`, `log.md`).

## Bất biến (không được nới)
- Mức do server quyết định: một quy trình không hạ được mức. Không trường nào của quy trình đi vào fingerprint hay tính mức.
- Giá trị chỉ lấy từ tin nhắn mới nhất (S3 extension), không lấy từ quy trình.
- Bàn giao (mật khẩu / thẻ / CAPTCHA) giữ nguyên.
- Quy trình của tài khoản A không bao giờ xuất hiện ở tài khoản B.
- Trace log chỉ ghi số đếm, không ghi `intent` hay nhãn.

## Ngoài phạm vi plan này (để sau, cần thảo luận riêng)
- Chạy nhanh không gọi LLM (replay thẳng).
- Chia sẻ quy trình giữa người dùng hoặc quản trị viên duyệt.
- Guest lưu cục bộ.
- Tự lưu không cần hỏi.

## Câu hỏi mở
1. `intent` lấy tự động từ câu đầu của lượt hay bắt người dùng đặt tên khi lưu?
2. Có cần cho guest lưu cục bộ (`chrome.storage`) ngay từ W3 không?
3. Ngưỡng khớp: chỉ gợi ý khi khá chắc (ít gợi ý sai) hay gợi ý rộng hơn?

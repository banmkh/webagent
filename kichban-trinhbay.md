# Kịch bản trình bày — Xây dựng framework trợ lý AI đa tác tử nhúng vào website, hỗ trợ hỏi đáp và thực thi hành động có kiểm soát bảo mật (Sitekick)

*10 phút, 10 slide*

> Lời nói cho từng slide của bộ slide
> [Sitekick — Báo cáo đề tài](https://claude.ai/artifact/58Fbj6r6hHjmPUMPJ7YXSa).
> Nội dung slide, số liệu và phụ lục kỹ thuật: xem `kichban-slide-baocao.md`.
>
> **Cách đọc:** mỗi slide gồm *Thời lượng* · *Ý chính* (điều người nghe phải nhớ) · *Thao tác* (chỉ
> vào đâu trên slide) · *Lời nói* · *Chuyển slide*. Tốc độ nói khoảng 150–160 âm tiết/phút. Phần lời
> nói đã được cắt cho vừa thời lượng ghi bên cạnh.

| # | Slide | Thời lượng | Lũy kế |
|---|---|---|---|
| 1 | Tên đề tài | 0:30 | 0:30 |
| 2 | Bài toán và mục tiêu | 0:50 | 1:20 |
| 3 | Công nghệ sử dụng | 0:40 | 2:00 |
| 4 | Kiến trúc tổng thể: toàn cảnh | 1:15 | 3:15 |
| 5 | Giao tiếp với hệ thống khác | 1:20 | 4:35 |
| 6 | Luồng agent: đồ thị LangGraph | 1:10 | 5:45 |
| 7 | Tính năng đã hoàn thành | 1:05 | 6:50 |
| 8 | Số liệu đo được | 0:55 | 7:45 |
| 9 | Khó khăn đang vướng mắc | 1:15 | 9:00 |
| 10 | Hướng phát triển & kết luận | 1:00 | **10:00** |

**Mốc kiểm tra giờ:** hết slide 3 khoảng **2:00** · hết slide 6 khoảng **5:45** · hết slide 9 khoảng
**9:00**. Nếu chậm hơn 30 giây ở một mốc, rút gọn slide kế tiếp theo dòng *"Nếu thiếu giờ"*.

---

## Slide 1 — Tên đề tài (0:30)

**Ý chính:** đọc rõ tên đề tài; Sitekick = một thẻ script, trợ lý vừa *trả lời* vừa *làm việc*, an toàn.

**Thao tác:** đứng giữa, nhìn hội đồng. Không cần chỉ vào slide.

**Lời nói**
> Em chào thầy cô và các anh chị. Em là Đoàn Vũ Thiên Ban. Hôm nay em xin báo cáo
> đề tài **"Xây dựng framework trợ lý AI đa tác tử nhúng vào website, hỗ trợ hỏi đáp và thực thi hành động có kiểm soát bảo mật"**.
> Sản phẩm của đề tài có tên là **Sitekick**.
>
> Chỉ cần gắn một thẻ script, website sẽ có ngay một trợ lý vừa trả lời câu hỏi dựa trên tài liệu của
> chính site đó, vừa thực hiện thao tác thay người dùng, với cơ chế kiểm soát bảo mật ba tầng.

**Chuyển slide:** "Trước hết, em xin nói về bài toán mà đề tài giải quyết."

---

## Slide 2 — Bài toán và mục tiêu (0:50)

**Ý chính:** chatbot hiện nay chỉ biết nói; cho LLM quyền hành động thì nguy hiểm. Mục tiêu số 4 (an
toàn mặc định) là xương sống của cả đề tài.

**Thao tác:** chỉ vào khung tối bên trái khi nói bài toán, sau đó lướt qua 4 thẻ mục tiêu theo thứ tự
1 → 4. Nhấn giọng ở thẻ 4.

**Lời nói**
> Chatbot hiện nay phần lớn chỉ biết trả lời, không làm được việc. Nếu cho LLM quyền gọi API thì phát
> sinh rủi ro: model có thể bịa tham số, thao tác trên dữ liệu của người khác, hay tự ý thanh toán. Bên
> cạnh đó, mỗi website lại phải tự xây trợ lý riêng, vừa tốn kém vừa khó tái sử dụng.
>
> Vì vậy đề tài đặt ra bốn mục tiêu. Một: plug-and-play, nhúng một dòng, tự học tài liệu của site. Hai:
> trả lời có căn cứ, có trích dẫn, và biết từ chối khi không chắc. Ba: thực thi được hành động, kể cả
> chuỗi nhiều bước. Và bốn, quan trọng nhất: **an toàn mặc định**. Mức nhạy cảm do server quyết định,
> LLM không thể hạ cấp.

**Chuyển slide:** "Để làm được điều đó, em sử dụng các công nghệ sau."

---

## Slide 3 — Công nghệ sử dụng (0:40)

**Ý chính:** FastAPI + LangGraph cho agent; LLM thay được bằng cấu hình; Postgres/pgvector cho tri
thức; widget Preact rất nhẹ; Docker với test làm cổng CI.

**Thao tác:** đi theo hàng: hàng trên (backend → LLM → dữ liệu), rồi hàng dưới (widget → bảo mật → hạ tầng).

**Lời nói**
> Phần backend viết bằng Python với FastAPI và LangGraph, agent được mô hình hóa thành một đồ thị trạng
> thái. Lớp LLM là một điểm nối duy nhất, nên có thể chạy OpenRouter hoặc model tự host mà không phải sửa
> code. Tri thức lưu trong PostgreSQL với pgvector.
>
> Widget viết bằng Preact trong Shadow DOM để không ảnh hưởng giao diện của site host. Về bảo mật có JWT
> ngắn hạn, phân quyền theo user và mã OTP cho hành động quan trọng. Toàn bộ chạy trong Docker, và image
> chỉ build được khi toàn bộ test pass.

**Nếu thiếu giờ:** chỉ đọc hàng trên, bỏ hàng dưới.

**Chuyển slide:** "Tiếp theo là kiến trúc tổng thể của hệ thống."

---

## Slide 4 — Kiến trúc tổng thể: toàn cảnh (1:15)

**Ý chính:** ba vùng, trái → giữa → phải. Chỉ co-pilot service là vùng tin cậy. Các số ①–⑥ là kênh
giao tiếp, sẽ giải thích ở slide sau.

**Thao tác:** dùng tay hoặc con trỏ đi theo 3 vùng:
1. **Vùng trái** (khung xanh): Người dùng → Trang web host / widget → Host backend.
2. **Vùng giữa** (khung tối): Lớp API → Lõi agent → 3 hộp bên dưới.
3. **Vùng phải:** LLM → Postgres → Quản trị viên.

**Lời nói**
> Đây là toàn cảnh hệ thống, đọc từ trái sang phải.
>
> *(chỉ vùng trái)* Bên trái là hệ thống của website host. Người dùng mở trang web, trên đó có widget
> Sitekick. Widget xin host backend một token ngắn hạn để chứng minh người dùng là ai. Host backend cũng
> là nơi giữ API nghiệp vụ và trang tài liệu.
>
> *(chỉ vùng giữa)* Ở giữa là co-pilot service, **vùng tin cậy duy nhất**. Mọi request đều đi qua lớp
> API, nơi kiểm tra xác thực và CORS. Lõi agent LangGraph phân loại ý định rồi xử lý. Bên dưới là kho tri
> thức cho phần hỏi đáp, action registry giữ mức nhạy cảm và chống IDOR, và execution adapter thực hiện
> lời gọi thật. Hôm nay adapter gọi qua API, sau này có thể thay bằng tự động hóa giao diện mà không phải
> sửa lõi.
>
> *(chỉ vùng phải)* Bên phải là hạ tầng phụ trợ: LLM thay được bằng cấu hình, Postgres với pgvector lưu
> plan và vector, và quản trị viên dùng API admin để nạp tài liệu.
>
> Một nguyên tắc xuyên suốt: widget và LLM đều **không được tin**. Mọi quyết định rủi ro đều nằm ở vùng
> giữa.

**Chuyển slide:** "Các số từ 1 đến 6 trên sơ đồ là sáu kênh hệ thống giao tiếp với bên ngoài. Em xin đi vào chi tiết."

---

## Slide 5 — Giao tiếp với hệ thống khác (1:20)

**Ý chính:** host chỉ cần làm 3 việc: nhúng script, ký token, mô tả tool. Có 2 chế độ thực thi:
dispatch và host_delegated.

**Thao tác:** đi lần lượt 6 thẻ theo số. Dừng lâu nhất ở thẻ **4**. Kết bằng việc chỉ vào dải tối dưới cùng.

**Lời nói**
> Hệ thống giao tiếp với bên ngoài qua sáu kênh.
>
> **Một**, nhúng vào website: chỉ một thẻ script, không sửa mã nguồn của site. **Hai**, widget gọi
> co-pilot qua REST và SSE theo một hợp đồng cố định; nếu server chưa có streaming thì tự lùi về REST.
> **Ba**, định danh: host ký một JWT sống khoảng năm phút, co-pilot chỉ tin quyền ghi trong token đó.
>
> **Bốn**, thực thi hành động, có hai chế độ. Ở chế độ *dispatch*, co-pilot tự gọi API của host bằng
> token năm phút của chính người dùng. Ở chế độ *host_delegated*, đang dùng cho site demo, co-pilot chỉ
> trả về bản kế hoạch, host tự thực thi rồi gửi kết quả lại. Nhờ vậy một câu lệnh có thể xâu chuỗi nhiều
> bước.
>
> **Năm**, host tự mô tả các tool của mình bằng manifest JSON, hoặc gửi kèm mỗi request danh sách tool
> mà user đó được dùng. **Sáu**, các API quản trị để crawl tài liệu và tùy biến trợ lý.
>
> Riêng hành động L3, mã OTP được trả cho host qua header riêng chứ không nằm trong nội dung phản hồi, và
> host gửi mã đó cho người dùng qua kênh khác.
>
> *(chỉ dải dưới)* Tóm lại, để tích hợp, host chỉ cần ba việc: **nhúng script, ký token, mô tả tool**.

**Nếu thiếu giờ:** bỏ đoạn OTP và đoạn kênh 6.

**Chuyển slide:** "Vậy khi một câu chat đi vào lõi agent, nó được xử lý như thế nào?"

---

## Slide 6 — Luồng agent: đồ thị LangGraph 9 node (1:10)

**Ý chính:** classify rẽ vào 3 làn. Ở làn hành động, **guard** là chốt chặn: L1 chạy ngay, L2/L3 phải
xác nhận. Ở làn câu hỏi, critic có thể bắt sinh lại, và không đủ căn cứ thì từ chối.

**Thao tác:** chỉ cột `classify` bên trái → làn cam (dừng ở `guard` và hai nhánh L1, L2/L3) → làn xanh
(chỉ 2 ghi chú ↺ và ↘) → làn xám → cột `respond` bên phải.

**Lời nói**
> Mỗi câu chat đi qua một đồ thị LangGraph gồm chín node, đọc từ trái sang phải.
>
> *(chỉ classify)* Đầu tiên, classify dùng LLM phân loại ý định và rẽ vào một trong ba làn.
>
> *(chỉ làn cam)* Làn trên là **hành động**. build_plan chọn action và tham số, và chặn mọi định danh mà
> LLM tự đưa vào. Sau đó đến guard, chốt chặn quan trọng nhất: mức nhạy cảm được gắn cứng trên action
> phía server. Mức L1 thì chạy ngay. L2 và L3 thì dừng lại, trả về card xác nhận, L3 còn cần thêm mã OTP.
>
> *(chỉ làn xanh)* Làn giữa là **câu hỏi**: retrieve tìm tài liệu, generate viết câu trả lời có trích
> dẫn, evaluate là critic chấm điểm, và manager quyết định. Điểm thấp mà còn lượt thì quay lại sinh lại.
> Không đủ căn cứ thì hệ thống từ chối trả lời chứ không bịa.
>
> *(chỉ làn xám)* Làn dưới là các trường hợp còn lại: câu không rõ thì hỏi lại, lời chào thì chào lại,
> hỏi năng lực thì liệt kê tool.
>
> *(chỉ respond)* Tất cả đều kết thúc ở respond với một kết quả có trạng thái rõ ràng.

**Nếu hội đồng hỏi "phân loại cụ thể thế nào?":** mở slide ẩn **"Các bước phân loại"** (cuối bộ slide).
Lời nói ở cuối file này.

**Chuyển slide:** "Đó là kiến trúc. Bây giờ em xin trình bày kết quả đã đạt được."

---

## Slide 7 — Tính năng đã hoàn thành (1:05)

**Ý chính:** lõi đã hoàn thiện, và đã chạy thật trên một website host có ba vai trò người dùng.

**Thao tác:** đọc lướt theo cột trái (4 dòng) rồi cột phải (4 dòng). Nhấn vào dải tối dưới cùng.

**Lời nói**
> Về kết quả, phần lõi đã hoàn thiện: agent chín node với bảo mật ba tầng, kho tri thức có crawler chặn
> SSRF và RAG có trích dẫn, và widget nhúng một dòng có streaming, lưu hội thoại riêng theo từng người
> dùng.
>
> Những tính năng nổi bật làm trong giai đoạn gần đây là: chạy **chuỗi nhiều tool** trong một câu lệnh,
> ví dụ "viết giới thiệu cho game rồi tạo game giá mười lăm đô". Card xác nhận cho phép **sửa tham số**
> trước khi duyệt. Hành động L3 dùng **mã OTP thật**. Và câu hỏi "bạn làm được gì" được trả lời tức thì từ
> danh sách tool, không cần gọi LLM.
>
> *(chỉ dải dưới)* Quan trọng nhất, tất cả đã được **tích hợp thật** với website steam-clone, với ba vai
> trò gamer, dev và admin.

**Chuyển slide:** "Kết quả này được đo bằng các số liệu sau."

---

## Slide 8 — Số liệu đo được (0:55)

**Ý chính:** chất lượng có kiểm chứng (28 PR, ~500 test). Độ trễ giảm mạnh sau tối ưu.

**Thao tác:** chỉ 4 con số ở hàng trên, rồi đọc bảng theo cột *Trước → Sau*.

**Lời nói**
> Về quy trình: hai mươi tám pull request đã merge, mỗi PR đều qua khoảng năm trăm test tự động chạy làm
> cổng CI.
>
> Em đã load test một trăm luồng người dùng thật, tám mươi tư luồng đạt. Sau khi tắt chế độ "thinking"
> của model và bật streaming, hành động đơn giản giảm từ hai mươi chín giây xuống bảy giây, hỏi đáp từ
> chín mươi chín giây xuống mười hai giây. Chuỗi nhiều bước, trước đây không chạy hết được, nay hoàn
> thành trong khoảng năm mươi giây. Với model hosted, một lượt phân loại chỉ mất một đến hai giây.

**Nếu dư giờ (khoảng 30 giây):** demo `buy DiRT Rally` → card Verify → lấy mã trong inbox → thực thi.

**Chuyển slide:** "Tuy vậy, vẫn còn những khó khăn em đang gặp."

---

## Slide 9 — Khó khăn đang vướng mắc (1:15)

**Ý chính:** khó khăn chủ yếu đến từ LLM (chậm, không ổn định, phân loại sai) và hạ tầng. Hướng xử lý
chung là cho hệ thống **hỏi lại thay vì đoán**.

**Thao tác:** hàng trên (3 thẻ viền cam) là khó khăn kỹ thuật với LLM; hàng dưới (3 thẻ viền xám) là hạ
tầng và phạm vi. Mỗi thẻ đọc vấn đề rồi đến dòng "→" màu xanh.

**Lời nói**
> Khó khăn lớn nhất là **độ trễ**. Em chạy model tự host qua tunnel, nên ban đầu một câu hỏi mất gần một
> trăm giây. Sau tối ưu đã nhanh hơn nhiều, nhưng vẫn còn mười sáu trên một trăm luồng lỗi. Hướng xử lý
> là thêm retry và stream từ đầu đến cuối.
>
> Thứ hai, **đầu ra LLM không ổn định**: JSON sai định dạng, nội dung rỗng. Em viết parser chịu lỗi, và
> khi không chắc thì hệ thống hỏi lại người dùng chứ không đoán. Thứ ba, model nhỏ đôi khi **phân loại
> sai ý định**; em đang xây bộ câu hỏi chuẩn để đánh giá.
>
> Về hạ tầng, tunnel và key miễn phí không ổn định. Phía website host lại **đổi kiến trúc giữa chừng**,
> nên em phải thiết kế lại hợp đồng tích hợp. Cuối cùng, những thao tác host không có API thì hiện chưa
> làm được. Phần này nằm trong lộ trình tiếp theo.

**Nếu thiếu giờ:** đọc kỹ 3 thẻ hàng trên, hàng dưới gộp thành một câu: "ngoài ra còn hạ tầng LLM chưa
ổn định, hợp đồng tích hợp thay đổi và phạm vi chưa phủ".

**Chuyển slide:** "Từ những khó khăn đó, em đặt ra hướng phát triển như sau."

---

## Slide 10 — Hướng phát triển & kết luận (1:00)

**Ý chính:** lộ trình 3 mức. Câu kết: **LLM chỉ đề xuất, server nắm quyền quyết định.**

**Thao tác:** lướt 3 cột trái → phải. Đọc câu kết luận chậm, nhìn hội đồng.

**Lời nói**
> Trong ngắn hạn, em tập trung đưa chuỗi nhiều bước xuống dưới ba mươi giây, nâng tỉ lệ đạt load test
> lên trên chín mươi lăm phần trăm, và bổ sung rate limit, log có mã tương quan.
>
> Trung hạn là chế độ tự động hóa giao diện cho những thao tác không có API, khả năng hiểu chính trang
> người dùng đang xem, cùng dashboard quản trị và hỗ trợ nhiều site. Dài hạn là hỗ trợ MCP và triển khai
> cho nhiều website thật.
>
> *(chậm lại)* Tóm lại, Sitekick cho thấy một trợ lý AI có thể **làm việc** thay người dùng mà vẫn an
> toàn, vì **LLM chỉ đề xuất, còn server nắm quyền quyết định**.
>
> Em xin cảm ơn thầy cô và các anh chị đã lắng nghe. Em rất mong nhận được câu hỏi và góp ý.

---

## Slide ẩn — Các bước phân loại (chỉ mở khi được hỏi, khoảng 1:00)

**Thao tác:** trong chế độ trình chiếu, nhảy tới slide cuối. Chỉ hàng 5 bước trước, rồi đến 5 thẻ kết quả.

**Lời nói**
> Bên trong bước classify có năm bước. Hai bước đầu là lối tắt, không gọi LLM: nếu cả câu chỉ là lời
> chào thì chào lại; nếu hỏi "bạn làm được gì" thì liệt kê tool từ danh sách của chính người dùng đó. Hai
> trường hợp này trả lời dưới năm mươi mili giây.
>
> Bước ba dựng prompt gồm hồ sơ site, danh sách action, quy tắc JSON. Lịch sử hội thoại được gắn nhãn là
> ngữ cảnh chứ không phải mệnh lệnh, nên không thể dùng để chèn lệnh. Bước bốn gọi LLM với temperature
> bằng không. Bước năm kiểm tra: kết quả sai định dạng hoặc lỗi đều quy về outlier, tức là hỏi lại.
>
> Có năm kết quả: question sang RAG, câu hỏi nối tiếp được viết lại thành câu độc lập; capabilities trả
> danh sách tool; action sang lập plan, nơi role và IDOR được kiểm tra lại; done khi đang chạy chuỗi tool;
> và outlier.

---

## Chuẩn bị trước buổi báo cáo

- [x] Điền họ tên người thực hiện và giảng viên hướng dẫn vào slide 1 (đã có trên slide).
- [ ] Bấm giờ một lượt đọc to cả bài, so với các mốc 2:00 / 5:45 / 9:00.
- [ ] Mở sẵn bộ slide ở chế độ trình chiếu. Kiểm tra font tiếng Việt hiển thị đúng (cần mạng để tải Be Vietnam Pro, hoặc xuất PDF dự phòng).
- [ ] Nếu demo: đăng nhập sẵn `alice_gamer` trên steam-clone, kiểm tra tunnel LLM đang chạy (`/set-llm show`), mở sẵn inbox để lấy mã OTP.
- [ ] Ôn **Phụ lục B — Câu hỏi có thể gặp** trong `kichban-slide-baocao.md` (prompt injection, vì sao không dùng MCP, khác gì chatbot RAG, chi phí LLM).

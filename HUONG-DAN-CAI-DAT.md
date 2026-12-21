# Hướng dẫn cài đặt WebAgent v0.1.0

Gói phát hành có 3 phần. Bạn cần **máy chủ** trước, rồi mới dùng được **extension** hoặc **widget**.

| File | Dùng cho |
|---|---|
| `webagent-source-v0.1.0.tar.gz` | Máy chủ (mục 2) |
| `webagent-extension-v0.1.0.zip` | Extension Chrome cho người dùng cuối (mục 3) |
| `webagent-widget-v0.1.0.zip` | Widget nhúng vào website của bạn (mục 4) |
| `SHA256SUMS` | Kiểm tra file tải về (mục 1) |

---

## 1. Kiểm tra file tải về

Đặt các file cùng một thư mục, rồi chạy:

```sh
sha256sum -c SHA256SUMS
```

Mỗi dòng phải báo `OK`. Có dòng `FAILED` thì tải lại file đó.

---

## 2. Máy chủ

### 2.1 Yêu cầu
- Linux (hoặc WSL2) có **Docker** và **Docker Compose v2** (`docker compose version` chạy được).
- RAM từ 4 GB, ổ trống khoảng 5 GB.
- Một **khóa OpenRouter** (https://openrouter.ai, mục *Keys*). Mọi lệnh gọi LLM đều qua OpenRouter.
- Máy chủ **truy cập được Internet**, kể cả `huggingface.co`, khi khởi động (xem mục 5).
- Cổng **80** và **443** còn trống.
- Muốn người khác dùng qua mạng: một **tên miền** (hoặc địa chỉ IP công khai dạng `1-2-3-4.sslip.io`)
  trỏ về máy, để Caddy tự lấy chứng chỉ HTTPS. Chỉ thử trên một máy thì không cần.

### 2.2 Giải nén và tạo file cấu hình

```sh
tar -xzf webagent-source-v0.1.0.tar.gz
cd webagent-v0.1.0/deploy/aws
bash deploy.sh --init
```

Lệnh `--init` tạo `deploy/aws/.env.prod` (quyền 600) và **tự sinh** các khóa bí mật: mật khẩu
Postgres, `COPILOT_SERVICE_TOKEN`, `COPILOT_VERIFY_PEPPER`, `DEV_VERIFY_CODE`. Sau đó nó dừng với
dòng `OPENROUTER_API_KEY missing in .env.prod`. Đó là bình thường: bạn điền tiếp ở bước sau.

> `.env.prod` chứa toàn bộ bí mật của máy chủ. Không commit, không gửi qua chat.

### 2.3 Điền các giá trị bắt buộc

Mở `deploy/aws/.env.prod` và sửa:

| Biến | Điền gì |
|---|---|
| `OPENROUTER_API_KEY` | Khóa OpenRouter của bạn |
| `SITE_HOST` | Tên miền của máy chủ, **không** có `https://` (ví dụ `webagent.example.com`). Chỉ thử trên một máy: `http://localhost` |
| `COPILOT_EXT_INVITE_CODE` | Mã mời để người dùng tự tạo tài khoản extension, ít nhất 12 ký tự (`openssl rand -hex 12`). Để trống nếu chỉ admin tạo tài khoản |

Các giá trị mặc định khác đã được chọn cho môi trường thật. Những biến hay chỉnh:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `COPILOT_MODEL`, `CLASSIFY_MODEL`, `EVAL_MODEL` | `deepseek/deepseek-v4.1-flash` | Mô hình LLM cho từng vai trò |
| `EMBED_MODEL` | `intfloat/multilingual-e5-small` | Mô hình embedding, hợp với tiếng Việt |
| `COPILOT_EXT_SIGNUP` | `invite` | `off`: chỉ admin tạo tài khoản · `invite`: cần mã mời · `open`: ai cũng đăng ký được |
| `COPILOT_EXT_GUEST_ENABLED` | `true` | Cho dùng thử không cần tài khoản |
| `COPILOT_EXT_QUOTA_GUEST` / `_ACCOUNT` | `20` / `200` | Số tin nhắn mỗi ngày của khách / tài khoản |
| `COPILOT_EXT_GUEST_DAILY_COST_USD` | `0.50` | Tổng chi phí LLM tối đa mỗi ngày cho **tất cả** khách |
| `COPILOT_TRACE` | `content` | Nhật ký thử nghiệm: `off`, `meta`, `content`, `full` (`full` ghi cả nội dung trang; chỉ dùng khi thử nghiệm và phải báo người dùng) |
| `COPILOT_CORS_ORIGINS` | trống | Các website nhúng widget (mục 4) |

Danh sách đầy đủ và giải thích từng biến: `.env.example` ở thư mục gốc.

### 2.4 Thêm tài liệu cho phần hỏi đáp (không bắt buộc)

Trợ lý trả lời câu hỏi chung từ các file `.md` hoặc `.txt` trong `deploy/aws/kb/`:

```sh
mkdir -p kb
cp /đường/dẫn/tài-liệu/*.md kb/
```

Mỗi mục `##` trong file thành một đoạn tra cứu. Thư mục trống thì trợ lý từ chối các câu hỏi
ngoài nội dung trang. Tài liệu chỉ được nạp lúc máy chủ khởi động. Sau khi thêm hay sửa tài liệu
trên máy chủ đang chạy, khởi động lại riêng `copilot` (chạy `bash deploy.sh` lại **không** đủ):

```sh
docker compose -f docker-compose.prod.yml --env-file .env.prod restart copilot
```

> Kiểm duyệt tài liệu trước khi đưa vào: trợ lý có thể thuật lại nội dung độc hại nằm trong đó.

### 2.5 Build và chạy

```sh
bash deploy.sh
```

Lần đầu, bước build mất khoảng **30 phút**, vì Docker chạy toàn bộ bộ test (khoảng 1300 test) trong
lúc build. Image chỉ được tạo khi mọi test đạt. Máy yếu (4 GB RAM) có thể build ở máy khác rồi chép
image sang (`deploy/aws/push_image.sh`), sau đó chạy `NO_BUILD=1 bash deploy.sh`.

Xong, lệnh in ra:

```
healthy: https://<SITE_HOST>/healthz
```

> **Riêng bản v0.1.0, khi thử với `SITE_HOST=http://localhost`:** `deploy.sh` của bản này luôn kiểm tra
> qua `https://`, nên sau 7,5 phút sẽ báo `health check failed` dù máy chủ đã chạy. Kiểm tra bằng
> `curl http://localhost/healthz` (trả `{"status":"ok"}` là được). Lỗi này đã sửa cho bản sau.

Lần khởi động đầu, máy chủ cần thêm 1–4 phút để nạp mô hình và tài liệu. `deploy.sh` tự chờ tối đa
7,5 phút; nếu vẫn chưa sẵn sàng, nó in log của `copilot` và `caddy` để xem lỗi.

### 2.6 Tạo tài khoản quản trị

```sh
docker compose -f docker-compose.prod.yml --env-file .env.prod exec copilot \
  python -m copilot.admin_users set quantri
```

Lệnh in ra **một mật khẩu ngẫu nhiên 24 ký tự**, chỉ một lần. Mở `https://<SITE_HOST>/admin/users`,
đăng nhập bằng `quantri` và mật khẩu đó. Lần đăng nhập đầu, trang **bắt đổi mật khẩu**: 12–128 ký tự,
ít nhất 6 ký tự khác nhau, không giống tên đăng nhập hay mật khẩu phổ biến.

Trang quản trị dùng để tạo tài khoản extension, đặt hạn mức riêng, khóa tài khoản, đặt lại mật khẩu,
đăng xuất thiết bị và xem đánh giá 👍/👎. Trang **không** hiện nội dung hội thoại.

Quên mật khẩu admin: chạy lại đúng lệnh trên, mật khẩu cũ và mọi phiên đăng nhập bị hủy.

### 2.7 Lệnh vận hành

Chạy trong `deploy/aws/`:

```sh
C="docker compose -f docker-compose.prod.yml --env-file .env.prod"
$C ps                      # trạng thái
$C logs -f --tail 100 copilot
$C stop                    # tắt, dữ liệu giữ nguyên
$C up -d                   # bật lại
```

Sao lưu cơ sở dữ liệu (tài khoản, hạn mức, lịch sử, đánh giá):

```sh
$C exec -T db pg_dump -U copilot -d copilot -Fc > webagent-$(date +%F).dump
```

### 2.8 Nâng cấp lên bản sau
1. Sao lưu cơ sở dữ liệu (mục 2.7).
2. Giải nén bản mới ra thư mục khác, chép `deploy/aws/.env.prod` và `deploy/aws/kb/` từ bản cũ sang.
3. Chạy `bash deploy.sh` trong thư mục mới. Dữ liệu nằm trong volume Docker nên vẫn giữ nguyên.

Quay về bản cũ: chạy lại `bash deploy.sh` trong thư mục bản cũ.

---

## 3. Extension Chrome

### 3.1 Cài
1. Cần Chrome 116 trở lên (hoặc Edge, Brave, các trình duyệt nhân Chromium).
2. Giải nén `webagent-extension-v0.1.0.zip` vào **một thư mục cố định** (ví dụ `~/webagent-extension`).
   Chrome đọc trực tiếp thư mục này. Xóa hay chuyển nó đi thì extension ngừng chạy; chuyển sang chỗ
   khác thì extension đổi ID và mất đăng nhập.
3. Mở `chrome://extensions`, bật **Developer mode** (góc trên bên phải).
4. Bấm **Load unpacked** và chọn thư mục vừa giải nén.
5. Bấm biểu tượng mảnh ghép trên thanh công cụ, **ghim** WebAgent.

### 3.2 Trỏ tới máy chủ của bạn
Bản trong gói trỏ sẵn tới máy chủ demo của dự án. Dùng máy chủ của riêng bạn thì:

1. Ở `chrome://extensions`, bấm **Details** của WebAgent → **Extension options**.
2. Ô **WebAgent server**: nhập `https://<SITE_HOST>` (chỉ được dùng `http://` với `localhost` hoặc
   `127.0.0.1`).
3. Bấm **Save**. Chrome hỏi quyền truy cập máy chủ đó, bấm **Allow**. Trang báo `Saved.` là xong.

Đổi máy chủ thì extension tự đăng xuất, vì tài khoản thuộc về từng máy chủ.

### 3.3 Dùng lần đầu
1. Mở một trang web bất kỳ, bấm biểu tượng WebAgent. Side panel mở ra bên phải.
2. Nếu panel hiện **Connect to the WebAgent server**, bấm **Allow** để cấp quyền tới máy chủ.
3. Chọn một trong ba cách:
   - **Sign in**: tài khoản admin tạo cho bạn;
   - **Create account**: tự đăng ký, cần **Invite code** (giá trị `COPILOT_EXT_INVITE_CODE`);
   - **Continue as guest**: dùng thử, 20 tin nhắn mỗi ngày, lịch sử chỉ lưu trên máy.
4. Trên mỗi trang mới, panel hỏi quyền; bấm **Allow on this site** để trợ lý đọc và thao tác trên trang đó.

### 3.4 Trợ lý làm được gì
- Hỏi về **nội dung trang đang mở** ("sản phẩm này giá bao nhiêu?"): trả lời từ chữ trên trang, có dẫn nguồn.
- Nhờ **thao tác** ("thêm vào giỏ", "tìm áo khoác size M"): trợ lý làm từng bước trên trang của bạn.
  - Bước thông thường (mở link, tìm kiếm) chạy ngay.
  - Bước thay đổi dữ liệu (gửi form, thêm giỏ) hiện **thẻ xác nhận**, bạn bấm mới chạy.
  - Bước quan trọng (thanh toán, đổi mật khẩu, xóa tài khoản) yêu cầu gõ mã `000000` để xác nhận.
- Trợ lý **không bao giờ** điền mật khẩu, số thẻ hay mã OTP; các ô đó bạn tự điền.
- Trợ lý **không hoạt động** trên trang ngân hàng, y tế, cơ quan nhà nước, trang đăng nhập và mạng nội bộ.
- Mỗi câu trả lời có 👍/👎; 👎 cho phép chọn lý do và gửi kèm ngữ cảnh trang để nhóm phát triển sửa lỗi.

---

## 4. Widget nhúng vào website

Dành cho chủ website muốn gắn trợ lý vào trang của mình (khác với extension do người dùng tự cài).

### 4.1 Đặt file
Giải nén `webagent-widget-v0.1.0.zip` và đưa `copilot-embed.iife.js` lên website (hoặc CDN).
Hai file còn lại dành cho trang dùng bundler (`import` từ `copilot-widget.js`).

### 4.2 Cho phép website gọi máy chủ
Trong `deploy/aws/.env.prod`, thêm địa chỉ website vào `COPILOT_CORS_ORIGINS` (nhiều địa chỉ cách
nhau bằng dấu phẩy), rồi chạy lại `bash deploy.sh`:

```
COPILOT_CORS_ORIGINS=https://shop.example.com
```

### 4.3 Chèn thẻ script

```html
<script src="https://shop.example.com/copilot-embed.iife.js"
        data-api-base="https://shop.example.com/webagent"
        data-title="Trợ lý"
        data-accent="#16a34a"
        data-position="right"></script>
```

**Quan trọng: không đặt `COPILOT_SERVICE_TOKEN` vào trang.** Máy chủ cài theo mục 2 yêu cầu token
này, mà mọi thứ trong HTML đều lộ cho người xem trang. Cách đúng là cho backend của website làm
**proxy**:
- `data-api-base` trỏ tới một đường dẫn trên chính website (ở ví dụ là `/webagent`);
- backend nhận yêu cầu ở đó, thêm header `Authorization: Bearer <COPILOT_SERVICE_TOKEN>`, rồi chuyển
  tiếp tới `https://<SITE_HOST>`.

Chi tiết các thuộc tính `data-*`, đăng nhập người dùng (`data-user-ref`, `window.Copilot.restore`)
và giao diện: `widget/README.md` trong mã nguồn.

### 4.4 Cho widget thao tác trên trang (không bắt buộc)
Mặc định widget chỉ hỏi đáp và gọi API do website khai báo. Muốn widget bấm, điền form trên trang:
- trong `.env.prod`: `COPILOT_UI_AGENT_ENABLED=true` (đã bật sẵn) và
  `COPILOT_SITE_ORIGIN=https://shop.example.com`;
- trên thẻ script: thêm `data-ui-agent="true"`.

---

## 5. Xử lý sự cố

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| `deploy.sh` dừng ở `OPENROUTER_API_KEY missing` | Chưa điền khóa | Điền vào `.env.prod` (mục 2.3) |
| `health check failed`, log có `Could not download model` | Máy chủ không vào được `huggingface.co` lúc khởi động. Mô hình có sẵn trong image nhưng bản này vẫn cần kết nối khi nạp | Kiểm tra mạng, DNS, tường lửa; chạy lại `bash deploy.sh` |
| `health check failed`, Caddy báo lỗi chứng chỉ | `SITE_HOST` chưa trỏ về máy, hoặc cổng 80/443 bị chặn | Kiểm tra DNS và tường lửa; thử nhanh bằng `SITE_HOST=http://localhost` |
| Panel báo **Connect to the WebAgent server** mãi | Chưa cấp quyền, hoặc sai địa chỉ | Bấm **Allow**; kiểm tra lại ô server trong Options (mục 3.2) |
| Đăng nhập extension lỗi sau khi máy chủ đổi địa chỉ | Token thuộc về máy chủ cũ | Sửa địa chỉ trong Options rồi đăng nhập lại |
| Panel báo trang **không hoạt động** | Trang thuộc nhóm bị chặn (ngân hàng, y tế, đăng nhập…) | Đây là chủ ý, không sửa được |
| Hết lượt dùng | Đã dùng hết hạn mức ngày | Đợi 0 giờ UTC (7 giờ sáng giờ Việt Nam), hoặc admin tăng hạn mức |
| Trợ lý trả lời "chưa có đủ thông tin" cho câu hỏi chung | Thư mục `kb/` thiếu tài liệu, hoặc chưa khởi động lại sau khi thêm | Thêm tài liệu rồi `restart copilot` (mục 2.4) |
| Widget báo lỗi mạng trong Console | Website chưa có trong `COPILOT_CORS_ORIGINS`, hoặc proxy chưa thêm token | Xem mục 4.2 và 4.3 |

Xem log chi tiết: `docker compose -f docker-compose.prod.yml --env-file .env.prod logs --tail 200 copilot`.

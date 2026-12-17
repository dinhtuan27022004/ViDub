# 1031. Gửi thư đặt lại mật khẩu qua SMTP thật

- Trạng thái: chấp nhận (10/12/2026, theo yêu cầu "hoàn thiện chức năng gửi mail khôi phục mật khẩu")
- Thay cho: phần "hộp thư thử cục bộ" của 0213 khi đã cấu hình SMTP (chưa cấu hình thì vẫn như 0213)
- Phạm vi: server/app/core/mail.py, server/app/settings.py, server/app/routers/auth.py, docker-compose.yml,
  .env.example, docs/spec (06, 07)

## Bối cảnh

Quên mật khẩu (F58, UC03) đã chạy đủ: token băm trong auth_tokens, hạn 30 phút, dùng một lần, giới hạn 3 lần mỗi
giờ. Nhưng `send_mail` chỉ ghi file `.eml` vào `{DUB_DATA_DIR}/mail/outbox/` (0213), người dùng thật không nhận
được thư. Liên kết trong thư lấy theo `request.base_url`, sai khi API chạy sau một proxy không giữ Host.

## Quyết định

1. Có `SMTP_HOST` thì gửi thật bằng `smtplib`: `SMTP_SECURITY` là `starttls` (mặc định, cổng 587), `ssl`
   (cổng 465) hoặc `none`; đăng nhập khi có `SMTP_USERNAME` (`SMTP_PASSWORD` là SecretStr); người gửi
   `MAIL_FROM`, Message-ID theo tên miền của `MAIL_FROM`. Không có `SMTP_HOST` thì giữ hộp thư thử như cũ (máy
   dev, test).
2. Gửi trong luồng nền (ThreadPoolExecutor 2 luồng) sau khi transaction commit: request trả 202 ngay, thời gian
   trả lời không lộ email có tài khoản hay không, máy chủ thư chậm không giữ worker của API.
3. Lỗi tạm thời (mất kết nối, hết giờ, mã 4xx) thử lại tối đa `SMTP_MAX_ATTEMPTS` (3) lần, chờ 2 rồi 10 giây.
   Lỗi hẳn (sai mật khẩu 535, địa chỉ bị từ chối 5xx) hoặc hết lượt: ghi thư vào `{DUB_DATA_DIR}/mail/failed/`
   để quản trị gửi tay, log ghi lỗi; log không bao giờ có nội dung thư (có token).
4. `PUBLIC_BASE_URL` (tuỳ chọn) làm gốc của liên kết `/login?reset=<token>`; trống thì theo request như cũ.

## Hệ quả

- Muốn gửi thật phải có tài khoản SMTP. Gmail: `smtp.gmail.com`, 587, starttls, mật khẩu ứng dụng (cần bật xác
  minh 2 bước), `MAIL_FROM` trùng địa chỉ Gmail; giới hạn khoảng 500 thư mỗi ngày, đủ cho demo. Dịch vụ gửi thư
  giao dịch (Brevo, SendGrid, Amazon SES) cần xác thực tên miền (SPF, DKIM) để thư không vào Thư rác.
- Thư đang chờ gửi nằm trong bộ nhớ tiến trình API: tắt bình thường thì tiến trình chờ gửi xong, bị dừng cưỡng
  bức (SIGKILL, mất điện) đúng lúc đó thì thư mất, người dùng bấm gửi lại
  (token mới). Chưa đáng dùng hàng đợi Celery cho vài thư mỗi giờ.
- File trong `mail/failed/` có token còn hiệu lực tới 30 phút; thư mục nằm trong vùng dữ liệu riêng của máy chủ
  như `mail/outbox/`.
- Test: `tests/test_mail.py` gửi qua một máy chủ SMTP nhỏ chạy trong test (đúng giao thức), và giả lập
  STARTTLS, SSL, thử lại, lỗi hẳn.

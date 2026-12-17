# 0213. Endpoint tài khoản người dùng: thứ tự kiểm tra, cookie khi đăng ký, hộp thư thử cục bộ

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/auth.py, server/app/schemas/auth.py, server/app/core/mail.py

## Bối cảnh

Hợp đồng API chốt POST /auth/login, /auth/logout, GET /auth/me, POST /auth/register, POST
/auth/password-reset/request và /confirm. Vài chỗ chưa ghi hoặc tự mâu thuẫn: ví dụ response của /auth/register
ghi `Max-Age=604800` nhưng đoạn mô tả ghi “Cookie tạo khi đăng ký là cookie phiên như remember_me=false”; thứ tự
kiểm tra khi đăng nhập; thư đặt lại mật khẩu gửi đi đâu khi “gửi email thật ra Internet” nằm ngoài phạm vi
(máy demo dùng hộp thư thử cục bộ).

## Quyết định

- Đăng nhập: kiểm khoá tạm (429, theo email và theo IP) → so mật khẩu (email chưa có, tài khoản hệ thống không
  mật khẩu, mật khẩu dài hơn 128 ký tự đều là sai, vẫn băm giả để thời gian như nhau) → sai thì ghi lần sai vào
  Redis và login_attempts, commit, chờ LOGIN_FAIL_DELAY_SEC (1 giây), trả 401 INVALID_CREDENTIALS. Mật khẩu đúng
  mới xét tiếp: status locked → 403 ACCOUNT_LOCKED, role admin → 403 FORBIDDEN (details.reason use_admin_login);
  hai trường hợp này vẫn xoá chuỗi sai liên tiếp (mật khẩu đúng) và ghi login_attempts ok=false. Lần sai thứ 3
  trả 401 và đặt khoá; lần thứ 4 trong 60 giây trả 429 kể cả mật khẩu đúng. Đúng thì băm lại nếu tham số argon2
  cũ, cập nhật last_active_at. Đăng nhập không kiểm Origin (chưa có cookie để bảo vệ).
- Đăng ký: theo đoạn mô tả, cookie phiên không Max-Age (bỏ qua `Max-Age=604800` trong ví dụ). Thứ tự: 400 kiểm
  định dạng (Pydantic) → 429 (đếm mọi lần gọi qua được bước định dạng, 5 lần mỗi giờ mỗi IP) → 422
  WEAK_PASSWORD → 409 EMAIL_TAKEN (so chữ thường; trùng do chạy song song cũng ra 409). 201 kèm
  `Location: /api/v1/auth/me`. email_verified_at để NULL (F57 chưa làm).
- Đặt lại mật khẩu: token `secrets.token_urlsafe(32)`, lưu SHA-256 trong auth_tokens (purpose reset_password,
  30 phút). Yêu cầu mới đánh dấu used_at cho mọi token reset chưa dùng của tài khoản (link cũ hết hiệu lực).
  Chỉ tài khoản role user có mật khẩu mới nhận thư; email lạ, admin, tài khoản hệ thống nhận cùng câu 202, không
  có thư, không có token. Giới hạn 3 lần mỗi giờ theo email đếm cả email lạ. Confirm: token sai, đã dùng hoặc hết
  hạn → 410 (trước khi xét mật khẩu); mật khẩu yếu → 422 và token vẫn dùng được; đúng thì đổi băm, tăng
  session_version, đánh dấu mọi token reset còn lại đã dùng. Không tự mở khoá tài khoản bị khoá.
- Hộp thư thử cục bộ: `app.core.mail.send_mail` ghi mỗi thư thành file `.eml` UTF-8 (ghi nguyên tử) vào
  `{DUB_DATA_DIR}/mail/outbox/`, tên file theo thời điểm nên `ls` ra đúng thứ tự; log chỉ ghi tiêu đề, người nhận,
  tên file (không ghi token). Thư được ghi sau khi transaction commit. Liên kết là
  `{base_url của request}/login?reset=<token>`.
- POST /auth/verify-email và /verify-email/resend (F57, Could) chưa làm.

## Hệ quả

Người chạy demo lấy link đặt lại mật khẩu bằng cách mở file mới nhất trong `data/mail/outbox/` (trong Docker là
`/data/mail/outbox/`). Muốn gửi qua SMTP thật sau này chỉ cần thay thân hàm `send_mail`.

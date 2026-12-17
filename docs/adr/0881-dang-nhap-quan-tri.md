# 0881. Đăng nhập khu quản trị: thứ tự kiểm, đếm lần sai và nhật ký

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/admin/auth.py

## Bối cảnh

Hợp đồng ghi thứ tự “mật khẩu, rồi vai trò, rồi mã”, sai 3 lần liên tiếp (mật khẩu hoặc mã) cùng email thì
tạm dừng 1 phút, cộng 20 lần sai trong 15 phút theo IP, mỗi khu (user, admin) đếm riêng. Không ghi: tài khoản
khoá kiểm ở bước nào, lần “đúng mật khẩu nhưng không phải admin” có đếm là sai không, khi nào chuỗi sai về 0.
Bảng mã lỗi ghi TOTP_REQUIRED (401) là “đúng mật khẩu nhưng chưa gửi mã 6 số”, trong khi mục endpoint ghi thiếu
otp_code là 400 VALIDATION_ERROR và endpoint không có mã nào khác cho tài khoản quản trị chưa cài mã.

## Quyết định

- Thứ tự: giới hạn tần suất (429) → mật khẩu (401 INVALID_CREDENTIALS, chờ 1 giây) → vai trò (403 FORBIDDEN
  not_admin) → trạng thái (403 ACCOUNT_LOCKED) → có totp_secret_enc (401 TOTP_REQUIRED; không giải mã được cũng
  là TOTP_REQUIRED và ghi log để trưởng nhóm đặt lại) → mã (401 TOTP_INVALID, mã đã dùng cũng sai).
- Chỉ sai mật khẩu và sai mã được đếm vào LoginThrottle scope admin; chuỗi sai về 0 khi đăng nhập trọn vẹn
  (không về 0 khi chỉ đúng mật khẩu, để không thử mã vô hạn). Tài khoản user nhập đúng mật khẩu ở khu quản trị
  không bị đếm sai.
- Thiếu otp_code hoặc không đủ 6 chữ số là 400 VALIDATION_ERROR (mục endpoint cụ thể hơn bảng mã lỗi);
  TOTP_REQUIRED dành cho tài khoản quản trị đúng mật khẩu nhưng chưa có mã để so (chưa cài hoặc secret hỏng),
  trang đăng nhập quản trị hiện “Tài khoản này chưa cài mã xác thực”.
- Tài khoản hệ thống không đăng nhập bằng mật khẩu (coi như email không tồn tại).
- Giới hạn theo IP dùng chung LoginThrottle với /auth/login: lần sai ở khu nào cũng cộng vào cùng cửa sổ IP.
- Mọi lần thử ghi login_attempts scope admin; lần thành công ghi admin_audit_log admin.login (actor và
  target_user là chính admin, kèm IP) và cập nhật last_active_at.
- GET /admin/auth/me: expires_at đọc từ cookie admin_session; gọi bằng X-API-Key thì là now + 8 giờ.

## Hệ quả

Đăng nhập khu người dùng sai 3 lần không khoá khu quản trị của cùng email (và ngược lại); giới hạn theo IP dùng
chung.

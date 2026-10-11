# 0204. Chi tiết cookie phiên, X-API-Key, kiểm Origin, TOTP và băm mật khẩu

- Trạng thái: chấp nhận
- Phạm vi: server/app/auth

## Bối cảnh

Hợp đồng chốt hai cookie ký itsdangerous (session: Lax, ghi nhớ 7 ngày; admin_session: 8 giờ, Strict, ví dụ
Path=/api/v1), không có bảng sessions, X-API-Key là tài khoản hệ thống trên cả hai router, request ghi dùng
cookie phải cùng origin, TOTP 6 số bắt buộc cho admin, argon2id khoảng 100–200 ms. Một số chi tiết chưa ghi:
hạn phía server của cookie phiên không ghi nhớ, cách so Origin, chu kỳ TOTP được lệch, cách lưu secret TOTP.
Ngoài ra POST /auth/logout và /admin/auth/logout ghi "cần đăng nhập" nhưng phải trả 204 kể cả khi phiên hết hạn.

## Quyết định

- Nội dung cookie `{"uid", "kind", "sv"}`, salt riêng cho mỗi loại; server từ chối chữ ký cũ hơn 7 ngày (session,
  kể cả cookie phiên không Max-Age) và 8 giờ (admin_session). Mỗi request đọc lại users: session_version lệch
  hoặc locked thì 401. Secure theo COOKIE_SECURE, mặc định tự theo scheme của request.
- admin_session một mình gọi router người dùng: 401. Phiên user gọi router quản trị: 403 FORBIDDEN
  (details.reason admin_required). X-API-Key sai luôn 401 kể cả có cookie hợp lệ; không nhận khoá qua query.
- Hai endpoint đăng xuất dùng dependency `optional_current_user`/`optional_admin` (không 401); test kiểm quyền
  coi đó là hợp lệ cho đúng hai đường dẫn này.
- Origin: request POST, PUT, PATCH, DELETE xác thực bằng cookie phải có Origin (thiếu thì Referer) trùng
  host:port của Host hoặc X-Forwarded-Host, bỏ cổng mặc định; sai thì 403 FORBIDDEN (reason origin_mismatch).
  Request dùng X-API-Key không cần Origin. Vite proxy giữ nguyên Host (ADR 0307).
- last_active_at cập nhật tối đa 5 phút một lần bằng transaction riêng (chờ khoá 200 ms), không với tài khoản hệ
  thống.
- TOTP: secret base32 160 bit, mã hoá Fernet với khoá HKDF từ SECRET_KEY (đổi SECRET_KEY thì phải reset TOTP),
  chấp nhận lệch ±1 chu kỳ 30 giây, mỗi mã chỉ dùng một lần (Redis). Thêm `app.users.totp show|verify` và
  `app.users.reset_totp` (tên trang đăng nhập quản trị nhắc tới). Reset TOTP và đặt lại mật khẩu tăng
  session_version.
- argon2id t=6, m=64 MiB, p=4 (đo khoảng 60 ms trên máy dev 20 nhân, khoảng 100–200 ms trên máy yếu hơn),
  chỉnh được bằng PASSWORD_HASH_*; email chưa có tài khoản vẫn chạy một lần verify giả.
- Script tạo tài khoản đặt email_verified_at = lúc tạo (tài khoản do nhóm tạo coi như đã xác minh).

## Hệ quả

Đổi SECRET_KEY làm mất mọi phiên và mọi secret TOTP (admin chạy reset).

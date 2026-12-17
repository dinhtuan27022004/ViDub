# 0205. Giới hạn tần suất và khoá tạm đăng nhập đều đếm bằng Redis

- Trạng thái: chấp nhận
- Phạm vi: server/app/auth/ratelimit.py, server/app/auth/attempts.py

## Bối cảnh

Hợp đồng API: "tăng bộ đếm Redis theo email (đếm lần sai liên tiếp) và theo IP". Mục Cơ sở dữ liệu lại mô tả
khoá tạm 1 phút dựa trên bảng login_attempts ("cùng email sai 3 lần liên tiếp ở cùng khu"), giới hạn theo IP
dùng Redis.

## Quyết định

- Khoá tạm theo email và giới hạn theo IP đều đếm ở Redis (Hợp đồng API đứng trên Thiết kế hệ thống): đếm lần
  sai liên tiếp theo (khu user|admin, email); lần thứ 3 đặt mốc hết khoá +60 giây; mọi lần thử trong lúc khoá
  trả 429 (kể cả mật khẩu đúng); đăng nhập đúng xoá chuỗi sai; email không có tài khoản đếm như thường.
- Giới hạn khác là cửa sổ trượt (ZSET + Lua, nguyên tử): 20 lần sai/15 phút mỗi IP, đăng ký 5/giờ mỗi IP, đặt lại
  mật khẩu 3/giờ mỗi email, gửi lại thư xác minh 3/giờ, tạo đơn 10/giờ mỗi tài khoản, POST /tts/preview 30/giờ
  mỗi tài khoản. Lần bị chặn không được đếm.
- Bảng login_attempts vẫn ghi mọi lần đăng nhập để lưu vết (`record_login_attempt`), xoá dòng cũ hơn 30 ngày lúc
  API khởi động; không dùng bảng để quyết định khoá.
- Khoá Redis chứa SHA-256 rút gọn của email hoặc IP; giờ lấy từ app.core.timeutil (test dùng đồng hồ giả).

## Hệ quả

Mất dữ liệu Redis thì bộ đếm về 0 (chấp nhận được, Redis bật AOF).

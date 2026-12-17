# 0940. Trang Đăng nhập quản trị và guard của khu quản trị

- Trạng thái: chấp nhận
- Phạm vi: web/src/admin/pages/AdminLoginPage.tsx, web/src/admin/components/Login/*,
  web/src/admin/auth/RequireAdmin.tsx, web/src/api/admin.ts

## Bối cảnh

Prototype AdminLogin.dc.html và Hợp đồng API (POST /api/v1/admin/auth/login, GET /api/v1/admin/auth/me) lệch nhau
ở vài chỗ:

1. Câu dưới nút của prototype ghi “Trình duyệt này sẽ giữ bạn đăng nhập trong 7 ngày”, còn hợp đồng ghi phiên
   quản trị 8 giờ, SameSite=Strict, không có ô ghi nhớ.
2. Prototype báo “Mật khẩu chưa đúng” khi sai mật khẩu; hợp đồng trả 401 INVALID_CREDENTIALS với câu chung “Email
   hoặc mật khẩu chưa đúng” để không lộ email nào có tài khoản.
3. Prototype có khối “Chi tiết kỹ thuật” (đường dẫn API, mã lỗi) ngay trên trang đăng nhập, tức là trước khi
   biết người xem có quyền quản trị hay không.
4. Hợp đồng có thêm 401 TOTP_REQUIRED (admin chưa cài mã) và 403 ACCOUNT_LOCKED mà prototype không vẽ.
5. Guard cũ đưa cả 401 lẫn 403 của GET /admin/auth/me về /admin/login. Nhiệm vụ và hợp đồng phân biệt: 401 (không
   có phiên quản trị) chuyển trang, 403 (có phiên user nhưng không phải admin) là “chưa có quyền”.

## Quyết định

- Câu dưới nút: “Phiên đăng nhập quản trị kéo dài 8 giờ, hết giờ bạn đăng nhập lại.” (theo hợp đồng).
- Sai mật khẩu hiện ở ô Mật khẩu: “Email hoặc mật khẩu chưa đúng. Bạn kiểm tra lại rồi thử lần nữa.” kèm mẹo Caps
  Lock của prototype. TOTP_INVALID hiện ở ô mã. FORBIDDEN (not_admin) hiện ở ô email kèm liên kết “Về trang người
  dùng”. RATE_LIMITED hiện banner “Bạn đợi một chút rồi thử lại nhé” đếm ngược theo Retry-After (mặc định 60 giây),
  khoá nút, xoá ô mã (mã cũ đã hết hạn); hết giờ thì báo “Bạn có thể đăng nhập lại”. Số lần thử còn lại đếm ở
  trình duyệt chỉ để báo trước (“Còn 2 lần thử…”); máy chủ mới là nơi quyết định tạm dừng.
- TOTP_REQUIRED và ACCOUNT_LOCKED hiện banner đỏ bằng lời, hướng dẫn nhờ trưởng nhóm; không hiện mã lỗi.
- Bỏ khối “Chi tiết kỹ thuật” trên trang đăng nhập: chưa đăng nhập thì chưa phải quản trị viên, không lộ đường dẫn
  API hay mã lỗi. Khối này chỉ có sau khi vào khu quản trị (Tổng quan, Người dùng).
- Chip “Hệ thống sẵn sàng” ở cột trái lấy từ GET /api/v1/health (công khai): ok, degraded “Hệ thống đang chậm”,
  down “Hệ thống đang gặp sự cố”; chưa hỏi xong thì ẩn.
- Đã có phiên quản trị (GET /admin/auth/me 200) thì /admin/login chuyển thẳng tới `?next=` (safeNextPath) hoặc
  Tổng quan. Đăng nhập xong ghi luôn response vào cache `qk.admin.me()` rồi chuyển trang, không hỏi lại.
- RequireAdmin: 401 chuyển /admin/login?next=…; 403 hiện khung “Bạn chưa có quyền vào khu quản trị” với hai nút
  “Đăng nhập quản trị” và “Về trang người dùng”.

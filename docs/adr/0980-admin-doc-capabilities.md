# 0980. Phiên quản trị đọc được GET /system/capabilities

- Trạng thái: chấp nhận
- Phạm vi: server/app/auth/deps.py (`user_or_admin`, `UserOrAdmin`), server/app/routers/system.py

## Bối cảnh

Hợp đồng API ghi GET /api/v1/system/capabilities "cần đăng nhập" và server dùng `CurrentUser` (cookie `session`
hoặc X-API-Key). Trang Hệ thống của khu quản trị (/admin/system) cần capabilities để vẽ thanh "Đang dùng X trên N
chỗ" (limits.max_active_jobs) và danh sách "Bộ giọng và công cụ" (adapter nào đã cài). Trình duyệt quản trị chỉ có
cookie `admin_session` nên luôn nhận 401: ADR 0950 phải cho trang tự thu hẹp (không vẽ thanh chỗ, chỉ hiện bộ mặc
định). Chạy thật luồng chính qua giao diện (web/e2e/live/main-flow.spec.ts) thấy đúng lỗi này: mở /admin/system
là có hai request 401 trong log của API.

## Quyết định

- Thêm dependency `user_or_admin` (alias `UserOrAdmin`): nhận như `current_user` (cookie `session`, X-API-Key),
  thêm cookie `admin_session` của tài khoản có role admin. Không có phiên hợp lệ nào thì 401 UNAUTHORIZED;
  `admin_session` của tài khoản không phải admin cũng 401 (không lộ là có phiên).
- Chỉ GET /system/capabilities dùng dependency này: response không chứa dữ liệu riêng của người gọi, và trang quản
  trị không được dùng nó để thao tác trên tài nguyên của người dùng.
- `user_or_admin` nằm trong `USER_AUTH_DEPENDENCIES` để kiểm tra "mọi route có kiểm quyền" vẫn xếp endpoint này
  vào nhóm "cần đăng nhập" như hợp đồng.

## Hệ quả

Trang Hệ thống hiện đủ thanh chỗ trong hàng chờ và danh sách bộ giọng như prototype; nhánh 401 của ADR 0950 vẫn
giữ cho trường hợp phiên quản trị hết hạn. Test: `tests/test_system_worker_status.py::
test_capabilities_readable_with_admin_session`.

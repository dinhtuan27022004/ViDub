# 0304. Hết phiên: chuyển trang đăng nhập kèm `?next=`

- Trạng thái: chấp nhận
- Phạm vi: web/src/api/client.ts, web/src/main.tsx, web/src/shared/routes.ts, guard RequireUser và RequireAdmin

## Bối cảnh

F41, F60, F63: mở trang cần đăng nhập khi chưa có phiên thì sang /login (hoặc /admin/login); tài khoản bị khoá thì
"bị chuyển về /login ở lần gọi kế tiếp". Kế hoạch không nêu cách giữ đường quay lại.

## Quyết định

- Đường quay lại là tham số `next` (`/login?next=%2Fjobs`). `safeNextPath` chỉ nhận đường dẫn tương đối cùng origin,
  đúng khu (khu người dùng không quay về /admin và ngược lại), không quay về trang đăng nhập; sai thì về /home hoặc
  /admin.
- Chỉ 401 có mã `UNAUTHORIZED` mới chuyển trang; 401 của form (`INVALID_CREDENTIALS`, `TOTP_REQUIRED`,
  `TOTP_INVALID`) là lỗi hiển thị trên form. Trang công khai (/, /login, /eval/:setId) không bị chuyển.
- Guard khu quản trị coi 401 và 403 của `GET /api/v1/admin/auth/me` là chưa đăng nhập quản trị.
- Sau khi chuyển trang, toàn bộ cache TanStack Query bị xoá để không lộ dữ liệu của phiên cũ.

## Hệ quả

Trang đăng nhập phải đọc `next` qua `safeNextPath` sau khi đăng nhập thành công.

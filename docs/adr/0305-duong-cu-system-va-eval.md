# 0305. Đường cũ /system và /eval chuyển sang khu quản trị

- Trạng thái: chấp nhận
- Phạm vi: web/src/router.tsx

## Bối cảnh

F64: trang Khảo sát chất lượng và Hệ thống chuyển sang /admin/eval và /admin/system, "đường cũ tự chuyển sang
đường mới"; nghiệm thu chỉ nêu ví dụ "/system tới /admin/system". Đường cũ của trang quản lý khảo sát không được ghi
rõ; trang chấm công khai /eval/:setId giữ nguyên.

## Quyết định

`/system` chuyển sang `/admin/system`; `/eval` (đúng đường này, không có setId) chuyển sang `/admin/eval`.
`/eval/:setId` vẫn là trang chấm công khai.

## Hệ quả

Nếu khu quản trị chưa có phiên, guard tiếp tục chuyển sang /admin/login kèm `next`.

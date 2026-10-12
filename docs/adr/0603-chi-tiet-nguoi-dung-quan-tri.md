# 0603. Trường bổ sung ở chi tiết người dùng của khu quản trị

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/admin.py

## Bối cảnh

Prototype AdminUsers hiện “Tham gia …”, “Hoạt động gần nhất …” và ở Video gần đây có dòng “Đã hoàn 5 credit”,
nhưng ví dụ GET /admin/users/{user_id} chỉ có user {id, display_name, email, role, status, lock} và recent_jobs
{id, title, status, runs, credits_spent, error_code}; mục thứ hai của ví dụ không có runs.

## Quyết định

- `user` thêm `created_at` và `last_active_at` (như GET /admin/users).
- `recent_jobs[]`: `runs` luôn có (bằng jobs.run_no), `error_code` null khi không lỗi, thêm `billing` cùng dạng
  billing của GET /admin/jobs (kind, status, credits, run_no, hold_id) để web hiện “Đã hoàn 5 credit”.
- `lock.locked_by` có thể null (khoá bằng script, không có người khoá).
- `credits.adjusted` gồm adjust, purchase_reversal và expire (có thể âm) để đẳng thức bonus + purchased +
  adjusted − charged − held = balance luôn đúng.

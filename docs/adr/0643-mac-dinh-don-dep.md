# 0643. Giá trị mặc định và kiểm tra của POST /system/cleanup

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/system.py, server/app/core/cleanup.py, server/app/routers/system.py

## Bối cảnh

Hợp đồng API cho ví dụ đủ ba trường và ghi “archive=false (mặc định)”, nhưng không ghi mặc định của
`older_than_days` và `dry_run`; lỗi 400 khi “archive không phải boolean”. Kế hoạch ghi chữ ký
`run_cleanup(older_than_days, dry_run, archive)` nhưng dọn thật phải ghi admin_audit_log (cần người làm và IP).

## Quyết định

- Mặc định an toàn: `older_than_days` 30 (khuyên dùng trên trang Hệ thống), `dry_run` true, `archive` false.
  Body thiếu trường chỉ tính, không xoá.
- `dry_run`, `archive` là StrictBool: chuỗi "true" hay số 1 đều là 400 VALIDATION_ERROR. `older_than_days` từ 1
  đến 3650.
- `run_cleanup(older_than_days, dry_run, archive, *, db, actor_id=None, ip=None) -> CleanupReport`: thêm tham số
  từ khoá cho session và nhật ký; người gọi commit.

## Hệ quả

Script hay test gọi dọn thật phải gửi `"dry_run": false` tường minh.

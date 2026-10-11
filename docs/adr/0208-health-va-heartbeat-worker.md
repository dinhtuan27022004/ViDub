# 0208. Định dạng heartbeat worker và cách /health báo khi Redis hay đĩa lỗi

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/heartbeat.py, server/app/routers/system.py

## Bối cảnh

Kế hoạch: worker ghi `worker:gpu:status` và `worker:cpu:status` mỗi 10 giây với TTL 30 giây; /health trả
checks.gpu_worker, cpu_worker là ok hoặc offline, disk là ok hoặc low; 503 down khi PostgreSQL hoặc Redis lỗi
("checks ghi error"). Chưa ghi nội dung khoá heartbeat, giá trị check của worker khi chính Redis lỗi, và khi
không đo được đĩa.

## Quyết định

- Giá trị khoá heartbeat là JSON có trường bắt buộc `at` (ISO 8601 UTC lúc ghi) và các trường tuỳ chọn (gpu_name,
  memory_total_mb, memory_used_mb, utilization_percent, temperature_c, current_job_id, current_stage,
  current_adapter, dubcore_version, worker_id). Worker online khi khoá còn và `at` không cũ hơn 30 giây;
  `gpu_last_heartbeat` là `at` của worker GPU (null khi khoá đã hết hạn).
- Redis lỗi: database/redis theo kết quả thật, gpu_worker và cpu_worker là "error", status down (503).
- Không đo được chỗ trống DUB_DATA_DIR: disk "error", status degraded (không phải down).
- `worker:gpu:capabilities` là JSON {"at", "adapters"} do worker GPU ghi khi khởi động.
- /health không trả đường dẫn, phiên bản, tên GPU hay job.

## Hệ quả

Trên máy dev không chạy worker, /health trả degraded (gpu_worker, cpu_worker offline) đúng hợp đồng.

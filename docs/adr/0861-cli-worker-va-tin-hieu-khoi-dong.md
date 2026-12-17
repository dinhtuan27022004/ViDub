# 0861. CLI `python -m app.worker`, ngữ cảnh worker và tín hiệu khởi động

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/__main__.py, server/app/worker/signals.py, server/app/worker/runner.py

## Bối cảnh

ADR 0646 chốt lệnh `celery ... worker -Q ...` nhưng máy dev cần một lệnh ngắn, và worker cần biết mình là GPU
hay CPU ở cả tiến trình chính (reconcile, heartbeat) lẫn tiến trình con của pool (runner).

## Quyết định

- `python -m app.worker --queues gpu_interactive,gpu|cpu|cpu,gpu_interactive,gpu [--concurrency N]
  [--pool prefork|solo|threads] [--loglevel] [--hostname]` gọi `celery_app.worker_main` với `-c` 1 (gpu) hoặc 2
  (cpu), `--prefetch-multiplier 1`, `-n gpu@%h|cpu@%h`, `--without-gossip --without-mingle`. Hàng đợi được sắp
  gpu_interactive trước gpu (thứ tự ưu tiên của kombu). Một tiến trình nghe cả ba hàng là worker GPU (máy dev).
- `celeryd_init` (tiến trình chính, trước khi tạo pool) suy loại worker từ `-Q`, ghi `VIDUB_WORKER_KIND` và
  `VIDUB_WORKER_ID` (tên node) vào môi trường để tiến trình con của pool dùng chung, rồi dựng RunnerContext
  (profile DUB_PROFILE, cấu hình DUB_CONFIG). `worker_process_init` bỏ pool kết nối CSDL và client Redis kế thừa
  qua fork. `worker_ready`: reconcile_on_startup, publish_capabilities (worker GPU), HeartbeatThread; lỗi ở bước
  nào chỉ ghi log để worker vẫn nhận việc. `worker_shutting_down` dừng HeartbeatThread.
- Loại worker ghi heartbeat theo việc đang chạy: khâu extract, mix ghi `worker:cpu:status`, khâu khác và task lẻ
  ghi `worker:gpu:status`.
- HeartbeatThread chạy ở tiến trình chính, còn runner chạy ở tiến trình con và cũng ghi heartbeat kèm
  current_job_id/stage/adapter. Để hai bên không ghi đè nhau, HeartbeatThread giữ lại các trường current_* nếu
  bản ghi hiện có còn mới (không quá 1,5 chu kỳ); runner xoá chúng khi khâu xong.
- reconcile_on_startup giao toàn bộ việc đổi trạng thái cho `orchestrator.reconcile` (nơi duy nhất đổi
  jobs.status) và chỉ dựng báo cáo từ trạng thái trước, sau. Task lẻ running lúc worker GPU khởi động bị
  orchestrator đặt failed WORKER_LOST (không đẩy lại như docstring cũ của runner).

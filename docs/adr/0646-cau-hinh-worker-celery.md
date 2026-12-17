# 0646. Cấu hình worker Celery, tên task và cách đẩy task

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/

## Bối cảnh

Kế hoạch chốt ba hàng đợi (cpu, gpu, gpu_interactive), worker GPU `-Q gpu_interactive,gpu` concurrency 1,
prefetch 1, acks_late, `queue_order_strategy priority`; worker CPU concurrency 2. Chưa ghi tên task, cách đẩy,
visibility_timeout của Redis (mặc định 1 giờ: task acks_late chạy lâu hơn sẽ bị giao lại), cách worker biết
mình là GPU hay CPU.

## Quyết định

- Ứng dụng `app.worker.celery_app:celery_app`; task `vidub.run_stage(job_id, stage, attempt)` và
  `vidub.run_single_tasks(job_id | None, task_ids)` (job_id None với preview theo voice_id). Không lưu kết quả task,
  không Celery beat, serializer JSON.
- `task_reject_on_worker_lost=True` cùng acks_late; `visibility_timeout` = 3 × MAX_MEDIA_DURATION_SEC + 600 + 3600
  giây (6000 giây với 600 giây video), lớn hơn timeout khâu dài nhất. Runner vẫn kiểm khâu pending và attempt
  khớp nên task giao lại không chạy hai lần.
- Đẩy task chỉ qua `enqueue_stage(job_id, stage, attempt)` (orchestrator) và `enqueue_single_tasks(job_id,
  task_ids)` (API), gọi sau commit (`run_after_commit`). Hàng đợi chọn tường minh; `task_routes` là lưới an toàn.
- Loại worker suy từ hàng đợi đang nghe (`worker_kind_from_queues`). Tín hiệu worker_ready/worker_shutting_down
  nối ở `app/worker/signals.py` khi runner được triển khai.
- Lệnh: `celery -A app.worker.celery_app worker -Q gpu_interactive,gpu -c 1 -n gpu@%h` và
  `celery -A app.worker.celery_app worker -Q cpu -c 2 -n cpu@%h`.

## Hệ quả

docker-compose thêm worker-cpu và worker-gpu với các lệnh trên.

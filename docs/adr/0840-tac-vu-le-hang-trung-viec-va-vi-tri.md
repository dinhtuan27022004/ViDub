# 0840. Tác vụ lẻ: kiểm GPU, trùng việc, queue_position và eta_hint

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/tasks.py (create_task, ensure_no_pending_tasks, task_queue_position, eta_hint)

## Bối cảnh

Hợp đồng API mô tả retranslate, shorten, synthesize, address_suggest và preview là task lẻ trên hàng
`gpu_interactive`, có `queue_position`, `eta_hint`, 409 TASK_ALREADY_PENDING và 503 GPU_UNAVAILABLE, nhưng không
nói thứ tự kiểm, cách đếm vị trí, cũng không nói dạng `details` khi task gồm nhiều câu. Endpoint retranslate chỉ
ghi “câu đang có task retranslate chưa xong”, còn bảng Mã lỗi thêm “Câu đang có retranslate thì shorten cũng bị
chặn và ngược lại”.

## Quyết định

- Thứ tự kiểm trong `create_task`: heartbeat GPU (`worker:gpu:status` quá 30 giây hoặc Redis lỗi → 503
  GPU_UNAVAILABLE) rồi trùng việc. Router kiểm sở hữu, câu tồn tại, trạng thái job, ma trận và dữ liệu câu
  (404/409/422) trước khi gọi `create_task`.
- Bảng trùng việc theo bảng Mã lỗi: retranslate và shorten chặn lẫn nhau theo câu; synthesize chỉ chặn
  synthesize; address_suggest chặn address_suggest theo job; preview không bị chặn. Task một câu trả
  `details.task_ids`; task theo lô (shorten nhiều câu) trả `details.segment_ids` là các câu trùng.
- `queue_position` (từ 1) là thứ tự của task trong mọi task queued hoặc running (mọi job, mọi người dùng) theo
  `(created_at, id)`; vì worker GPU chạy tuần tự nên con số này phản ánh số việc đứng trước.
- `eta_hint`: task queued mà có khâu hàng `gpu` đang running thì “Đang chờ khâu {stage} của {job_id} xong, sau đó
  nạp model khoảng 30 giây”; còn lại “Đang nạp model, khoảng 30 giây” (address_suggest: “Đang nạp model dịch,
  khoảng 30 giây”); task đã xong hoặc lỗi: null.
- Celery task chỉ gửi sau commit; `task.updated` (queued) phát sau commit; id Celery nhớ ở Redis
  `task:{task_id}:celery` 7 ngày để revoke khi huỷ job (ADR 0623).

## Hệ quả

Response 202 và sự kiện `task.updated` có cùng `queue_position`, `eta_hint`. Rollback không để lại Celery task
mồ côi.

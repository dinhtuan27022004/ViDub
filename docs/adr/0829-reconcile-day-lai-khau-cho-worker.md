# 0829. reconcile đẩy lại khâu hiện tại còn pending khi worker khởi động

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/orchestrator.py (reconcile, _requeue_waiting_stages)

## Bối cảnh

Orchestrator đặt khâu kế của job running thành khâu hiện tại (pending) rồi mới gửi task Celery sau commit.
Gửi lỗi (Redis tạm mất kết nối, tiến trình API chết ngay sau commit) hoặc Redis mất dữ liệu hàng đợi thì không
còn task nào cho khâu đó: job giữ trạng thái running mãi và vì mỗi lúc chỉ một job running, mọi job queued khác
cũng đứng theo. reconcile của Hợp đồng (Thiết kế hệ thống, Trạng thái job) chỉ xét khâu running mất heartbeat.

## Quyết định

- Lúc worker khởi động, trước phần xét heartbeat, reconcile tìm job running có khâu hiện tại còn pending thuộc
  hàng của worker đó và đẩy lại khâu (attempt + 1, celery_task_id mới). Task cũ nếu vẫn còn trong hàng bị runner
  bỏ qua vì attempt lệch, nên đẩy thừa không gây chạy hai lần.
- Khâu GPU khi GPU_MODE=batch giữ nguyên (đang chờ chạy theo lô, không có task Celery).
- Job đã có cancel_requested mà khâu hiện tại chưa chạy thì huỷ luôn như POST cancel với khâu chưa được worker
  nhận (docs/adr/0824).
- job_id đã đẩy lại có trong danh sách reconcile trả về.

## Hệ quả

Job kẹt vì mất task tự chạy tiếp khi worker của hàng đó khởi động lại (docker restart, make up). Trong lúc
worker vẫn chạy thì chưa có cơ chế định kỳ (không dùng Celery beat); worker có thể gọi lại reconcile nếu cần.

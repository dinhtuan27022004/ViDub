# 0825. Thứ tự queue_position

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/orchestrator.py (queue_position, queue_positions)

## Bối cảnh

Hợp đồng ghi "xếp theo created_at ... job đang chạy cũ nhất đứng thứ 1". Job tạo trước có thể quay lại queued
(approve, rerun) trong lúc một job tạo sau đang chạy.

## Quyết định

Job running luôn đứng thứ 1, sau đó các job queued theo created_at rồi id. dispatch_next cũng lấy job queued
có created_at nhỏ nhất.

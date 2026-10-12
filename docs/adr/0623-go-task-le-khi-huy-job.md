# 0623. Task lẻ còn queued khi huỷ job

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/tasks.py (cancel_queued_tasks), server/app/core/orchestrator.py (request_cancel)

## Bối cảnh

Hợp đồng API ghi “Huỷ cũng gỡ các task lẻ còn queued của job”, nhưng tasks.status chỉ có queued, running, done,
failed và GET /tasks/{task_id} phải còn đọc được task.

## Quyết định

Task queued của job bị huỷ chuyển failed với error {"code": "STAGE_FAILED", "message": "Video đã bị huỷ nên việc
này không chạy.", "details": {"reason": "job_cancelled"}}, finished_at là lúc huỷ; Celery task bị revoke sau
commit và task.updated được phát. Task đang running được chạy nốt (kết quả vẫn nhập vì job cancelled vẫn sửa
được).

## Hệ quả

Không thêm trạng thái task mới; web hiện thông điệp của task như mọi task lỗi khác.

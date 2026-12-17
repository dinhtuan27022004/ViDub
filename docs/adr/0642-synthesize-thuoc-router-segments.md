# 0642. POST /jobs/{job_id}/segments/{seg_id}/synthesize nằm ở router segments

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/tts.py, server/app/routers/segments.py

## Bối cảnh

Docstring khung của `app/routers/tts.py` liệt kê endpoint synthesize, còn Hợp đồng API đặt nó trong nhóm
Segments, cùng retranslate và shorten (cùng kiểm job_id, seg_id, trạng thái cho phép sửa câu).

## Quyết định

synthesize khai báo ở `app/routers/segments.py` (nhóm Segments). Router tts chỉ gồm POST /tts/preview,
GET /tasks/{task_id}, GET /tasks/{task_id}/audio. Cả hai dùng `TaskAccepted` và hàm
`app.worker.tasks.enqueue_single_tasks`.

## Hệ quả

Không có route trùng giữa hai file. Audio của synthesize nghe qua GET /jobs/{job_id}/segments/{seg_id}/audio?kind=tts.

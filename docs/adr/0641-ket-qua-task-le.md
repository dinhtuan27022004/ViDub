# 0641. Response 202 của task lẻ và dạng tasks.result theo action

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/tasks.py, server/app/routers/tts.py, task.updated (SSE)

## Bối cảnh

GET /tasks/{task_id} ghi result của address_suggest là `{version, cells, segments_with_addressee}` và của
shorten là `{items: [{segment_id, vi, previous_vi, still_too_long}]}`; mục SSE task.updated ghi address_suggest
done có `{matrix_version, cells, speakers}` và shorten done có `{vi, vi_max_chars}`. Mọi endpoint tạo task
(tts/preview, retranslate, shorten, synthesize) trả 202 cùng dạng `{task_id, status, queue_position}`.

## Quyết định

- `tasks.result` là nguồn duy nhất; GET /tasks và task.updated trả nguyên cùng một object. Dạng theo action lấy
  theo endpoint GET /tasks (mục chi tiết hơn): preview, synthesize `{audio_url, duration, adapter}`; retranslate
  `{vi}`; shorten `{items: [...]}`; address_suggest `{version, cells, segments_with_addressee}`. Các model
  `AudioTaskResult`, `RetranslateTaskResult`, `ShortenTaskResult`, `AddressSuggestTaskResult` mô tả và để worker
  kiểm trước khi ghi. Ma trận đầy đủ đi trong address_matrix.updated (gửi trước task.updated), nên không lặp lại
  trong result.
- `TaskAccepted` (app/schemas/tasks.py) là response 202 chung, router segments và speakers dùng lại.
- `seed` của POST /tts/preview là tuỳ chọn (0 đến 2^31-1); `text` bỏ khoảng trắng đầu cuối rồi mới đo 200 ký tự.

## Hệ quả

Phần SSE (router events) và worker phải ghi result theo dạng trên. Ai cần `vi_max_chars` khi shorten xong thì
đọc lại câu qua segment.updated.

# 0841. Dạng tasks.params theo action

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/tasks.py, server/app/routers/segments.py, server/app/routers/speakers.py, runner
  (ghi `task_params` của job.json)

## Bối cảnh

Bảng `tasks` có cột `params` (JSONB) và `segment_idx`, nhưng kế hoạch không chốt nội dung `params`; runner cần
đọc nó để ghi `task_params` cho `dubcore.run retranslate|shorten|synthesize|address_suggest`.

## Quyết định

- Task một câu ghi `tasks.segment_idx`; task nhiều câu để `segment_idx` NULL và ghi `params["segments"]` là danh
  sách idx đã sắp.
- retranslate `{"hint": null}`; shorten `{"max_chars": {"seg_00031": 46, ...}}` (vi_max_chars tính lúc tạo task
  theo `max_chars_per_second` của job); synthesize `{"seed": <ngẫu nhiên mỗi lần bấm>, "duration_mode": 1|2|3
  (options.tts.duration_mode, mặc định 2), "target_duration": end - start}`; address_suggest `{}`; preview do
  router tts quyết định.
- Task không nhận adapter riêng: retranslate, shorten, address_suggest dùng options.translation.adapter;
  synthesize dùng options.tts.adapter của job.

## Hệ quả

Runner và `GET /tasks/{task_id}` đọc được tham số mà không cần suy lại từ câu đã có thể bị sửa sau khi tạo task.

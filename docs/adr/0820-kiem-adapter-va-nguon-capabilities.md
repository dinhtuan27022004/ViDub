# 0820. Kiểm adapter trong options và nguồn capabilities khi tạo job, rerun, approve

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/job_options.py, routers/jobs.py, core/orchestrator.py

## Bối cảnh

Hợp đồng API trả 422 INVALID_OPTIONS khi tts.adapter hoặc translation.adapter "không có trong
capabilities.adapters hoặc available=false". Capabilities do worker GPU ghi vào Redis
(worker:gpu:capabilities) lúc khởi động; khi worker chưa từng chạy, GET /system/capabilities dựng danh sách
từ registry. Nếu kiểm cả adapter mặc định (điền từ configs/pipeline.yaml) thì máy chưa bật worker GPU sẽ không
nhận nổi video nào, dù job chỉ xếp hàng chờ worker.

## Quyết định

- Nguồn capabilities: Redis worker:gpu:capabilities; không có (hoặc Redis lỗi) thì
  dubcore.core.registry.describe_stage trong venv core với profile DUB_PROFILE (available theo venv đã dựng),
  cache 60 giây.
- Chỉ adapter client gửi tường minh (phần options đã gửi, kể cả options trong job_json của import) mới phải có
  trong capabilities và available=true; adapter mặc định luôn được nhận. duration_mode luôn phải thuộc
  duration_modes của adapter TTS đã chọn khi capabilities biết adapter đó.
- approve kiểm options.tts.adapter của job như adapter gửi tường minh (Hợp đồng: "đã chuyển available=false").
- Adapter không clone (clone=false) thì approve bỏ qua kiểm giọng nhân vật; không biết adapter thì coi như có
  clone.
- options trong form là chuỗi JSON: không phải JSON là 400, sai schema là 422 (details.field là đường dẫn
  trường, ví dụ "source_lang", "tts.duration_mode"); min_speakers lớn hơn max_speakers sau khi gộp là 422
  với field "diarize.min_speakers".

## Hệ quả

Máy dev không cần worker GPU để tạo job; job chờ trong hàng tới khi worker lên.

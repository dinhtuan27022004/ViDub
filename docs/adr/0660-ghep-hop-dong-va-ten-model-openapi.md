# 0660. Ghép hợp đồng của ba nhóm: bảng endpoint, tên model OpenAPI, giọng lưu từ nhân vật

- Trạng thái: chấp nhận
- Phạm vi: server/tests/test_contract_endpoints.py, server/app/schemas/segments.py, server/app/schemas/speakers.py,
  server/app/routers/segments.py, server/app/routers/speakers.py, server/app/routers/admin/users.py,
  web/src/api/openapi.json, web/src/api/schema.d.ts

## Bối cảnh

Ba agent hợp đồng viết schema và router song song (tiền, quản trị; nhóm jobs; giọng, tts, task, khảo sát, hệ
thống, nội bộ). Khi ghép lại có ba chỗ va nhau:

1. `TaskAccepted` có ở cả `app.schemas.segments` (202 của retranslate, shorten, synthesize: task_id, action,
   status, job_id, segment_id, queue_position, eta_hint) và `app.schemas.tasks` (202 của /tts/preview: task_id,
   status, queue_position). Hai dạng đều đúng ví dụ của Hợp đồng API, nhưng FastAPI đổi tên thành
   `app__schemas__segments__TaskAccepted` và `app__schemas__tasks__TaskAccepted`, kiểu TypeScript sinh ra rất khó
   dùng.
2. `SavedVoice` (201 của save-as-voice) chép lại gần nguyên `VoiceOut` của thư viện giọng, chỉ thiếu `is_builtin`.
   Web sẽ có hai kiểu cho cùng một giọng.
3. Hai hàm endpoint cùng tên `list_jobs` (GET /jobs và GET /admin/jobs).

Ngoài ra chưa có test nào khẳng định mọi endpoint của Hợp đồng API thật sự có route.

## Quyết định

- Model 202 của tác vụ lẻ theo câu đổi tên lớp thành `SegmentTaskAccepted`; `TaskAccepted` trong
  `app.schemas.segments` còn là bí danh cho code cũ. `app.schemas.tasks.TaskAccepted` giữ nguyên cho
  /tts/preview. Không gộp hai dạng vì Hợp đồng API ghi hai response khác nhau.
- save-as-voice trả `VoiceOut` (thêm `is_builtin: false` so với ví dụ của spec, đúng như ADR 0640 “mọi response
  giọng dùng một VoiceOut”). `SavedVoice`, `SavedVoiceSource` trong `app.schemas.speakers` là bí danh của
  `VoiceOut`, `VoiceSourceSpeaker`. Nhân vật có relation.gender ngoài male/female thì gender trả null.
- Endpoint GET /admin/jobs đổi tên hàm thành `admin_list_jobs`.
- `tests/test_contract_endpoints.py` đọc thẳng các tiêu đề `##### ▸` của spec (87 endpoint) và hai endpoint
  /internal trong Giao diện nội bộ, rồi khẳng định: mỗi endpoint có đúng một route; không có route ngoài spec;
  quyền khớp nhãn công khai, cần đăng nhập, chỉ quản trị viên (đăng xuất dùng dependency phiên tuỳ chọn); mọi mã
  2xx của mục “Mã trả về” đều được khai báo; tên hàm endpoint và tên model OpenAPI không trùng.
- Lệch có chủ đích duy nhất: POST /auth/verify-email và /auth/verify-email/resend (F57, Could, “chỉ có khi bật
  F57”) chưa có route, theo ADR 0213. Khi làm F57 thì bỏ hai dòng này khỏi `DOCUMENTED_MISSING`; test báo lỗi
  nếu route đã có mà danh sách chưa sửa.

## Hệ quả

Kiểu TypeScript sinh từ OpenAPI có tên gọn (`SegmentTaskAccepted`, `TaskAccepted`, `VoiceOut`). Agent nào thêm
model trùng tên ở module khác, hay thêm route ngoài hợp đồng, sẽ làm test hợp đồng đỏ ngay.

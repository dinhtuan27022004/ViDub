# 0640. Hợp đồng thư viện giọng: một dạng voice cho mọi response, giới hạn tên, phân trang

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/voices.py, server/app/routers/voices.py

## Bối cảnh

Ví dụ của Hợp đồng API cho đối tượng voice khác nhau theo endpoint: GET /voices có `is_builtin` và `ref_text`;
POST /voices không có `is_builtin`; PATCH /voices/{voice_id} không có cả `is_builtin` lẫn `ref_text`. Kế hoạch
không ghi độ dài tối đa của `name`, giá trị `sort` hợp lệ, `page_size` mặc định của GET /voices, cũng không nói
ô `gender` để trống trên form multipart gửi gì.

## Quyết định

- Một model `VoiceOut` cho POST, mỗi mục của GET và PATCH, luôn đủ trường: id, is_builtin, name, gender,
  duration, ref_text, source, consent_note, created_at (trường thừa so với ví dụ không làm frontend hỏng, và
  frontend cập nhật cache bằng cùng một kiểu).
- `source` là union phân biệt theo `type`: `{"type": "upload"}` hoặc `{"type": "speaker", "job_id",
  "speaker_id"}`; `job_id` có thể null nếu job gốc đã bị xoá (giọng vẫn giữ).
- `name`: bỏ khoảng trắng đầu cuối, 1 đến 80 ký tự; `ref_text` tối đa 500 ký tự (theo Hợp đồng), rỗng là null.
- Form tải lên: `gender` và `ref_text` để trống là null; `consent_note` khai báo tuỳ chọn ở mức form để thiếu
  hoặc trống trả 422 CONSENT_REQUIRED (theo Hợp đồng) thay vì 400.
- GET /voices: `page_size` mặc định 20 (quy ước chung), tối đa 200; `sort` thuộc `-created_at` (mặc định),
  `created_at`, `name`, `-name`; `q` tối đa 100 ký tự.

## Hệ quả

Frontend có một kiểu `Voice` duy nhất. Thay đổi giới hạn tên phải sửa `VOICE_NAME_MAX_CHARS`.

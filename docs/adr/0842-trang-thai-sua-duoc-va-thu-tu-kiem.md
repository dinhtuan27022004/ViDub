# 0842. Trạng thái job cho phép sửa và thứ tự kiểm lỗi của trang duyệt

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/review.py (ensure_segments_editable, ensure_speakers_editable), routers segments.py,
  speakers.py, address.py

## Bối cảnh

Hợp đồng API liệt kê 409 JOB_NOT_REVIEWABLE (queued, running, và awaiting_speakers với `details.reason`
translate_pending cho segment), 409 JOB_ARCHIVED, 404 SEGMENT_NOT_FOUND / SPEAKER_NOT_FOUND nhưng không nói lỗi
nào thắng khi nhiều điều kiện cùng đúng, và không nói job failed/cancelled có sửa được không.

## Quyết định

- Sửa câu (PATCH vi, retranslate, shorten, synthesize): job đã qua khâu translate (done hoặc skipped) và ở
  awaiting_review, completed, failed hoặc cancelled. awaiting_speakers hoặc chưa dịch: 409 JOB_NOT_REVIEWABLE
  `details.reason = "translate_pending"`; queued/running: 409 JOB_NOT_REVIEWABLE `details.status`; archived: 409
  JOB_ARCHIVED.
- Sửa nhân vật (PATCH, PUT ref-audio, merge) và PUT ma trận: mọi trạng thái trừ queued/running; thêm
  awaiting_speakers.
- Thứ tự: sở hữu job (404 JOB_NOT_FOUND) → khoá dòng jobs → đối tượng tồn tại (404) → trạng thái (409) → version
  (409 VERSION_CONFLICT) → dữ liệu (422) → GPU (503) → trùng việc (409 TASK_ALREADY_PENDING).
- `seg_id`, `speaker_id` sai dạng ở đường dẫn là 404, không phải 400.
- Thứ tự khoá: dòng jobs (FOR NO KEY UPDATE) trước, rồi segments / job_address_matrix.

## Hệ quả

Kết quả xác định, test được; không deadlock với orchestrator (cũng khoá jobs trước, ADR 0823).

# 0826. Chi tiết rerun: mã lỗi body, ma trận đã duyệt, xoá bản dịch, stale_segments, mất worker

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/jobs.py (rerun_body), server/app/core/orchestrator.py (rerun, reconcile)

## Quyết định

- Body đọc bằng dependency: không phải JSON hoặc trường gốc sai (from_stage lạ, expected_credits âm) là 400
  VALIDATION_ERROR; trường trong options sai là 422 INVALID_OPTIONS với details.field ("options sai schema" của
  Hợp đồng). Body rỗng là mặc định. OpenAPI khai body bằng openapi_extra (schema của RerunRequest nhúng sẵn).
- from_stage translate cần ma trận đã duyệt đúng version hiện tại (approved_version bằng version), vì khâu
  translate từ chối ma trận đã sửa mà chưa duyệt lại; không thì 409 ADDRESS_MATRIX_NOT_APPROVED. Khâu kế là
  translate mà ma trận chưa duyệt thì job dừng ở awaiting_speakers; translate báo
  ADDRESS_MATRIX_NOT_APPROVED thì khâu về pending và job về awaiting_speakers.
- from_stage từ translate trở về trước: xoá vi (và cờ dịch) của câu không giữ (vi_edited khi
  keep_manual_edits=true được giữ) để khâu translate dịch lại; câu đã có giọng thì tts_stale=true.
- stale_segments (from_stage tts): only_stale=false, đổi adapter hoặc mức thời lượng thì mọi câu có lời Việt;
  ngược lại câu chưa có giọng hoặc tts_stale (API không tính được tts_hash nên không xét hash).
- Rerun reset khâu: status pending, progress 0, xoá error, started_at, finished_at, elapsed_sec, metrics.
- reconcile: số lần mất worker của khâu đếm ở job_stages.metrics.worker_lost (rerun xoá); lần đầu đẩy lại,
  lần hai failed WORKER_LOST. Khâu không có heartbeat thì dùng started_at.

## Hệ quả

Web gửi body {} hoặc {from_stage: "tts", only_stale: true} như trước.

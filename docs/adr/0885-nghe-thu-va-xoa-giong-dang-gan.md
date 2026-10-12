# 0885. Nghe thử (POST /tts/preview) và xoá giọng đang gán

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/tts.py, server/app/routers/voices.py, server/app/voices/service.py

## Bối cảnh

Hợp đồng liệt kê lỗi của POST /tts/preview nhưng không nói adapter mặc định có phải kiểm capabilities, giới hạn
30 lần mỗi giờ đếm trước hay sau kiểm quyền, params của task lưu speaker_id dạng nào. DELETE /voices?force=true
không nói câu nào bị đánh dấu tts_stale.

## Quyết định

- Thứ tự: body (400) → đếm giới hạn 30 lần/giờ/tài khoản (429; lần bị 404 vẫn được đếm) → voice_id (404
  VOICE_NOT_FOUND) hoặc job_id (404 JOB_NOT_FOUND) và speaker_id (404 SPEAKER_NOT_FOUND) → adapter (422
  INVALID_OPTIONS, details.field "adapter", details.reason unknown_adapter | adapter_unavailable |
  ref_text_required) → worker GPU (503, qua app.core.tasks.create_task).
- Adapter (kể cả mặc định: options.tts.adapter của job hoặc stages.tts.adapter của configs/pipeline.yaml) luôn
  được kiểm theo cùng nguồn capabilities với POST /jobs (app.core.job_options: worker:gpu:capabilities, không có
  thì registry trong venv core).
- tasks.params của preview: {text, voice_id | speaker_id (dạng API spk_n), seed (null nếu không gửi), adapter}.
- GET /tasks/{task_id}: result chỉ trả khi done; eta_hint lấy từ app.core.tasks.eta_hint khi queued hoặc running.
- DELETE /voices/{id}?force=true: khoá dòng jobs của các nhân vật đang gán (thứ tự khoá jobs trước), job đang
  queued hoặc running thì 409 JOB_NOT_REVIEWABLE; các nhân vật về clone, voice_id NULL; câu đã có giọng của họ
  đặt tts_stale và tăng version (app.core.review.mark_tts_stale); job tăng data_version, job completed đặt
  outputs_stale; speaker.updated (fields voice_mode, voice_id, affected_segments) phát sau commit; file
  /data/voices/{id}.wav xoá sau commit. Thứ tự khoá chi tiết, job lấy giọng làm giọng ban đầu và
  segment.updated của câu vừa stale: docs/adr/0886-xoa-giong-dang-dung.md.

## Hệ quả

Mỗi lần nghe thử bị lỗi quyền vẫn tốn một lượt trong giới hạn giờ, chặn dò ID hàng loạt.

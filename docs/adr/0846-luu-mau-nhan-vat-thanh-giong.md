# 0846. save-as-voice: trạng thái job và lý do lỗi mẫu

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/speakers.py (save_speaker_as_voice)

## Bối cảnh

Bảng Mã lỗi xếp save-as-voice vào JOB_NOT_REVIEWABLE khi job queued hoặc running, còn mục endpoint ghi “Nhận job
ở mọi trạng thái sau diarize” và chỉ liệt kê 409 JOB_ARCHIVED. Endpoint chỉ đọc refs/SPK_n.wav (không sửa job)
nên không xung đột với khâu đang chạy.

## Quyết định

- Theo mục endpoint: nhận mọi trạng thái, kể cả queued/running, miễn nhân vật tồn tại; archived: 409
  JOB_ARCHIVED. Không khoá dòng jobs.
- 422 VOICE_SAMPLE_INVALID với `details.reason`: `missing` (chưa có refs/SPK_n.wav), `unreadable`, `too_short`
  (dưới 5 giây, kèm duration, min_sec). 507 DISK_FULL kiểm trước khi ghi.
- Mẫu chuyển về /data/voices/{voice_id}.wav (cắt tối đa 10 giây); ref_text lấy từ `speakers.ref_text` hoặc từ
  text các câu khi spans trùng trọn câu và mẫu ≤ 10 giây; ghi DB lỗi thì xoá file vừa tạo.

## Hệ quả

Người dùng lưu được giọng trong lúc job đang lồng. Response 201 VoiceOut + Location (ADR 0660).

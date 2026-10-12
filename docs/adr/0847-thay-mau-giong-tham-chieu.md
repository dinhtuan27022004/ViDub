# 0847. PUT ref-audio: kiểm, khoá và lời mẫu

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/speakers.py (put_ref_audio), server/app/core/audio_ops.py

## Bối cảnh

Endpoint nhận ba cách (spans, segment_ids JSON; file multipart), chạy ffmpeg trong tiến trình API (timeout 15
giây), chuẩn hoá về tối đa 10 giây nhưng chấp nhận tổng 3 đến 15 giây. Kế hoạch không nói khoá dòng jobs trong
lúc nhận file và chạy ffmpeg, cũng không nói lời mẫu (ref_text) khi mẫu bị cắt.

## Quyết định

- Kiểm trạng thái sớm (không khoá), nhận file và chạy ffmpeg ra file tạm `refs/.SPK_n.new.wav`, rồi mới khoá dòng
  jobs, kiểm lại trạng thái và `os.replace` vào refs/SPK_n.wav; mọi file tạm bị xoá ở `finally`.
- Span phải nằm trong câu của chính nhân vật (câu liền nhau được nối, dung sai 0,02 giây) và không chồng lời
  người khác. `details.reason`: duration, span_outside_speaker, span_overlaps_other, segment_other_speaker, silent
  (đỉnh ≤ ngưỡng im lặng), unreadable. Content-Type khác JSON/multipart: 415 UNSUPPORTED_MEDIA_TYPE.
- ref_text chỉ ghi khi mỗi span trùng trọn một câu và tổng ≤ 10 giây (không bị cắt); file tải lên: ref_text,
  ref_lang null. ref.source manual (JSON) hoặc upload.
- Nhân vật đang clone/clone_per_line: câu đã có giọng tts.stale=true (affected_segments), job completed thì
  outputs_stale=true; phát speaker.updated (fields ["ref"]) và segment.updated.

## Hệ quả

Không giữ khoá dòng jobs trong lúc chờ upload hay ffmpeg; ghi file nguyên tử.

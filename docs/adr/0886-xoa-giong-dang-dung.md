# 0886. Xoá giọng đang dùng: thứ tự khoá, giọng ban đầu của job và sự kiện của câu

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/voices.py (DELETE /voices/{voice_id}), server/app/voices/service.py
- Bổ sung cho docs/adr/0885-nghe-thu-va-xoa-giong-dang-gan.md

## Bối cảnh

Hợp đồng chỉ nói DELETE /voices xét “nhân vật gán giọng này” (409 VOICE_IN_USE, force=true gỡ giọng, job
queued hoặc running thì 409 JOB_NOT_REVIEWABLE) và phát speaker.updated. Còn ba chỗ hở:

1. options.tts.default_voice của job có thể là một voice_id (Giao diện nội bộ, diarize: “voice_mode là voice
   và voice_id = default_voice”). Xoá giọng khi job chưa qua diarize thì lúc nhập kết quả diarize, dòng speakers
   trỏ tới giọng không còn (khoá ngoại ON DELETE RESTRICT) và job hỏng; chạy lại từ diarize về sau cũng vậy.
2. Khoá ngoại speakers.voice_id chỉ cần FOR KEY SHARE nên khoá FOR NO KEY UPDATE của WritableVoice không chặn
   giao dịch khác gán giọng giữa lúc đọc và lúc xoá: DELETE vấp khoá ngoại (500).
3. Đổi giọng làm câu đã có giọng bị tts.stale và tăng version, nhưng trình sửa phụ đề không được báo, lần PATCH
   sau của câu đó nhận 409 VERSION_CONFLICT.

## Quyết định

- Thứ tự: đọc nơi dùng giọng → force=false mà còn nhân vật trong job của chủ giọng thì 409 VOICE_IN_USE (như
  cũ) → khoá các dòng jobs liên quan theo id (FOR NO KEY UPDATE, jobs trước) → khoá dòng voices FOR UPDATE (từ
  đây không ai gán thêm được giọng này) → đọc lại. Job mới xuất hiện giữa hai lần đọc được khoá bằng NOWAIT
  (không chờ vòng khi đã giữ khoá voices); đang bị giữ thì 409 JOB_NOT_REVIEWABLE.
- “Job dùng giọng đang queued hoặc running” gồm job có nhân vật gán giọng và job lấy giọng làm giọng ban đầu
  mà khâu diarize chưa done hay skipped. Áp cho cả force=false (xoá lúc đó sẽ làm job hỏng); details.job_ids
  như hợp đồng, trang Giọng đọc đã có câu “Một video dùng giọng này đang được xử lý…”.
- Xoá thành công thì options.tts.default_voice của các job lấy giọng này về "clone" và tăng data_version (lần
  chạy lại xuất lại job.json). VOICE_IN_USE chỉ xét job của chính người đó; tham chiếu sai từ job của tài khoản
  khác (không qua kiểm quyền của API) không chặn và không bị nêu tên, nhưng vẫn được gỡ để xoá được dòng voices.
- Gỡ giọng làm như PATCH speaker đổi giọng: mọi câu đã có giọng của nhân vật tts.stale=true, affected_segments là
  số câu đó, job completed có câu như vậy thì outputs_stale=true; mỗi câu vừa chuyển stale có segment.updated
  (fields ["tts"]) sau commit, cùng với speaker.updated.

## Hệ quả

Xoá giọng không còn làm hỏng job đang chờ diarize hay lần chạy lại về sau; POST /jobs và rerun nên kiểm
options.tts.default_voice là giọng có sẵn hoặc của người gọi (việc của router jobs).

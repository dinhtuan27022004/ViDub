# 0827. Tên file tải về, phụ đề song ngữ và thứ tự kiểm khi xoá job

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/outputs.py, server/app/routers/jobs.py (delete_job)

## Quyết định

- Phần đầu tên file là title của job, thay ký tự / \ : * ? " < > | và ký tự điều khiển bằng "_" (tên có dấu
  dùng filename*= của RFC 5987). video `<title>_vi.mp4`, dubbed_audio `<title>_vi.wav` cho lần mix mới nhất,
  bản cũ thêm `_r<run_no>`; vtt `<title>_vi.vtt`, `<title>_source.vtt`, `<title>_song_ngu.vtt` theo subtitle;
  vocals `<title>_vocals.wav`; background `<title>_bgm.wav`; source `<title>.<đuôi>`; thumbnail
  `<title>.jpg`; job_json `<title>.json`.
- video, dubbed_audio, source, job_json là attachment; vtt, vocals, background, thumbnail là inline.
- Phụ đề subtitle=both theo ví dụ của Hợp đồng: dòng câu gốc trước, lời Việt sau. Không có câu nào có chữ ở
  trường cần lấy thì 404 OUTPUT_NOT_FOUND.
- Danh sách outputs chỉ có video, dubbed_audio còn file trên đĩa (bản đã dọn không liệt kê).
- DELETE kiểm SAMPLE_JOB_PROTECTED trước JOB_BUSY và TASK_ALREADY_PENDING, vì job mẫu không bao giờ xoá được
  dù chờ bao lâu. Luồng sự kiện events:{job_id} của job đã xoá được đặt hạn 1 giờ.

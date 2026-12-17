# 0865. Bundle và nhập kết quả theo lô: cách xác định khâu đã chạy

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/batch.py, server/app/routers/internal.py

## Bối cảnh

ADR 0644 chốt hợp đồng HTTP, nhưng chưa nói khâu nào coi là "đã có kết quả" và cách nhập dùng chung logic với
runner.

## Quyết định

- Bundle: job.json xuất bằng jobfile_sync.export_job_json (force, theo khâu GPU chờ đầu tiên để translate có
  ma trận đã duyệt); bản trong zip thêm `paths.voices_dir = "voices"`. Zip dựng ở `/data/jobs/.bundles/` (file
  .part rồi os.replace), gửi bằng FileResponse và xoá sau khi gửi. Job id sai dạng là 404.
- Results: thứ tự kiểm 404 JOB_NOT_FOUND, 409 JOB_BUSY (GPU_MODE khác batch hoặc job không running), 507
  DISK_FULL, 413 FILE_TOO_LARGE (đọc theo khúc, quá MAX_UPLOAD_MB thì dừng), 415 UNSUPPORTED_MEDIA_TYPE (không
  phải zip), 400 VALIDATION_ERROR (tên ngoài job.json, stems/, refs/, tts/; đường dẫn tuyệt đối, `..`, symlink;
  thiếu job.json; job.json sai schema hoặc luật ngữ nghĩa; job_id khác).
- Giải nén vào thư mục tạm `.results-*` trong thư mục job, os.replace từng thư mục stems/, refs/, tts/ và job.json.
- Khâu có kết quả, xét theo thứ tự separate, asr, diarize, translate, tts từ khâu chưa xong đầu tiên: separate có
  stems/vocals.wav và stems/bgm.wav; asr mọi câu có text; diarize có speakers và mọi câu có speaker; translate
  mọi câu có vi; tts mọi câu có tts.audio tồn tại. Mỗi khâu có kết quả được đặt running (worker_id, profile
  "batch") rồi giao `orchestrator.on_stage_finished(ok=True)` như runner (nhập job.json, stage.completed,
  advance_job). Dừng ở khâu đầu tiên không có kết quả hoặc khi job rời running (diarize xong thì chờ xác nhận
  nhân vật). Response: imported_stages, status sau cùng và next_stage (khâu pending đầu tiên, kể cả mix).

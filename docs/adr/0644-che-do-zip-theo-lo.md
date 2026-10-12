# 0644. Hợp đồng HTTP của chế độ zip theo lô (/internal/jobs/{job_id}/bundle và /results)

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/internal.py, server/app/schemas/internal.py, server/app/worker/batch.py

## Bối cảnh

Giao diện nội bộ mô tả nội dung zip nhưng không ghi dạng request của results, response, mã trạng thái, lỗi.

## Quyết định

- Cả hai cần quyền quản trị (`AdminUser`, thường là X-API-Key), áp cho job của mọi người dùng.
- GET bundle: 200 `application/zip`, `Content-Disposition: attachment; filename="{job_id}.zip"`, gồm job.json
  (xuất từ CSDL), audio/, stems/, refs/ và voices/{voice_id}.wav của giọng được gán; không có input/, output/,
  logs/. Lỗi: 404 JOB_NOT_FOUND, 409 JOB_ARCHIVED.
- POST results: multipart, trường `file` là zip chỉ chứa job.json, stems/, refs/, tts/ (không đường dẫn tuyệt
  đối hay ..). 200 `{job_id, imported_stages, status, next_stage}` sau khi nhập và gọi orchestrator.advance_job.
  Lỗi: 400 VALIDATION_ERROR (job.json sai schema, khác job id, đường dẫn lạ), 404 JOB_NOT_FOUND, 409 JOB_BUSY
  (job không running hoặc GPU_MODE khác batch), 413 FILE_TOO_LARGE (quá MAX_UPLOAD_MB), 415
  UNSUPPORTED_MEDIA_TYPE (không phải zip), 507 DISK_FULL.

## Hệ quả

Notebook Colab/Kaggle gửi `curl -H "X-API-Key: ..." -F file=@result.zip .../internal/jobs/{job_id}/results`.

# 1019. Bỏ nhập job từ job.json (F47, POST /jobs/import)

- Trạng thái: chấp nhận (25/11/2026)
- Phạm vi: server (`routers/jobs.py`, `schemas/jobs.py`, `core/jobfile_sync.py`, `core/orchestrator.py`,
  `settings.py`), spec (F47, endpoint, trạng thái job, mã lỗi, quy ước chung, thành phần), nghiệm thu, OpenAPI

## Bối cảnh

F47 cho quản trị viên tạo job từ video kèm một job.json có sẵn: asr là skipped khi mọi câu có text, translate là
skipped khi mọi câu có vi, diarize chỉ cắt lại refs theo nhân vật trong file (ADR 0828). Mục đích ghi trong kế
hoạch là dựng dữ liệu đánh giá. Kế hoạch xếp tính năng này là Could và đã đưa "import" vào thứ tự cắt.

Thực tế khi rà lại:

- Giao diện web không gọi endpoint này; chỉ test của server gọi.
- Việc đánh giá đang làm (bench sync, bench diarize, A/B, xem ghi chú ở ADR 1015–1018) chạy
  `python -m dubcore.run` và `python -m dubcore.bench` trực tiếp trên bản sao thư mục job, không cần qua server
  và CSDL. Muốn giữ lời gốc hoặc bản dịch chuẩn thì sửa job.json của bản sao rồi chạy từ khâu cần chạy.
- Cờ `run.keep_speakers` mà server xuất ra không được khâu diarize của dubcore đọc, nên với diarize thật job
  import vẫn bị gán lại người nói và mất ma trận xưng hô. Lời hứa "giữ nhân vật" chỉ đúng với writer giả trong test.

## Quyết định

1. Bỏ POST /api/v1/jobs/import cùng mã đi kèm: `JOB_IMPORT_MULTIPART`, `parse_import_document`,
   `document_skips`, `seed_job_from_document`, cờ `keep_speakers` trong `jobs.run_params` và khối `run` của
   job.json, nhánh giữ ma trận khi nhập diarize, tham số `skipped_stages` của `create_job_record`, hàm
   `_emit_skipped`, setting `JOB_JSON_MAX_MB`. Spec còn 87 endpoint.
2. Giữ giá trị `skipped` trong enum trạng thái khâu (CSDL, OpenAPI, sự kiện `stage.completed`, web): bỏ cần
   migration và đổi hợp đồng mà không được gì; các chỗ coi `done` hoặc `skipped` là xong vẫn đúng.
3. Giữ GET /jobs/{job_id}/export (F44) để lấy job.json ra chạy ngoài web hoặc làm fixture.

## Hệ quả

- Ít mã đồng bộ DB và job.json hơn; nhập diarize luôn xoá ma trận và kịch bản khi nhân vật được dựng lại.
- Nếu sau này thật sự cần đưa một job chạy ngoài vào web, làm lại theo hướng sao chép thư mục job và nhập job.json
  sau từng khâu bằng `jobfile_sync.import_job_json` như chế độ theo lô (ADR 0865), và cho dubcore đọc cờ giữ
  người nói trước khi hứa điều đó trong hợp đồng.
- Kế hoạch gốc (`docs/Kế hoạch Lồng tiếng Việt.html`) vẫn ghi F47; ADR này là chỗ ghi lệch.

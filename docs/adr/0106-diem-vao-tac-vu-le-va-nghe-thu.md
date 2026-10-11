# 0106. Điểm vào của khâu, tác vụ lẻ và nghe thử; cfg đưa cho khâu

- Trạng thái: chấp nhận
- Phạm vi: dubcore.core.stage_api, dubcore.core.run; module dubcore.audio.*, dubcore.translate, dubcore.tts, dubcore.mix

## Bối cảnh

Kế hoạch chốt hàm khâu `run(job_dir, cfg, progress)` nhưng không ghi hàm nào chạy tác vụ lẻ
(retranslate, shorten, address_suggest, synthesize) và nghe thử (preview), cũng không ghi cách báo kết quả
từng câu ngoài các sự kiện segment_done, segment_failed, task_done.

## Quyết định

- Bảng điểm vào (dubcore.core.stage_api): extract -> dubcore.audio.extract.run, separate ->
  dubcore.audio.separate.run, asr -> dubcore.audio.asr.run, diarize -> dubcore.audio.diarize.run, translate ->
  dubcore.translate.run, tts -> dubcore.tts.run, mix -> dubcore.mix.run.
- Tác vụ lẻ: `dubcore.translate.run_task(task, job_dir, cfg, segment_ids, progress)` cho retranslate, shorten,
  address_suggest (segment_ids rỗng); `dubcore.tts.run_task(task, job_dir, cfg, segment_ids, progress)` cho
  synthesize. segment_ids là danh sách "seg_00012" đã kiểm dạng, bỏ trùng, đã kiểm có trong job.json; tham số
  từng câu ở `cfg["task_params"]`. progress là TaskProgress (gọi như ProgressFn, cộng segment_done,
  segment_failed, task_done, task_failed, metrics). Hàm phụ `stage_api.run_segments()` chạy từng câu, đổi
  lỗi của câu bằng stage_error và báo segment_failed rồi chạy tiếp; OOM dừng cả lô (mã 10).
- Nghe thử: `dubcore.tts.run_preview(task_file, cfg, progress)`, hàm phụ `stage_api.run_items()` báo
  task_done/task_failed theo task_id. dubcore.run chọn preset từ `--preset` hoặc khoá "adapter" của file task.
- Câu lỗi riêng lẻ không làm tiến trình thất bại: thoát 0, dòng done có `summary {done, failed}`. Runner đánh
  dấu task theo segment_done/segment_failed; task không có dòng nào thì nhận lỗi chung của tiến trình.
- cfg đưa cho mọi điểm vào: interface_version, command, stage, profile, device, degrade = oom_level, adapter,
  preset (tên ghi vào seg.tts.adapter và outputs.tts_adapter), job_dir, run (đã điền mặc định), options (đã
  điền mặc định), stages {khâu: khối đã gộp}, stages_default {khâu: khối theo cấu hình máy chủ, cho
  address_suggest/shorten lùi về qwen25_hf khi adapter của job không có generate}, paths, models_dir,
  config_path; thêm task_params và segments với tác vụ lẻ, task_file với nghe thử.
- `DUBCORE_FAKE_OOM=n` giả lập OOM khi oom_level < n (1: chỉ lần đầu, để thử đường chạy lại của runner);
  `DUB_VALIDATE_JOB=1` kiểm job.json theo schema sau khi khâu xong.

## Hệ quả

- Module hoặc hàm chưa có thì STAGE_MODULE_NOT_FOUND -> MODEL_LOAD_FAILED, mã 11 (docs/adr/0103);
  `python -m dubcore.run selfcheck --profile <p>` liệt kê những gì còn thiếu.
- Các nhóm viết khâu export đúng tên hàm trên trong `__init__.py` của gói (hoặc module con cùng tên chứa hàm).

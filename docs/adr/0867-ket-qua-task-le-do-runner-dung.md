# 0867. Runner dựng tasks.result và gom task lẻ

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/runner.py

## Bối cảnh

ADR 0641 chốt dạng tasks.result theo action nhưng dòng tiến độ của dubcore chỉ có segment_done/task_done, không
có lời dịch hay thời lượng của câu.

## Quyết định

- Runner nhận task queued được giao (FOR UPDATE SKIP LOCKED) và gom thêm task queued khác cùng job, cùng action
  (adapter của task theo options của job nên cùng action là cùng adapter; preview theo params.adapter), đặt
  running và phát task.updated running (eta_hint "Đang nạp model, khoảng 30 giây", address_suggest "Đang nạp
  model dịch, khoảng 30 giây").
- task_params: mỗi câu `{task_id, ...params của task}` (bỏ khoá segments, adapter); preview ghi file task
  `{adapter, items: [{task_id, text, ref_audio, ref_text, seed, out}]}` vào `tts/tmp/` của job hoặc
  `/data/voices/tmp/`.
- Sau khi tiến trình con thoát, runner đọc job.json để dựng result: synthesize {audio_url, duration, adapter} từ
  khối tts của câu; retranslate {vi}; shorten {items: [{segment_id, vi, previous_vi, still_too_long}]} với
  previous_vi đọc trước khi chạy, still_too_long theo max_chars của task hoặc vi_max_chars; address_suggest
  {version, cells (số ô có từ gợi ý), segments_with_addressee}; preview {audio_url /api/v1/tasks/{id}/audio,
  duration của task_done, adapter}.
- Task thành công khi có task_done hoặc ít nhất một câu segment_done (task theo lô có thể xong một phần;
  segment_ids gửi orchestrator là các câu đã xong); câu lỗi lấy error của segment_failed; lỗi chung của tiến trình
  (dòng error hoặc mã thoát) gán cho task chưa có dòng riêng. Timeout của task lẻ như khâu (3 lần độ dài video
  cộng 10 phút, không quá timeout_s của khâu gốc; ADR 0869).

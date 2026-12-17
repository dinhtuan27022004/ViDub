# 0175. tts.hash và luật bỏ qua câu khi chạy khâu tts

- Trạng thái: chấp nhận
- Phạm vi: dubcore.tts.hashing, dubcore.tts.stage

## Bối cảnh

Kế hoạch: hash = hash(vi, voice_mode, đường dẫn và mtime file giọng tham chiếu, target_duration, duration_mode,
adapter, checkpoint, seed); câu được sinh khi chưa có tts, tts_stale hoặc hash khác; only_stale=false thì sinh
lại mọi câu; đồng thời chạy lại sau OOM/WORKER_LOST chỉ mất tối đa 10 câu. mtime đổi khi thư mục job đi qua zip
của chế độ bundle Colab; "sinh lại mọi câu" mâu thuẫn với "chạy lại chỉ mất 10 câu" ở lượt đầu (only_stale mặc
định false); synthesize có seed riêng nên lượt tts sau sẽ thay mất bản người dùng vừa chọn.

## Quyết định

- Hash = sha256 (16 ký tự hex) trên JSON có thứ tự của: vi, voice_mode (None với adapter không clone), đường dẫn
  tương đối của file mẫu (refs/..., refs/lines/..., voices/{voice_id}.wav), băm sha1 nội dung file mẫu thay cho
  mtime, target_duration (làm tròn 10 ms), duration_mode của job, adapter = tên preset (cfg.preset), checkpoint
  = các tham số trỏ tới model (ckpt_file, model_dir, cfg_path, vocab_file...; không gồm nfe_step nên
  oom_fallback không làm đổi hash), seed.
- Câu được bỏ qua khi: có tts, tts_stale=false, file tts.audio còn, hash khớp, và (only_stale=true hoặc
  tts.run_no bằng run.run_no của lượt này). Khối tts ghi thêm `run_no`. Vì vậy only_stale=false ở lượt mới sinh
  lại mọi câu, còn chạy lại cùng lượt bỏ qua câu đã xong.
- Hash để so được tính với seed của chính câu (tts.seed) khi câu đã có giọng: bản do synthesize sinh với seed
  khác vẫn được giữ khi chạy khâu tts (cả "Tạo lại video" với only_stale). Câu phải sinh lại thì dùng seed của
  cấu hình.

## Hệ quả

- Đổi options.tts.adapter, duration_mode, checkpoint, giọng thư viện hay mẫu (kể cả mẫu theo câu khi mốc đổi)
  đều làm sinh lại câu liên quan; chép/zip thư mục job không làm sinh lại.

# 0176. Khối seg.tts, nguồn giọng, clone_per_line và nghe thử

- Trạng thái: chấp nhận
- Phạm vi: dubcore.tts.stage, dubcore.tts.refs

## Bối cảnh

Kế hoạch có hai định nghĩa pre_speed (speed × post_stretch) và total_speedup (gồm cả tốc độ ngầm của chiến lược
native), không ghi lời mẫu của giọng thư viện nằm đâu trong job.json, có hai câu trái nhau về clone_per_line với
adapter không clone (mms_tts_vie "bỏ qua voice_mode" và "bị từ chối bằng INVALID_ADAPTER_PARAMS"), và cờ overlap
"tính khi đọc" nên job.json có thể không có.

## Quyết định

- seg.tts gồm audio, adapter (preset), duration (speech_span, 2 chữ số), target_duration, duration_mode,
  strategy, control, pre_speed, speed, total_speedup, stretch, fit_error, overflow_sec, attempts, seed, hash,
  too_long, run_no, meta (khoá còn lại của adapter/DurationController), ref (clone_per_line), duration_factor
  (synthesize mức 1). `pre_speed = total_speedup` (mọi phần tăng tốc đã dùng ở khâu tts) để mix tính
  `speed = min(max_atempo, max_total_speedup / pre_speed, max(1, duration / target))` mà không vượt 1,3;
  speed làm tròn xuống 4 chữ số; `overflow_sec = max(0, duration / speed - target)`. flags.too_long = vi dài hơn
  vi_max_chars hoặc tts.too_long.
- File tts/{idx}.wav luôn được đưa về WAV mono 24 kHz (ensure_wav_format) sau DurationController; văn bản qua
  normalize_vi trước khi vào adapter.
- Giọng thư viện (voice_mode voice): {voices_dir}/{voice_id}.wav; lời mẫu ở `speakers[].voice_ref_text` (và
  `voice_ref_lang`, không có thì đoán theo chữ) do runner xuất từ voices.ref_text. Thiếu voice_id thì TTS_FAILED
  adapter_code VOICE_MISSING; thiếu file VOICE_NOT_FOUND; thiếu refs/SPK_n.wav REF_AUDIO_MISSING (kèm segment_id).
- Adapter clone=false bỏ qua mẫu và chế độ clone/voice; riêng nhân vật clone_per_line với adapter không có
  capabilities.clone_per_line thì từ chối bằng AdapterError INVALID_ADAPTER_PARAMS trước khi nạp model (đúng
  mục Kiểm thử chung).
- line_ref: dùng flags.overlap nếu job.json có, không thì tự tính câu chồng thời gian; max_sec bị chặn thêm bởi
  capabilities.max_ref_seconds; ngưỡng đổi được bằng khối tuỳ chọn `stages.tts.line_ref {min_sec, max_sec,
  min_snr_db}`; refs/lines/{idx}.json ghi mốc đã cắt và SNR để dùng lại file khi mốc không đổi. SNR ước lượng
  bằng phân vị 90/10 năng lượng khung 25 ms.
- Nghe thử: out và ref_audio phải là đường dẫn tuyệt đối dưới paths.data_dir/jobs_dir/voices_dir (INVALID_PATH),
  out đuôi .wav; ref_lang lấy ở mục hoặc đoán theo ref_text; task_done kèm duration, out, adapter.

## Hệ quả

- Runner xuất `voice_ref_text` cho nhân vật voice; mix nên đọc tts.pre_speed (bằng total_speedup).

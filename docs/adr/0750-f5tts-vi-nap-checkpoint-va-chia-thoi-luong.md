# 0750. f5tts_vi: nạp checkpoint, chia thời lượng theo đoạn, ước lượng âm tiết, mẫu giọng nhỏ

- Trạng thái: chấp nhận (12/10/2026)
- Phạm vi: dubcore/dubcore/adapters/tts/f5tts_vi.py, dubcore/tests/test_adapter_f5tts.py,
  configs/pipeline.yaml (presets.tts.f5tts_vi)

## Bối cảnh

Adapter mẫu F5-TTS trong code khung (docs/spec/03-…--05) gọi thẳng `load_model` và `infer_process` của
f5-tts 1.1.22. Đọc lại mã trong venv f5tts và chạy thật với checkpoint hynt/F5-TTS-Vietnamese-ViVoice cho thấy:

1. `model_last.pt` của hynt nặng 5,4 GB vì chứa cả `model_state_dict` và trạng thái optimizer; `load_model` →
   `load_checkpoint` đọc cả file bằng `torch.load(map_location=device)`, nên trên GPU 12 GB đang chia sẻ dễ OOM
   ngay lúc nạp, trên CPU tốn hơn 5 GB RAM. Phần dùng để suy luận chỉ là `ema_model_state_dict` (khoảng 1,35 GB fp32).
2. `infer_process` chia câu dài thành nhiều đoạn rồi sinh các đoạn SONG SONG trong `ThreadPoolExecutor`: cùng một
   seed không cho cùng kết quả với câu nhiều đoạn (thứ tự rút số ngẫu nhiên giữa các luồng không cố định).
3. Khi không đặt `fix_duration`, F5 ước lượng độ dài câu sinh theo tỉ lệ byte của `ref_text` / giây mẫu. Mẫu là
   lời gốc tiếng Anh hoặc tiếng Trung còn câu sinh là tiếng Việt có dấu (một âm tiết 2–7 byte UTF-8), nên ước lượng
   lệch nhiều (chữ Hán 3 byte/âm tiết, chữ Việt có dấu nhiều byte). Đoạn dưới 10 byte còn bị ép speed 0,3.
4. `preprocess_ref_audio_text` cắt lặng bằng ngưỡng tuyệt đối (-50/-42 dBFS). Mẫu giọng quá nhỏ (đỉnh dưới
   -20 dBFS, gặp ở stem lời thoại sau tách nhạc) bị coi là lặng hết; F5 sinh ra NaN.
5. `preprocess_ref_audio_text` giữ wav tạm trong cache toàn cục ở TMPDIR, không tự xoá.

## Quyết định

- Nạp: dựng `CFM` đúng như `load_model` (cấu hình `configs/<model_cfg>.yaml` của gói, tokenizer "custom" từ
  `vocab_file`), rồi đọc riêng `ema_model_state_dict` bằng `torch.load(map_location="cpu", weights_only=True,
  mmap=True)`; bỏ khoá `initted`, `step`, hai khoá mel_spec cũ như F5. GPU compute capability >= 7 thì fp16 như
  F5. Vocoder vocos nạp cục bộ (`load_vocoder(is_local=True)`). `vocoder_name` chỉ nhận `vocos` (bigvgan cần mã
  third_party không có trong wheel).
- Sinh: adapter tự chia đoạn bằng đúng công thức của `infer_process` (`max_chars = byte(ref_text) / ref_sec ×
  (22 - ref_sec) × speed`, `chunk_text`), rồi gọi `infer_batch_process` TUẦN TỰ từng đoạn và nối cross-fade giống
  hệt F5. Cùng seed cho cùng kết quả (`seed_deterministic=True`).
- TOTAL_DURATION: số khung đích `round((target × 24000 + cross_fade × (n-1)) / 256)` chia cho các đoạn theo số
  byte (phần dư lớn nhất), mỗi đoạn đặt `fix_duration = (khung mẫu + khung đoạn + 0,5) / 93,75` để
  `int(fix × 93,75)` trừ khung mẫu ra đúng số khung muốn. Kết quả dài đúng đích tới một khung (10,7 ms).
- Không đặt thời lượng (NONE, SPEED): tham số mới `duration_estimate` = `syllables` (mặc định) đặt
  `fix_duration` theo `estimate_speech_seconds(đoạn, sec_per_syllable) / speed` cho mọi đoạn; `f5` giữ đúng cách
  của F5 như code khung (chỉ đoạn dưới 10 byte mới tự đặt). Với NONE và SPEED, lặng đầu và cuối dài hơn 0,2 s bị
  cắt; TOTAL_DURATION giữ nguyên độ dài đã đặt.
- Đoạn sinh ngắn: đo thật (CPU, nfe 8 và 32, mẫu vi và en) cho thấy F5 dồn tiếng về cuối khung, nửa đầu khung
  ngắn là lặng: "ừ." khung 1,0 s có tiếng ở 0,5–0,94 s, khung 1,6 s ở 0,76–1,58 s, khung 0,3–0,5 s ra file lặng
  hẳn (cả "vâng.", "đi thôi."; câu 10 âm tiết khung 1,8 s thì tiếng bắt đầu ngay 0,05 s). Vì vậy đoạn có khung
  sinh dưới 1 s (`SHORT_GEN_S`) được nới thêm 0,6 s (`SHORT_LEAD_S`), sinh xong cắt phần lặng đầu (giữ 40 ms trước
  tiếng). Với TOTAL_DURATION, kết quả được đưa lại về đúng số mẫu đích (lấy phần có tiếng, đệm lặng cuối); phần có
  tiếng dài hơn đích quá 30 ms thì giữ nguyên để khâu tts đo và xử lý phần tràn. `meta.short_lead_chunks`,
  `meta.lead_cut_s` ghi số đoạn được nới và số giây lặng đã cắt.
- Mẫu giọng có đỉnh dưới -20 dBFS được khuếch đại lên khoảng -3 dBFS vào file tạm trước khi đưa cho F5 (F5 tự đưa
  độ to câu sinh về RMS của mẫu, khâu mix chuẩn hoá độ to sau); `meta.ref_gain_db` ghi số dB đã cộng. Mẫu sau khi
  cắt lặng ngắn hơn 1 s hoặc lặng hẳn thì TTS_FAILED; đầu ra NaN/Inf thì TTS_FAILED; đầu ra lặng thì EMPTY_AUDIO.
- `unload()` xoá file tạm khuếch đại và wav tạm trong cache của F5.
- `device` nhận `auto` (mặc định: cuda nếu có, không thì cpu), `cuda`, `cuda:N`, `cpu`; giá trị khác báo
  INVALID_ADAPTER_PARAMS ngay khi tạo adapter, `cuda` mà không có CUDA thì MODEL_LOAD_FAILED lúc nạp. `device: cpu`
  thì capabilities khai `needs_gpu=false`, `vram_gb=0` (như nllb200, mms_tts_vie); `auto` khai như GPU vì máy GPU
  là nơi chạy chính. Tham số tuỳ chọn `cpu_threads` (≥ 1) giới hạn số luồng torch khi chạy CPU, giống docs/adr/0724.
  Tham số số không đổi được kiểu (ví dụ `nfe_step: "nhieu"`) cũng báo INVALID_ADAPTER_PARAMS, không để ValueError
  trần lọt ra.
- speed ngoài (0,7; 1,5) báo TTS_FAILED (adapter không bị gọi ngoài khoảng vì DurationController kẹp theo
  `speed_range`). `ref_oov_ratio` trên 5 % ghi cảnh báo vào log.
- Giữ các điểm của code khung: REF_TEXT_REQUIRED khi thiếu ref_text (không để F5 tự gọi Whisper), chuẩn hoá chung
  cho ref_text và câu sinh (NFC, normalize_vi chỉ cho tiếng Việt, chữ thường), `oom_fallback` hạ `nfe_step` 16.

## Hệ quả

- Adapter phụ thuộc nội bộ `infer_batch_process`, `chunk_text`, `get_tokenizer`, các hằng `n_mel_channels`,
  `hop_length`... của f5-tts 1.1.22; đổi phiên bản phải chạy lại `test_real_f5_controls` và bộ kiểm thử chung.
- Số đo thật: xem mục "Số đo" bên dưới.

## Số đo

Đo ngày 12/10/2026 trên RTX 5070 Ti (GPU dùng chung, chạy dưới `.cache/heavy.lock` và `.cache/gpu.lock`),
preset `f5tts_vi` của configs/pipeline.yaml (nfe_step 32, fp16):

- Bộ kiểm thử chung trong venv f5tts (`--adapter tts.f5tts_vi`, profile gpu12): 88 passed, 21 deselected.
  Nạp 7,8 s, nạp lại 0 s; đỉnh VRAM NVML 1020 MB, torch reserved 778 MB (khai báo 4,0 GB, giữ nguyên làm biên).
- `test_real_f5_controls` (GPU): TOTAL_DURATION 3,0 ± 0,05 s, SPEED 1,25 ngắn hơn ≥ 12 %, "ừ." dưới 1 s, cùng seed
  cùng kết quả: đạt.
- Chạy trọn pipeline thật (`scripts/run_full.py --profile gpu12 --translate xah --tts f5tts_vi`, mức thời lượng 2,
  mẫu giọng là lời gốc của nhân vật), chấm CER bằng PhoWhisper-small (CPU) trên từng file câu:

| Clip | Số câu | Khâu tts (gồm nạp) | CER | Sai số thời lượng tương đối so với khe (trị tuyệt đối, trung bình) | Tràn khe |
|---|---|---|---|---|---|
| clip_30s_en (mẫu tiếng Anh) | 6 | 55,4 s | 7,2 % | 0,29 (đều ngắn hơn khe) | 0 |
| clip_30s_zh (mẫu tiếng Trung) | 9 | 20,6 s | 2,7 % | 0,30 (đều ngắn hơn khe) | 0 |

  Lỗi CER còn lại chủ yếu ở tên riêng tiếng Anh (Aerosmith, Springboks). Mức 2 đặt đích bằng ước lượng tự nhiên
  (`sec_per_syllable` 0,22) khi vừa khe nên câu ngắn hơn khe, không câu nào phải tăng tốc.
- Rủi ro đo được: khi `ref_text` không khớp lời trong mẫu (thử với job có ASR giả của profile dev), F5 bỏ mất phần
  đầu câu sinh (CER 71 % trên clip zh). Adapter không tự phát hiện được; chất lượng phụ thuộc ASR và khâu cắt mẫu.

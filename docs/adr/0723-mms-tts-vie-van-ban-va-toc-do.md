# 0723. mms_tts_vie: chuẩn bị văn bản, tách cụm ở dấu câu, speaking_rate chính xác

- Trạng thái: chấp nhận (11/10/2026)
- Phạm vi: dubcore/dubcore/adapters/tts/mms_tts_vie.py, configs/pipeline.yaml (presets.tts.mms_tts_vie,
  profiles.cpu_debug.stages.tts)

## Bối cảnh

- Vocab của facebook/mms-tts-vie chỉ có chữ thường tiếng Việt, dấu cách, `'`, `-`, `–`, `_`, `2`: không có dấu câu
  và không có f, j, w, z. VitsTokenizer (normalize=True) bỏ mọi ký tự ngoài vocab, nên câu mất chỗ ngắt và tên
  nước ngoài mất chữ.
- transformers 4.57.6: `VitsModel.forward` không nhận speaking_rate, đọc thuộc tính `model.speaking_rate`; số khung
  mỗi ký hiệu là `ceil(exp(log_duration) / speaking_rate)`. Phần lớn ký hiệu (cả "blank" chèn giữa các chữ) chỉ dài
  1–3 khung nên làm tròn lên từng ký hiệu làm speaking_rate 1,25 chỉ rút câu 11 % (đo: 60 416 -> 52 224 mẫu), không
  đạt 1/1,25 = 20 % mà DurationController (regenerate, mức 1) giả định.
- pad_token của checkpoint là chữ "ụ" (chỉ số 0, cũng là blank), nên model đọc "ụ" như khoảng trống.

## Quyết định

- Văn bản: normalize_vi (dùng chung toàn hệ thống), NFC, chữ thường; f -> ph, j -> gi, w -> u, z -> d; tách cụm ở
  dấu câu `, ; : . ! ? … ( ) [ ] " “ ” « » /`; mỗi cụm chỉ giữ ký tự trong vocab. Mỗi cụm sinh riêng (seed + số thứ
  tự cụm), cắt lặng hai đầu (giữ 40 ms), nối bằng `pause_s` (0,15 s, bằng pause_s của estimate_speech_seconds) chia
  cho speed. Không còn chữ đọc được thì EMPTY_AUDIO.
- Tốc độ: forward hook trên `duration_predictor` đổi log_duration để số khung mỗi ký hiệu bằng hiệu của
  `round(cumsum(ceil(exp(log_duration))) / speaking_rate)` (làm tròn tích luỹ). Tốc độ 1,0 không đổi gì (giống hệt
  model gốc); tốc độ khác cho tổng số khung đúng tỉ lệ (đo: 1,25 -> 1,249; 0,8 -> 0,800; 1,5 -> 1,503; 0,7 -> 0,700).
- Truyền tốc độ theo kế hoạch: `load()` đọc chữ ký `VitsModel.forward`; bản có tham số `speaking_rate`
  (transformers main) thì truyền thẳng vào forward, bản 4.57.6 của venv llm không có nên chỉ đặt thuộc tính
  `model.speaking_rate`. Thuộc tính luôn được đặt (hook ở trên đọc nó) và trả về 1,0 sau mỗi câu.
- speed_range (0,7; 1,5); speed ngoài khoảng báo INVALID_DURATION_FACTOR. Control TOTAL_DURATION, TOKENS báo
  DURATION_CONTROL_UNSUPPORTED. Mẫu giọng bị bỏ qua (meta.ref_ignored).
- Giữ nguyên chữ "ụ" (không có cách đọc thay thế trong vocab); ghi là giới hạn của checkpoint.
- device: auto | cuda | cpu. Preset `mms_tts_vie` để auto (kế hoạch ghi cuda): job chọn `options.tts.adapter =
  mms_tts_vie` thì registry lấy khối preset chứ không lấy khối tts của profile, nên với cuda cứng job cpu_debug trên
  máy không GPU (hoặc chạy với CUDA_VISIBLE_DEVICES rỗng) báo MODEL_LOAD_FAILED ở khâu tts (gặp khi chạy thật).
  auto vẫn dùng GPU khi có. cpu_debug để cpu. needs_gpu False, vram_gb 0,5 khi không ép CPU (ước tính).

## Hệ quả

- Hook là can thiệp vào nội bộ VitsModel của transformers 4.57.6; đổi bản transformers phải chạy lại test model
  `test_real_mms_speed_and_seed` (kiểm tỉ lệ 1/1,25 và 1/0,8 trong 3 %).

## Số đo (12/10/2026, CPU, profile cpu_debug, `cpu_threads: 4`)

Khâu tts chạy thật bằng `dubcore.run` trên bản dịch nllb200 của `clip_30s_en.mp4` và `clip_30s_zh.mp4`
(6 câu mỗi clip, duration_mode 2, chiến lược regenerate), chấm lại bằng PhoWhisper-small (CPU):

| Clip | CER | Thời gian khâu tts | Câu quá dài |
|---|---|---|---|
| en | 9,0 % | 550 s (máy load ~30) | 1/6 (câu 3: 85 ký tự cho khe 3,88 s, đã tăng tốc 1,3 lần, còn dư 1,38 s) |
| zh | 13,1 % | 406 s | 1/6 |

Lỗi đọc chủ yếu ở tên nước ngoài (Aerosmith, Springboks, Falkland) và vài âm tiết bị đọc sai dấu; đây là giới
hạn của một giọng VITS không có G2P cho tiếng nước ngoài. Tốc độ đo được ở câu quá dài khớp đúng mức trần
tổng tăng tốc 1,3 của DurationController.

# 0191. Cách đo trong kiểm thử chung: núm thời lượng TTS, độ dài câu, tất định, độ to

- Trạng thái: chấp nhận
- Phạm vi: dubcore/tests/contract/test_contract_runtime.py, test_contract_cli.py, tests/test_e2e_dev_pipeline.py

## Bối cảnh

Mục [tts] của "Kiểm thử chung" ghi "TOTAL_DURATION 3,0 s ... ra 3,0 ± 0,05 s" mà không nói đo độ dài file hay phần
có tiếng (speech_span); F5-TTS đặt tổng độ dài file (có lặng ở mép), adapter mock đặt độ dài phần có tiếng và thêm
lặng 0,3 s. "Độ dài hợp lý 0,1 đến 0,6 s mỗi âm tiết" mâu thuẫn với câu "Ừ." (một âm tiết, cho phép tới 1,0 s).
"±1 khung" không nói khung nào. Khi kiểm độ to bằng lượt phân tích của loudnorm thấy lệch 0,5 LU so với ebur128 và
một bản BS.1770 độc lập (-16,51 so với -16,0 và -16,09 trên cùng file 30 s).

## Quyết định

- Núm TOTAL_DURATION (và TOKENS với dung sai 10 %) được coi là trung thực khi phần có tiếng không dài hơn đích + dung
  sai, và hoặc độ dài file, hoặc độ dài phần có tiếng nằm trong đích ± dung sai; dung sai 0,05 s cộng 0,011 s mỗi
  đoạn khi meta.n_chunks > 1. SPEED đo bằng speech_span. Adapter TTS phải khai NONE (nghe thử và post_stretch sinh
  tự do).
- Độ dài: câu từ 3 âm tiết (đếm trên văn bản đã normalize_vi) phải 0,1–0,6 s mỗi âm tiết; câu dưới 3 âm tiết ("Ừ.")
  0,1–1,0 s. Lặng mép file adapter ghi không quá 0,3 s mỗi bên; sau trim_silence không quá 70 ms và không cắt lẹm
  (không ít hơn min(lặng gốc, 50 ms) - 20 ms).
- Tất định: hai lần cùng seed lệch không quá 0,011 s (một khung 256 mẫu ở 24 kHz) cả số mẫu lẫn speech_span.
- Độ to: dùng máy đo ebur128=peak=true của ffmpeg với bộ đọc riêng của test (độc lập với dubcore.mix.loudness);
  -16 ± 1 LUFS, true peak <= -1 dBTP, outputs.loudness_lufs lệch số đo không quá 0,2 LU.

## Hệ quả

- F5-TTS (đặt độ dài file) và adapter đặt độ dài lời đều qua; adapter bỏ qua núm (độ dài tự nhiên khác đích rõ rệt)
  vẫn bị bắt.

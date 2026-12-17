# 0706. Adapter asr.faster_whisper: chép lại tuần tự vùng có tiếng mà chế độ theo lô bỏ sót

- Trạng thái: chấp nhận (12/10/2026)
- Phạm vi: dubcore/dubcore/adapters/asr/faster_whisper.py

## Bối cảnh

ADR 0702 đặt `without_timestamps=False` để Whisper tự chia câu theo token mốc thời gian trong chế độ theo lô
(`BatchedInferencePipeline`). Mỗi khối VAD (gộp tới 30 s) chỉ giải mã một lần, và
`_split_segments_by_timestamps` bỏ phần token sau cặp mốc cuối khi chuỗi không kết thúc bằng một mốc đơn
("ignore the unfinished segment"); chế độ tuần tự thì seek tới mốc đó và giải mã lại, còn chế độ theo lô thì
không. Đo trên clip_30s_en (profile cpu_debug, faster-whisper-small int8, CPU): câu cuối "He referred to the
rumors as political chatter and silliness." (25,4–29,2 s) mất hẳn, WER 18,2 % chỉ vì thiếu câu đó. Câu mất là
khe thời gian không được lồng tiếng, lỗi nặng hơn sai vài từ.

## Quyết định

- Sau lượt theo lô (chỉ khi `vad_filter: true` và ngôn ngữ là en/zh), adapter chạy lại Silero VAD
  (`get_speech_timestamps` với đúng VadOptions mặc định của chế độ theo lô: `max_speech_duration_s` 30,
  `min_silence_duration_ms` 160; rẻ so với Whisper) để lấy các vùng có tiếng.
- `uncovered_spans`: phần của vùng có tiếng không câu nào phủ (mỗi câu coi như phủ thêm 0,4 s mỗi bên, bằng
  phần đệm của VAD), nối các phần cách nhau không quá 0,5 s, bỏ phần ngắn hơn 0,8 s.
- Mỗi phần sót được chép lại bằng `WhisperModel.transcribe` tuần tự trên lát cắt rộng thêm 0,2 s mỗi bên:
  cùng ngôn ngữ đã nhận ra, `vad_filter=False`, `condition_on_previous_text=False`, `temperature=0.0` (không
  lấy mẫu ngẫu nhiên như chế độ theo lô, để chạy lại khâu ra đúng job.json như contract test đòi), ngưỡng
  no_speech/log_prob của Whisper có hiệu lực và vẫn qua bộ lọc câu ảo giác của adapter. Câu thu được dời mốc
  về cả file. Giải mã tuần tự trên lát cắt hay mở câu bằng mốc `<|0.00|>` (đầu lát, trước lời nói tới gần 1 s),
  nên mốc câu được thu về mốc của từ đầu và từ cuối (mốc từ của Whisper); bước căn mốc sau đó chỉ nới, không
  thu hẹp (ADR 0703). Câu có tâm nằm ngoài phần sót (lời của câu kề lọt vào lát cắt) bị bỏ để không chép trùng.
- Câu mới gộp với câu của lượt theo lô, sắp theo thời gian và đánh số lại từ 1.

## Hệ quả

- clip_30s_en ở cpu_debug ra đủ 6 câu; kết quả giống hệt khi chạy lại (kiểm bằng
  test_cli_runs_like_runner_and_is_idempotent). Phim không có câu bị sót chỉ tốn thêm một lượt VAD.
- Vùng VAD nhận nhầm là lời (nhạc có giọng hát) có thể bị chép thêm một câu; ngưỡng no_speech và bộ lọc câu
  ảo giác chặn phần lớn trường hợp này, câu còn lọt vẫn sửa được ở bước duyệt.

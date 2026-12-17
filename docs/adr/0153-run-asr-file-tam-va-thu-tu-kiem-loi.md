# 0153. run_asr: âm thanh 16 kHz, thứ tự kiểm lỗi, làm sạch câu và từ

- Trạng thái: chấp nhận
- Phạm vi: dubcore.audio.asr, dubcore.audio.words

## Bối cảnh

Mục Giao diện nội bộ ghi run_asr "tự đổi về 16 kHz mono trong bộ nhớ", nhưng Protocol ASR/Aligner của code khung
nhận đường dẫn (`transcribe(audio: Path, ...)`). Kế hoạch không nói clip chỉ có nhạc mà Whisper đoán ra ngôn ngữ
lạ thì báo lỗi nào, cũng không nói detected_lang khi người dùng đã chọn ngôn ngữ.

## Quyết định

- run_asr đổi vocals về một file WAV 16 kHz mono tạm (thư mục tạm của hệ thống, xoá khi xong) và đưa cùng file đó
  cho cả ASR và aligner; luôn gọi `asr.unload()` trước `aligner.load()` (đúng yêu cầu của gpu12, vô hại ở profile
  khác).
- Kiểm "không có câu" trước "ngôn ngữ": không ra câu nào thì NO_SPEECH_DETECTED (mã 12) kể cả khi ngôn ngữ đoán
  ra lạ; còn câu mà source_lang=auto và ngôn ngữ không phải en/zh thì LANGUAGE_NOT_SUPPORTED (mã 13) với details
  {detected_lang, detected_lang_prob}. source_lang khác auto/en/zh cũng báo LANGUAGE_NOT_SUPPORTED.
- job.json: `source_lang` là ngôn ngữ dùng (en/zh); `detected_lang`, `detected_lang_prob` chỉ ghi khi auto, chọn
  tay thì đặt null. Mỗi câu thêm `flags.low_confidence` (asr_confidence dưới 0,6).
- Làm sạch: bỏ câu rỗng/chỉ dấu câu/mốc hỏng, kẹp vào [0, độ dài], sắp theo start, id từ 1; bỏ từ không mốc hoặc
  chỉ dấu câu, kẹp từ vào trong câu; mốc làm tròn 10 ms; asr_confidence kẹp [0, 1].
- Tiếng Trung: căn mốc ra từng chữ; nếu venv có `jieba` thì gom chữ thành từ theo câu, không có thì giữ theo ký
  tự (đúng "không tách được thì theo ký tự"). Venv speech hiện không có jieba.

## Hệ quả

- Thêm một lần ghi WAV 16 kHz (khoảng 19 MB cho video 10 phút) ở thư mục tạm.

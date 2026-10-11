# 0158. Adapter giả của profile dev cho separate, asr, align, diarize và adapter single_speaker

- Trạng thái: chấp nhận
- Phạm vi: dubcore.adapters.mock.{separate,asr,align,diarize}, dubcore.adapters.diarize.single_speaker,
  dubcore.audio.vad

## Bối cảnh

conventions (mục 4) đặt profile dev dùng adapter mock cho các khâu có model, chạy CPU ở venv core, params {}.
Kế hoạch không nói adapter mock phải làm gì; contract test của separate đòi vocals + bgm dựng lại bản gốc (SNR > 20
dB), asr đòi NO_SPEECH_DETECTED với clip chỉ có nhạc.

## Quyết định

- mock separate: vocals = dải 250–3800 Hz lấy bằng FIR pha tuyến tính (sinc cửa sổ Blackman 2049 mẫu, bù trễ),
  bgm = gốc − vocals, xử lý theo khối nên dựng lại đúng gốc (SNR trên 60 dB) và kết quả không phụ thuộc cỡ khối.
  (Bộ lọc IIR của ffmpeg lệch pha nên phép trừ để lại cả lời trong bgm.) Stem vượt [-1, 1] thì ghi float.
- mock asr: VAD năng lượng theo bước 10 ms (ngưỡng 30 dB dưới đỉnh và -45 dBFS), mỗi vùng một câu với lời giữ
  chỗ tất định theo ngôn ngữ; asr_confidence giảm theo độ nhỏ của câu; source_lang=auto thì "nhận ra" tham số
  `language` (mặc định en) với `language_prob`. Không có vùng có tiếng thì không có câu.
- mock align: chia đều thời gian câu cho các từ (tiếng Anh theo khoảng trắng, tiếng Trung theo chữ).
- mock diarize: gộp vùng có tiếng cách nhau dưới `long_gap_s` (1 giây) thành lượt, lượt thứ k thuộc người k mod n
  (n = num_speakers kẹp theo min/max_speakers). Nhận ref_min_s/ref_max_s như single_speaker.
- single_speaker: một lượt phủ cả audio (nhãn SPK_0), params ref_min_s/ref_max_s; mọi adapter trên ở venv core,
  không import thư viện nặng.

## Hệ quả

- Cả luồng extract → separate → asr → diarize → (translate, tts mock) → mix chạy được trên CPU không cần model.

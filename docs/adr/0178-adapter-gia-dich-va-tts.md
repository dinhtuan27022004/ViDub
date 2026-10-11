# 0178. Adapter giả translate.mock và tts.mock của profile dev

- Trạng thái: chấp nhận
- Phạm vi: dubcore.adapters.mock.translate, dubcore.adapters.mock.tts

## Bối cảnh

Profile dev (CI, test, laptop) cần chạy được translate, address_suggest, shorten, tts, synthesize và nghe thử
đầu-cuối mà không có model, tất định, và vẫn đi qua đúng các đường kiểm của khâu (hậu kiểm xưng hô, độ dài,
DurationController).

## Quyết định

- translate.mock (venv core, không tham số bắt buộc, seed tuỳ chọn): cài Translator và AddressSuggester, nhận
  context=; câu Việt giữ chỗ ghép từ vị ngữ chọn theo băm câu gốc, có từ gọi của ô khi câu gốc có ngôi thứ hai
  (hoặc gọi cả nhóm), từ tự xưng khi có ngôi thứ nhất, thuật ngữ glossary; bỏ bớt chữ để vừa max_chars; shorten
  bỏ chữ từ cuối, giữ từ gọi/tự xưng; suggest_address dùng luật lùi, giới tính đoán, default_term, tự xưng "tôi".
- tts.mock (venv core, không tham số bắt buộc): clone, clone_per_line, điều khiển none/speed/total_duration,
  speed_range 0,5..2,0, 24 kHz; sinh hoạ âm có đường bao theo âm tiết (không tụt dưới -40 dB) giữa lặng đầu và
  cuối; phần có tiếng đo bằng speech_span xấp xỉ âm tiết × 0,22 s (±4% theo seed) chia speed, hoặc đúng
  target_duration (bù sai lệch khung đo). Cao độ suy từ nội dung file mẫu; cùng seed cho cùng file.

## Hệ quả

- `python -m dubcore.run translate|tts|synthesize|preview|address_suggest --profile dev` chạy được trên CPU;
  test của khâu dùng adapter giả này.

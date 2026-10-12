# 0731. IndexTTS: front-end văn bản tiếng Việt theo đúng lúc huấn luyện từng checkpoint

- Trạng thái: chấp nhận (11/10/2026), sửa 12/10/2026 sau phép đo A/B của bản 2.0
- Phạm vi: dubcore/dubcore/adapters/tts/indextts.py (`prepare_text`, `DEFAULT_LOWERCASE`, `IndexTTS2Vi._build`),
  configs/pipeline.yaml (stages.tts, presets.tts.indextts25_*)

## Bối cảnh

- Dữ liệu fine-tune IndexTTS 2.5 của nhóm (dự án do-an-long-tieng-indextts, `data_prep/vi_normalize.py::tts_frontend`)
  đi qua `normalize(text).lower()`: NFC, đọc số, ngày, đơn vị thành chữ, rồi đổi chữ thường. Kế hoạch yêu cầu suy
  luận dùng đúng front-end lúc huấn luyện.
- `dubcore.tts.normalize_vi` (docs/adr/0177) cùng thứ tự bước và cùng cách đọc với `data_prep` trên văn bản thường
  (số, ngày, giờ, tiền, phần trăm cho kết quả giống hệt), và xử lý thêm vài trường hợp `data_prep` bỏ sót ("TP.HCM",
  "1m75", số La Mã sau "thế kỷ", "thứ 4"). Các trường hợp này hầu như không có trong dữ liệu huấn luyện.
- infer_v2 (2.0) đưa văn bản qua `TextNormalizer` (WeTextProcessing tiếng Anh/Trung, đọc số thành chữ tiếng Anh)
  rồi `tokenize_by_CJK_char` (đổi CHỮ HOA). `bpe.model` của dinhthuan có mảnh chữ thường tiếng Việt ("▁xin",
  "▁chào"), chữ hoa phần lớn rơi về byte (`▁T I <0xE1> <0xBB> <0x80> N` cho "Tiền").
- Bản đầu của ADR này suy từ bộ từ vựng rằng GPT dinhthuan học trên chữ thường và bỏ bước đổi chữ hoa. Phép đo
  thật (12/10/2026, PhoWhisper-small, 3 câu × 3 mẫu giọng vi/en/zh, seed 1234) bác bỏ giả định đó:
  - chữ thường (mã hoá thẳng bpe.model): CER 128,6 %, câu 13 âm tiết kéo 9–19 s, nghe là chuỗi âm vô nghĩa;
  - front-end upstream (chữ hoa, byte): CER 9,7 %, lỗi chỉ ở tên riêng "Falkland"; độ dài 2,3–5,6 s.
  Trên 12 câu của hai job thật, bản chữ thường cho CER 137 %. Vậy GPT dinhthuan được huấn luyện trên chuỗi token
  sau `tokenize_by_CJK_char` (chữ hoa), dù bpe.model có mảnh chữ thường.
- infer_v2_5 với `lang='vi'` không chuẩn hoá và không đổi chữ thường (chỉ zh, en, ja); `text_normalization=True`
  không làm gì cho 'vi'.

## Quyết định

- `prepare_text`: NFC, `normalize_vi`, chữ thường nếu `lowercase`, NFC lại. Hàm luỹ đẳng.
- `lowercase` mặc định theo checkpoint (`DEFAULT_LOWERCASE`): 2.5 bật (đúng dữ liệu fine-tune), 2.0 tắt.
- Bản 2.0: sau khi nạp, thay `tts.tokenizer` bằng `TextTokenizer(bpe_path, normalizer=None)` và GIỮ
  `tokenize_by_CJK_char` (đổi chữ hoa) như lúc huấn luyện. Chỉ bỏ TextNormalizer tiếng Anh, thay bằng
  `normalize_vi` để số và ký hiệu đọc thành chữ tiếng Việt thay vì tiếng Anh. `lowercase=true` ở 2.0 vẫn nhận
  (bỏ bước chữ hoa) nhưng chỉ để đo đối chứng.
- Bản 2.5: truyền `lang='vi'`, `text_normalization=False`; tiền tố `<|vi|> ` do infer thêm.
- Khối YAML ghi rõ `vi_normalize`, `lowercase` cho từng checkpoint.
- Câu không còn chữ cái hay chữ số sau front-end báo `TTS_FAILED` (không gọi model với chuỗi rỗng).
- Test model thật kiểm tốc độ đọc (13 âm tiết phải nằm trong 1,5–6 s) để bắt lại lỗi front-end kiểu này.

## Hệ quả

- Khi `normalize_vi` thay đổi, dữ liệu fine-tune lần sau nên chuẩn bị bằng chính `dubcore.tts.normalize_vi` +
  `lower()` (một hàm duy nhất cho huấn luyện và suy luận).
- Checkpoint mới phải ghi rõ front-end lúc huấn luyện; đổi checkpoint 2.0 khác dinhthuan thì đo lại A/B chữ
  hoa/chữ thường trước khi dùng.

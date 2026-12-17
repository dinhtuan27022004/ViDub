# 0155. Chọn và cắt đoạn mẫu giọng (extract_ref_samples)

- Trạng thái: chấp nhận
- Phạm vi: dubcore.audio.refs

## Bối cảnh

Kế hoạch nêu tiêu chí định tính ("ưu tiên câu dài, năng lượng ổn định, ghép nhiều câu khi một câu chưa đủ 5 giây,
bỏ phần chồng với câu người khác") và tham số ref_min_confidence của pyannote, nhưng chữ ký
`extract_ref_samples(vocals_path, segments, out_dir, min_len, max_len, spans)` không có chỗ cho ngưỡng tin cậy.

## Quyết định

- Ứng viên là câu của chính nhân vật trừ đi khoảng của câu người khác, rồi thu về từ đầu và từ cuối nằm trọn
  trong đoạn (mép đoạn làm tròn vào trong 10 ms); đoạn dưới 0,5 giây bị bỏ. Không còn ứng viên thì dùng cả đoạn
  chồng, rồi cả câu rất ngắn, để nhân vật nào cũng có mẫu.
- Điểm = min(độ dài, max_len) × (0,5 + 0,5 × độ ổn định năng lượng) × (0,5 + 0,5 × asr_confidence); câu dưới
  min_confidence xếp sau. Một đoạn đủ min_len thì dùng một đoạn; chưa đủ thì ghép thêm theo điểm tới khi đủ, tổng
  không quá max_len (đoạn vượt được cắt ở cuối một từ). Đoạn ghép theo thứ tự thời gian, không chèn lặng, mỗi mép
  fade 10 ms; file WAV mono 24 kHz PCM16 ghi .part rồi os.replace; duration là tổng các đoạn.
- Thêm tham số chỉ-từ-khoá (không đổi lời gọi của hợp đồng): `min_confidence` (khâu truyền ref_min_confidence),
  `sr`, `progress`.
- ref_text: đoạn phủ trọn câu thì lấy nguyên câu (giữ dấu câu), phủ một phần thì lấy phần câu ứng với các từ trong
  đoạn; ghép không dấu cách nếu là chữ Hán.
- spans do API truyền: kẹp vào độ dài audio, gộp đoạn chồng, cắt đúng các đoạn đó (không chọn lại, không cắt bớt);
  đoạn rỗng hoặc ngoài audio thì ValueError. Khoá "spk_0" (id API) được đổi về nhãn "SPK_0".
- gender: cao độ trung vị bằng tự tương quan chuẩn hoá theo cửa sổ; dưới 160 Hz là male, trên 170 Hz là female,
  giữa hai ngưỡng hoặc ít khung có thanh thì null.

## Hệ quả

- Mẫu giọng luôn khớp lời (ref_text) cho adapter needs_ref_text như f5tts_vi.

# 0154. Gán người nói, tách câu hai người, cờ overlap và khối speakers

- Trạng thái: chấp nhận
- Phạm vi: dubcore.audio.diarize

## Bối cảnh

Mục Giao diện nội bộ ghi nhãn SPK_n "đánh theo tổng thời lượng nói giảm dần"; mục Kiểm thử chung cho mọi adapter
ghi "nhãn đổi về SPK_0..n theo thứ tự xuất hiện". Kế hoạch không nói ngưỡng tách câu chứa lời hai người, cách
tính overlap trong job.json, và chạy lại diarize thì ma trận xưng hô cũ ra sao.

## Quyết định

- Nhãn theo tổng thời lượng các câu của người đó giảm dần (Hợp đồng API ưu tiên hơn), bằng nhau thì ai nói trước
  là số nhỏ hơn.
- Câu gán theo độ chồng lớn nhất với lượt nói; không chồng lượt nào thì lấy lượt gần nhất; bộ tách không trả
  lượt nào thì mọi câu là một người.
- Câu có words được tách khi các từ thuộc hai người: mỗi từ theo lượt chồng nhiều nhất, lượt ngắn hơn 1 giây hoặc
  ít hơn 2 từ bị gộp vào lượt kề. Phần đầu giữ id, phần sau nhận id lớn nhất + 1; lời cắt ở vị trí từ trong câu
  gốc nên giữ dấu câu; câu mới chỉ mang trường của asr.
- `flags.overlap` = câu chồng thời gian với bất kỳ câu nào khác quá 10 ms (khâu diarize ghi, API vẫn tính lại khi
  đọc).
- Khối speakers thay toàn bộ: name, gender, voice_mode/voice_id theo default_voice, ref_audio, ref_spans,
  ref_duration, ref_text, ref_lang (ngôn ngữ nguồn), ref_source "auto", thêm segment_count và total_speech (có
  trong schema và Speaker của API). Ngưỡng mẫu lấy từ params của adapter (ref_min_s, ref_max_s,
  ref_min_confidence), thiếu thì 5 và 10 giây.
- Chạy diarize làm nhân vật cũ mất nghĩa: đặt `segments[].addressee = null`, `address_matrix = null`, xoá
  refs/SPK_n.wav của nhân vật không còn (không đụng refs/lines/).

## Hệ quả

- job.json sau diarize luôn hợp lệ theo luật ngữ nghĩa của jobfile (không còn tham chiếu tới nhân vật cũ).

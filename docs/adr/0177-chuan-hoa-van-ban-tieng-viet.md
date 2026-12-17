# 0177. normalize_vi: vị trí module và quy tắc đọc

- Trạng thái: chấp nhận
- Phạm vi: dubcore.tts.vi_normalize, dubcore.tts (export normalize_vi), adapter TTS, estimate_speech_seconds

## Bối cảnh

Code khung import `dubcore.text.vi_normalize.normalize_vi` (f5tts_vi, estimate_speech_seconds), còn phân công
đặt module chuẩn hoá trong dubcore/tts. Kế hoạch chỉ ghi "số, ngày, ký hiệu thành chữ", dùng chung cho chuẩn bị
dữ liệu fine-tune và suy luận.

## Quyết định

- Module chuẩn: `dubcore.tts.vi_normalize.normalize_vi` (cũng `from dubcore.tts import normalize_vi`).
  `dubcore.text.vi_normalize` nên là bí danh re-export (thư mục dubcore/text không thuộc phần việc này, ghi ở
  issues). Khâu tts tự truyền normalize_vi cho estimate_speech_seconds nên không phụ thuộc bí danh.
- Quy tắc: NFC, bỏ ký tự rộng 0, gộp khoảng trắng; số đếm kiểu miền Bắc (mốt, tư, lăm, linh, nghìn, triệu, tỷ;
  "không trăm" cho nhóm sau); dấu nghìn khi nhóm sau dấu đúng 3 chữ số (1.500 và 1,500 là một nghìn năm trăm),
  còn lại là thập phân đọc "phẩy"; chuỗi số bắt đầu bằng 0 đọc từng chữ số; ngày dd/mm/yyyy, dd/mm (a < b và
  không có từ chỉ ngày phía trước thì là phân số "a phần b"), mm/yyyy; giờ hh:mm, 8h30; khoảng "10-15" (số trước
  không nhỏ hơn số sau thì là tỉ số "ba không"); số âm; thứ tự sau "thứ" (nhất, tư); số La Mã sau "thế kỷ",
  "chương", "thứ"...; đơn vị và tiền tệ đi kèm số (%, km, kg, m², °C, đ, VNĐ, USD, $, k, tr...); 1m75; viết tắt
  thông dụng (TP.HCM, TP., VN, v.v., GS., PGS., TS., ThS., BS., ko, đc, OK). Giữ dấu câu và chữ hoa.
- Hàm luỹ đẳng; adapter gọi lại trên văn bản đã chuẩn hoá không đổi kết quả.

## Hệ quả

- Prompt dịch không chuẩn hoá (giữ chữ số cho người đọc phụ đề); chỉ đường TTS chuẩn hoá.

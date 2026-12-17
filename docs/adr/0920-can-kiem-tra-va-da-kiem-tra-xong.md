# 0920. Nhãn "Cần kiểm tra" và nút "Đã kiểm tra xong" ở Duyệt phụ đề

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/components/Editor/editorModel.ts, web/src/user/pages/EditorPage.tsx

## Bối cảnh

F08 ghi "câu có cờ address_mismatch hiện nhãn Cần kiểm tra; bấm Đã kiểm tra xong thì nhãn mất". Prototype
Editor.dc.html lại gắn "Cần kiểm tra" cho câu nghe chưa chắc (asr_confidence dưới 0.6, cờ low_confidence) với lời
"Có thể nghe nhầm". Hợp đồng API không có endpoint nào bỏ cờ của câu: PATCH segment chỉ nhận vi và version, cờ
address_mismatch chỉ đổi khi dịch lại hoặc rút gọn.

## Quyết định

- Một nhãn "Cần kiểm tra" (sắc thái cảnh báo) cho cả address_mismatch và low_confidence; câu lệch xưng hô có lời
  riêng ("Cách xưng hô trong câu này có thể chưa khớp ma trận xưng hô…"), câu nghe chưa chắc giữ lời của prototype.
  Hai nút: "Nghe đoạn gốc" và "Đã kiểm tra xong".
- "Đã kiểm tra xong" chỉ ẩn nhãn trên trình duyệt đang dùng (localStorage theo job, đọc ghi trong try/catch), báo
  "Đã ghi nhận: bạn đã kiểm tra câu này." Không gọi API, không đổi cờ trên máy chủ.

## Hệ quả

Mở trang trên máy khác thì nhãn hiện lại. Nếu cần lưu trên máy chủ, phải thêm trường vào hợp đồng (ví dụ
`flags_checked` trong PATCH segment) rồi mới đổi web.

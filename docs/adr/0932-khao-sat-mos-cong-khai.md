# 0932. Trang khảo sát MOS công khai: làm tiếp trên cùng máy và phiên bị xoá

- Trạng thái: chấp nhận
- Phạm vi: web/src/public/**, web/src/api/mos.ts

## Bối cảnh

Prototype MosRate.dc.html (ưu tiên điện thoại) có 4 bước: Bắt đầu, Kiểm tra tai nghe, Nghe và trả lời 30 câu (3
câu hỏi, thang 1–5), Hoàn tất có mã lượt trả lời. Kế hoạch nói "làm dở thì mở lại link trên cùng máy làm tiếp" nhưng
không nói lưu gì trên máy, và không nói xử lý thế nào khi quản trị viên đã xoá lượt trả lời (DELETE
/admin/eval/mos/responses/{code}) hoặc khi bộ đã đóng. Hợp đồng (ADR 0645): POST /eval/mos/sessions, GET
/eval/mos/sessions/{id} (có `rated_item_ids`), POST .../ratings.

## Quyết định

- localStorage chỉ giữ `{sessionId}` dưới khoá `vidub.mos.<setId>`; tiến độ luôn đọc lại từ máy chủ
  (`rated_item_ids`), nên điểm không bao giờ lệch giữa máy và máy chủ. Trình duyệt chặn lưu trữ thì vẫn làm được,
  chỉ không làm tiếp được.
- Mở lại link: phiên còn dở thì màn Bắt đầu mời làm tiếp từ câu đầu tiên chưa trả lời; phiên đã xong thì mở thẳng
  màn Hoàn tất với mã cũ. "Bắt đầu lại từ đầu" tạo phiên mới, phiên cũ giữ nguyên trên máy chủ.
- GET phiên trả 404 (đã bị xoá): xoá khoá trên máy, báo "không tìm thấy phần làm dở" bằng lời, cho bắt đầu lại.
  Bộ đã đóng: báo bằng lời khi bấm Bắt đầu, không hiện mã lỗi.
- Nộp điểm lỗi mạng: giữ nguyên lựa chọn trên màn, nút "Thử lại" gửi lại đúng câu đó.
- Kiểm tra tai nghe phát tiếng bíp 1000 Hz 1,5 giây tạo bằng Web Audio, xen kẽ tai phải rồi tai trái như prototype.

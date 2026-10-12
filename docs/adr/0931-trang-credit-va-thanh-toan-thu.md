# 0931. Trang Credit: tab theo URL, cập nhật số dư sau khi mua, hoá đơn minh hoạ tải về dạng HTML

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/pages/CreditsPage.tsx, web/src/user/components/Credits/*, web/src/api/{credits,billing}.ts

## Bối cảnh

Prototype Credits.dc.html có ba tab (Số dư, Nạp credit, Lịch sử), tổng nạp và tổng dùng, QR thanh toán thử, thẻ
thành công/thất bại và nút "Tải hoá đơn". Hợp đồng: GET /credits/ledger phân trang tối đa 100 dòng, không có
endpoint tóm tắt; sự kiện SSE `credit.updated` chỉ đi theo kênh của một job, và "đơn mua gói cập nhật chip bằng
response, không qua sự kiện này" (06--03); GET /billing/orders/{id}/invoice trả JSON hoặc `format=html` (trang in
được, ghi rõ không phải hoá đơn thuế).

## Quyết định

- Tab chọn qua `?tab=balance|topup|history` (mặc định Số dư) để banner số dư thấp và Trang chủ dẫn thẳng sang
  `/credits?tab=topup`.
- Tổng nạp, tổng dùng của tab Số dư tính ở trình duyệt từ toàn bộ lịch sử (đọc lần lượt các trang 100 dòng, trần
  2000 dòng; vượt trần thì ghi rõ chỉ tính phần mới nhất). Khoá cache nằm dưới `qk.credits.ledgers()` nên
  `credit.updated` từ trang job làm mới luôn.
- Sau `POST /billing/orders/{id}/confirm` thành công: đặt số dư bằng `balance_after` của response (chip đổi ngay),
  rồi làm mới số dư và lịch sử. Trang Credit không mở SSE riêng.
- Đơn pending hiện QR minh hoạ (không quét được) với nhãn "Mã QR minh hoạ" và thời hạn tính từ `expires_at` (15 phút theo 06--05); đơn `expired` hay
  `failed` hiện thẻ báo lỗi bằng lời, nút thử lại tạo đơn mới (không dùng lại đơn cũ). Banner thanh toán chưa thành
  công hiện ở các tab khác cho tới khi đóng.
- "Tải hoá đơn": đọc JSON để có số `HĐ-…`, rồi lưu trang `format=html` thành file `hoa-don-HD-xxxxx.html`; câu báo ghi
  "hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế". Người dùng in ra PDF từ trình duyệt.
- Bảng lịch sử dùng `CreditLedgerTable` dùng chung, lọc Tất cả, Nạp, Sử dụng, Hoàn bằng tham số `category` của API, 10 dòng mỗi trang.

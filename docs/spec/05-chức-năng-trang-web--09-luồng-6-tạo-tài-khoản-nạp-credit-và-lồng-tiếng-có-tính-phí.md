## Chức năng trang web

### Luồng 6: Tạo tài khoản, nạp credit và lồng tiếng có tính phí

[hình: Tạo tài khoản: tặng 10 credit | Lồng video 5:12: giữ tạm 6 credit, còn 4 | Video xong? | Hoàn 6 credit | Sự cố / huỷ | Xong: trừ 6 | Lồng video tiếp: đủ credit? | Báo cần bao nhiêu, nút Nạp | thêm credit | Thiếu | Đủ | Nạp credit: chọn gói, quét QR (15 phút, thanh | toán thử) | Tôi đã thanh toán: cộng credit, tải hoá đơn | Lồng tiếp; tạo lại video sau khi sửa thì miễn | phí]

Credit chỉ bị trừ khi video xong; sự cố hoặc huỷ thì hoàn ngay.

##### ▸ Chi tiết các bước và API

1. Mở /login, bấm 'Tạo tài khoản miễn phí · Tặng 10 credit': nhập tên, email, mật khẩu và đồng ý điều khoản; POST /api/v1/auth/register trả 201, đặt cookie session và cộng 10 credit (dòng 'Tặng khi đăng ký'); trang chuyển sang Trang chủ, chip số dư ghi '10' và có hộp 'Lồng tiếng video đầu tiên của bạn'.
2. Bấm Lồng tiếng video mới, chọn phim_mau_01.mp4 (5:12) ở /jobs/new: form không có dòng chi phí. Bấm Bắt đầu lồng tiếng: POST /api/v1/jobs kèm expected_credits 6 trả 201, 6 credit được giữ tạm trong cùng transaction tạo job, lịch sử có dòng Đang giữ tạm, chip còn 4. Tải lên bị gián đoạn hoặc hệ thống đang bận thì không có credit nào bị giữ.
3. Video xong: orchestrator chốt khoản giữ thành Đã trừ và phát credit.updated, số dư vẫn 4. Nếu video gặp sự cố hoặc bị huỷ thì 6 credit được hoàn, trang ghi '6 credit đã được hoàn lại' và chip tăng lại mà không cần tải lại trang.
4. Lồng tiếng video thứ hai cùng độ dài: POST /api/v1/jobs trả 402 INSUFFICIENT_CREDITS, không có job; trang báo 'Video dài 5:12 cần 6 credit, bạn đang có 4 credit. Nạp thêm để bắt đầu lồng tiếng.' kèm Nạp thêm credit.
5. Ở /credits, tab Nạp credit chọn Gói Phổ biến (100 credit, 279.000đ) và Quét mã QR ngân hàng: POST /api/v1/billing/orders tạo đơn Đang chờ, mã QR minh hoạ có hiệu lực 15 phút kèm nhãn 'Thanh toán thử'; bấm 'Tôi đã thanh toán', POST /api/v1/billing/orders/{order_id}/confirm cộng 100 credit, màn 'Đã cộng 100 credit', chip 104.
6. Bấm Tải hoá đơn: nhận hoá đơn minh hoạ mã HĐ-… ghi rõ không phải hoá đơn thuế. Bấm Về Dự án của tôi, nút '+', chọn lại video rồi Bắt đầu lồng tiếng: 6 credit được giữ tạm, chip còn 98. Sau này sửa phụ đề rồi bấm 'Tạo lại video với các thay đổi' thì trang báo 'Miễn phí, không trừ credit'.


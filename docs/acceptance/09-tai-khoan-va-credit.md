# Nghiệm thu: Tài khoản và credit

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F48. Tạo tài khoản và nhận 10 credit

Người mới tạo tài khoản bằng tên, email và mật khẩu, được đăng nhập luôn và tặng 10 credit (chỉnh được trong cài đặt giá). Email trùng thì form báo và gợi ý đăng nhập; web không tạo được tài khoản quản trị.

**Endpoint:** POST /api/v1/auth/register, GET /api/v1/billing/packs

**Kịch bản:** Đăng ký Minh Anh, minhanh@example.com, mật khẩu 8 ký tự: nhận 201, trang chuyển sang Trang chủ, chip số dư ghi '10', lịch sử có '+10 Tặng khi đăng ký'. Đăng ký lại bằng MinhAnh@Example.com: form báo 'Email này đã có tài khoản.' (API trả 409 EMAIL_TAKEN). Mật khẩu 6 ký tự: form báo 'Mật khẩu cần ít nhất 8 ký tự.' (422 WEAK_PASSWORD). Chưa đánh dấu đồng ý: nút Tạo tài khoản báo 'Bạn cần đồng ý với điều khoản.'

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Dùng email mới để đăng ký, email của Minh Anh để thử trùng.

## F49. Video và giọng đọc riêng của từng tài khoản

Mỗi video và giọng tự thêm thuộc về một tài khoản; người dùng chỉ thấy video của mình, video người khác coi như không tồn tại. Giọng có sẵn dùng chung; quản trị viên chỉ xem video người khác ở khu quản trị.

**Endpoint:** GET /api/v1/jobs?page=&page_size=&status=&q=, GET /api/v1/jobs/{job_id}, GET /api/v1/voices

**Kịch bản:** Đăng nhập tài khoản khác Minh Anh: Dự án của tôi không có Phim mẫu 01; mở /jobs/job_4n8w2c5r thì trang báo 'Không tìm thấy video này' và API trả 404 JOB_NOT_FOUND. Giọng đọc có 'Nữ miền Bắc trầm' của hệ thống nhưng không có giọng Minh Anh tự thêm; sửa giọng hệ thống trả 403 FORBIDDEN.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F50. Sổ credit: giữ tạm, trừ và hoàn tự động

Sổ credit tính phí theo phút video: giữ tạm khi bắt đầu lồng, trừ khi video xong và tự hoàn khi gặp sự cố hoặc bị huỷ. Thiếu credit thì không tạo được video; sửa phụ đề, dịch giúp, nghe thử và các thao tác nhỏ đều miễn phí.

**Endpoint:** POST /api/v1/jobs, POST /api/v1/jobs/{job_id}/rerun, POST /api/v1/jobs/{job_id}/cancel, DELETE /api/v1/jobs/{job_id}, GET /api/v1/credits/balance

**Kịch bản:** Minh Anh có 12 credit tạo video 6 credit: nhận 201, chip còn 6, lịch sử có dòng −6 ghi Đang giữ tạm; xong thì ghi Đã trừ và số dư vẫn 6. Tạo thêm video 6 credit rồi huỷ: có dòng hoàn 6 credit, số dư về 6. Hai yêu cầu 6 credit cùng lúc khi số dư 6: một nhận 201, một nhận 402 INSUFFICIENT_CREDITS, số dư không âm. Sửa một câu rồi Tạo lại video: số dư không đổi. python -m app.billing.reconcile --check báo khớp.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Sau khi chạy hết các kịch bản, đối soát vẫn báo sổ credit khớp.

## F51. Báo chi phí và chặn khi thiếu credit

Thiếu credit thì video không được tạo; trang báo cần bao nhiêu, đang có bao nhiêu và có nút Nạp thêm credit. Các thao tác lồng lại ghi rõ chi phí, còn tạo lại sau khi sửa ghi Miễn phí.

**Endpoint:** GET /api/v1/credits/estimate?duration=&job_id=&from_stage=&tts_adapter=&duration_mode=, POST /api/v1/jobs, POST /api/v1/jobs/{job_id}/rerun

**Kịch bản:** Lê Thu Hà có 2 credit tạo video với phim_mau_01.mp4: API trả 402 INSUFFICIENT_CREDITS với details required 6, balance 2, shortfall 4; trang báo Video dài 5:12 cần 6 credit, bạn đang có 2 credit kèm Nạp thêm credit, Dự án của tôi không có video mới. Mua Gói Dùng thử rồi bấm Bắt đầu lồng tiếng lại: nhận 201. Ở Dự án của tôi, menu của Trailer mới ghi Lồng lại · 5 credit.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F52. Báo hoàn credit khi video gặp sự cố hoặc bị huỷ

Khi video gặp sự cố hoặc bị huỷ, credit giữ tạm được hoàn tự động. Trang Tiến độ, Dự án của tôi và Lịch sử đều báo số credit đã hoàn, số dư đổi ngay, người dùng không phải làm gì.

**Endpoint:** GET /api/v1/jobs/{job_id}/events, GET /api/v1/jobs/{job_id}, GET /api/v1/credits/balance

**Kịch bản:** Trailer mới (4:30, 5 credit) gặp sự cố ở bước lồng giọng: thẻ ghi Đã hoàn 5 credit, chip tăng 5 trong vài giây không tải lại trang, lịch sử có dòng Hoàn credit “Trailer mới” gặp sự cố. Bấm Lồng lại: hộp ghi giữ tạm 5 credit và sau khi bấm 5 credit được giữ tạm lại.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F53. Số dư và lịch sử credit

Thanh trên luôn có chip số dư dẫn tới trang Credit. Trang này cho thấy số dư dùng được, credit đang giữ tạm, cách tính credit và bảng lịch sử lọc theo Nạp, Sử dụng, Hoàn; số dư thấp thì có banner nhắc nạp.

**Endpoint:** GET /api/v1/credits/balance, GET /api/v1/credits/ledger?category=&from=&to=&page=

**Kịch bản:** Với dữ liệu seed của Minh Anh: chip và thẻ Số dư ghi 12, công thức ghi 40 đã nạp (gồm 10 tặng khi đăng ký) − 23 đã dùng − 5 đang giữ tạm = 12; lịch sử có dòng Phỏng vấn tiếng Anh ghi Đang giữ tạm, chờ bạn duyệt phụ đề và ba dòng của Phim mẫu 01 (Bản 1, Bản 2, Bản 3). Lọc Hoàn: chỉ còn các dòng hoàn credit.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Số mẫu khác kịch bản như ở F46; công thức và lịch sử vẫn cộng khớp.

## F54. Mua gói credit với thanh toán thử

Người dùng chọn một trong ba gói credit, chọn cách thanh toán rồi thanh toán thử với mã QR minh hoạ, không có tiền thật. Thành công thì credit được cộng ngay và tải được hoá đơn; thất bại thì thử lại hoặc đổi cách thanh toán.

**Endpoint:** GET /api/v1/billing/packs, POST /api/v1/billing/orders, GET /api/v1/billing/orders/{order_id}, POST /api/v1/billing/orders/{order_id}/confirm

**Kịch bản:** Minh Anh có 12 credit chọn Gói Phổ biến, Quét mã QR ngân hàng, bấm Tôi đã thanh toán: màn Đã cộng 100 credit, chip 112, lịch sử có '+100 Mua Gói Phổ biến'. Gửi lại xác nhận cho ord_3x7m2k9q: số dư vẫn 112. Để đơn chờ quá 15 phút: đơn thành Hết hạn, bấm Tôi đã thanh toán thì trang báo Thanh toán chưa thành công, số dư không đổi.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Đơn quá hạn báo "Đơn đã hết hạn thanh toán", không phải "Thanh toán chưa thành công". Lùi mốc giờ của đơn 16 phút trong CSDL thử.

## F55. Hoá đơn mua credit

Mỗi lần nạp thành công có hoá đơn HTML in được hoặc lưu PDF, ghi người mua, gói, số credit và số tiền, kèm dòng nói rõ đây là hoá đơn minh hoạ. Mở từ màn thành công, lịch sử credit hoặc chi tiết giao dịch ở khu quản trị.

**Endpoint:** GET /api/v1/billing/orders/{order_id}/invoice?format=json\|html

**Kịch bản:** Ở dòng '+30 Mua Gói Dùng thử' bấm Tải hoá đơn: trang báo đã tải hoá đơn HĐ-… về máy, hoá đơn ghi Minh Anh, minhanh@example.com, 30 credit, 99.000đ, Quét mã QR ngân hàng và dòng thanh toán thử. Tài khoản khác mở ord_8c4v6b2n: 404 ORDER_NOT_FOUND.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F57. Xác minh email

Sau khi đăng ký, người dùng nhận thư có liên kết xác minh hạn 24 giờ. Khi bật, 10 credit tặng chỉ được cộng sau khi xác minh để chặn tài khoản ảo; máy demo dùng hộp thư thử cục bộ.

**Endpoint:** POST /api/v1/auth/verify-email, POST /api/v1/auth/verify-email/resend

**Kịch bản:** Bấm liên kết trong hộp thư thử: chip số dư thành 10. Bấm lại liên kết đã dùng: trang báo liên kết hết hạn (410 TOKEN_INVALID).

- [ ] Chưa chạy được (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Lý do: Chức năng chưa làm (ADR 0213): hệ thống không có bước xác minh email.

## F58. Đặt lại mật khẩu qua email

Người quên mật khẩu nhập email để nhận link đặt lại, dùng một lần trong 30 phút; đặt lại xong các phiên cũ hết hiệu lực. Mật khẩu quản trị không đặt lại qua email mà đặt bằng script.

**Endpoint:** POST /api/v1/auth/password-reset/request, POST /api/v1/auth/password-reset/confirm

**Kịch bản:** Gửi yêu cầu cho email không tồn tại: vẫn nhận 202 với cùng câu. Bấm Gửi lại link rồi dùng link đầu: 410 TOKEN_INVALID. Dùng link mới lần hai: 410 TOKEN_INVALID. Link quá 30 phút: 410 TOKEN_INVALID.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Trường hợp quá 30 phút: lùi mốc hết hạn trong CSDL thử.

## F59. Thanh toán qua cổng sandbox

Thêm cổng thanh toán sandbox: người dùng sang trang sandbox, credit chỉ được cộng khi nhận xác nhận hợp lệ và không bao giờ cộng hai lần. Chỉ bật khi cấu hình, mặc định vẫn là thanh toán thử, không thu tiền thật.

**Endpoint:** POST /api/v1/billing/orders, POST /api/v1/billing/webhook

**Kịch bản:** Gửi cùng một webhook thành công hai lần: số dư chỉ tăng một lần. Webhook sai chữ ký: 401 WEBHOOK_SIGNATURE_INVALID, đơn vẫn Đang chờ.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Chạy API với cổng sandbox; gửi webhook bằng script.

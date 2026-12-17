## Chức năng trang web

### Luồng 7: Quản trị viên xử lý tài khoản và credit

[hình: Đăng nhập quản trị: email, mật khẩu, mã 6 số | Là tài khoản quản trị? | Báo chưa có quyền vào khu | quản trị | Không | Có | Người dùng: tìm, xem số dư và lịch sử credit | Điều chỉnh credit: lý do ≥ 10 ký tự, tối đa | 500, xem lại rồi lưu | Credit và giao dịch: lọc, xuất CSV, hoàn tiền | đơn | Hệ thống: máy xử lý, hàng chờ, ổ lưu trữ]

Khu quản trị đăng nhập riêng, bắt buộc mã 6 số; mọi điều chỉnh credit cần lý do.

##### ▸ Chi tiết các bước và API

1. Mở /admin/login, nhập quantri@example.com, mật khẩu và mã xác thực 6 số (bắt buộc): POST /api/v1/admin/auth/login trả 200 kèm cookie admin_session hạn 8 giờ, SameSite=Strict, trang mở /admin. Email của tài khoản người dùng thấy 'Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.'
2. Ở Người dùng gõ 'minh': GET /api/v1/admin/users?q=minh ra Minh Anh, 12 credit, 9 video. Mở chi tiết: lịch sử credit (GET /api/v1/admin/users/usr_4k8m2q7x/ledger) cộng lại đúng 12, Video gần đây chỉ xem, không có nút sửa.
3. Tab Điều chỉnh credit: chọn Cộng, 5 credit, lý do 'Bù cho video gặp sự cố' (ít nhất 10 ký tự), bấm 'Xem lại trước khi lưu' rồi 'Lưu điều chỉnh': POST /api/v1/admin/users/usr_4k8m2q7x/credits kèm Idempotency-Key trả 201, số dư 12 thành 17; lịch sử của Minh Anh có dòng cộng 5 credit kèm lý do. Nhập quá 500 credit thì form chặn.
4. Ở Credit và giao dịch, tab Tổng quan ghi 66 giao dịch tháng 10, tỷ lệ thành công 91%; tab Giao dịch lọc Thành công rồi bấm Xuất file CSV (GET /api/v1/admin/billing/transactions?status=succeeded&format=csv). Đơn cần hoàn thì mở chi tiết, bấm Hoàn tiền rồi xác nhận, không cần lý do: credit của gói bị thu lại bằng dòng purchase_reversal, không có tiền thật nào được chuyển.
5. Ở Hệ thống xem Máy xử lý, Hàng chờ kèm chủ video và Ổ lưu trữ; không có nhật ký quản trị hay khối đối soát credit trên web, đối soát chạy bằng python -m app.billing.reconcile --check.


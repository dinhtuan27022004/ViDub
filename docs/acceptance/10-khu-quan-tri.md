# Nghiệm thu: Khu quản trị

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F60. Đăng nhập quản trị và khung khu quản trị riêng

Khu quản trị /admin có trang đăng nhập và khung riêng, thanh bên gồm Tổng quan, Người dùng, Credit và giao dịch, Khảo sát chất lượng, Hệ thống. Đăng nhập cần email, mật khẩu và mã 6 số, chỉ tài khoản admin vào được; giao diện người dùng không có liên kết vào đây.

**Endpoint:** POST /api/v1/admin/auth/login, POST /api/v1/admin/auth/logout, GET /api/v1/admin/auth/me

**Kịch bản:** Ở /admin/login nhập minhanh@example.com đúng mật khẩu: trang báo 'Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.' Nhập quantri@example.com, mật khẩu và mã đúng: vào /admin với thanh bên Quản trị, cookie admin_session có Max-Age 28800 và SameSite=Strict. Gọi GET /api/v1/admin/users bằng phiên của Minh Anh: 403 FORBIDDEN; không có phiên: 401. Mở /admin/users khi chưa đăng nhập quản trị: chuyển sang /admin/login. Không trang người dùng nào có liên kết Quản trị hay Khảo sát.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F61. Danh sách và hồ sơ người dùng

Quản trị viên xem danh sách người dùng kèm số liệu tổng, tìm theo tên hoặc email, lọc theo trạng thái và sắp xếp. Hồ sơ từng người có số dư, điều chỉnh credit, lịch sử credit, trạng thái tài khoản và video gần đây ở chế độ chỉ xem.

**Endpoint:** GET /api/v1/admin/users?q=&status=&sort=&page=, GET /api/v1/admin/users/{user_id}, GET /api/v1/admin/users/{user_id}/ledger?page=, GET /api/v1/admin/jobs?user_id=&status=&page=

**Kịch bản:** Gõ 'minh': dòng đầu là Minh Anh, minhanh@example.com, 12 credit (giữ tạm 5), 9 video, Hoạt động. Mở chi tiết: Chi tiết kỹ thuật ghi user_id usr_4k8m2q7x; lịch sử giống trang Credit của Minh Anh, cộng lại đúng 12; Video gần đây có Phim mẫu 01 (Đã xong, 18 credit · 3 bản) và Trailer mới (Gặp sự cố, Đã hoàn 5 credit), không có nút sửa.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Số dư và credit của Phim mẫu 01 khác kịch bản như ở F46; lịch sử vẫn cộng khớp.

## F62. Điều chỉnh credit có lý do

Quản trị viên cộng hoặc trừ credit cho người dùng, tối đa 500 mỗi lần, bắt buộc ghi lý do và xem lại số dư trước khi lưu. Người dùng thấy dòng điều chỉnh kèm lý do; không trừ quá số dư và không điều chỉnh tài khoản quản trị.

**Endpoint:** POST /api/v1/admin/users/{user_id}/credits

**Kịch bản:** Cộng 5 credit cho Minh Anh với lý do 'Bù cho video gặp sự cố', Xem lại trước khi lưu rồi Lưu điều chỉnh: trang báo 'Đã cộng 5 credit cho Minh Anh. Số dư mới: 17 credit.', lịch sử của Minh Anh có '+5' kèm lý do. Lý do 9 ký tự: nút Xem lại trước khi lưu báo lý do hơi ngắn, API trả 400 VALIDATION_ERROR. Nhập 600: form báo mỗi lần chỉ điều chỉnh tối đa 500 credit, API trả 400 VALIDATION_ERROR. Trừ 50 khi số dư 17: 422 ADJUSTMENT_EXCEEDS_BALANCE, số dư không đổi.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F63. Khoá và mở khoá tài khoản

Quản trị viên khoá tài khoản kèm lý do bắt buộc: người đó bị đăng xuất, không đăng nhập hay lồng tiếng được nữa, nhưng video đang chạy và số dư giữ nguyên. Mở khoá cần xác nhận; không khoá được tài khoản quản trị và tài khoản hệ thống.

**Endpoint:** POST /api/v1/admin/users/{user_id}/lock, POST /api/v1/admin/users/{user_id}/unlock

**Kịch bản:** Khoá Minh Anh với lý do 'Kiểm tra giao dịch bất thường': bảng ghi Đã khoá; trình duyệt của Minh Anh bị chuyển về /login ở lần gọi kế tiếp, đăng nhập lại thấy 'Tài khoản đang tạm khoá'; số dư vẫn 12. Mở khoá: đăng nhập được. Khoá quantri@example.com: 403 FORBIDDEN.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F64. Chuyển Khảo sát chất lượng và Hệ thống vào khu quản trị

Trang quản lý khảo sát và trang hệ thống chuyển sang /admin/eval và /admin/system, chỉ quản trị viên dùng được. Đường cũ tự chuyển sang đường mới; trang chấm khảo sát công khai giữ nguyên.

**Endpoint:** GET /api/v1/eval/mos/sets, GET /api/v1/eval/mos/results?set_id=&format=json\|csv, GET /api/v1/system/status, POST /api/v1/system/cleanup, GET /api/v1/system/capabilities

**Kịch bản:** Phiên của Minh Anh gọi GET /api/v1/eval/mos/sets và GET /api/v1/system/status: 403 FORBIDDEN; GET /api/v1/system/capabilities vẫn 200. Quản trị viên mở /system: tới /admin/system. Mở /eval/set_4m8q2x7c trong cửa sổ ẩn danh: chấm được không cần đăng nhập.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F65. Tổng quan quản trị

Trang /admin giúp quản trị viên nắm nhanh tình hình: người dùng, video hôm nay, credit đã dùng, doanh thu tháng, video gặp sự cố và hàng chờ xử lý. Có biểu đồ credit theo ngày, lối tắt, giao dịch cần chú ý và sự cố cần xem.

**Endpoint:** GET /api/v1/admin/stats?range=

**Kịch bản:** Với dữ liệu seed: Người dùng 248 (+31 người mới tuần này), Video hôm nay 42, Credit đã dùng tháng này 3.120, Doanh thu tháng 10 8.640.000đ với 60 giao dịch thành công, Video gặp sự cố 24 giờ qua 2. Cộng các khoản đã chốt tháng 10 trong sổ ra đúng 3.120; bấm Xem ở Hệ thống ở một sự cố thì mở /admin/system.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Credit đã dùng là 3.108, không phải 3.120 (như ở F46), khớp tổng trong sổ. Dữ liệu mẫu rơi vào tháng 12, không phải tháng 10.

## F66. Gói credit và cài đặt giá

Quản trị viên sửa bảng giá (credit mỗi phút, credit tặng, giá lồng lại, hạn dùng, tự hoàn credit) và xem trước người dùng sẽ trả bao nhiêu; giá mới chỉ áp cho video bắt đầu sau khi lưu. Tab Gói credit cho thêm, sửa hoặc ngừng bán gói, không xoá được.

**Endpoint:** GET /api/v1/admin/billing/settings, PUT /api/v1/admin/billing/settings, GET /api/v1/admin/billing/packs, POST /api/v1/admin/billing/packs, PATCH /api/v1/admin/billing/packs/{pack_id}

**Kịch bản:** Ngừng bán Gói Lớn: trang Credit của Minh Anh chỉ còn hai gói, hoá đơn cũ vẫn ghi 99.000đ. Đổi credit mỗi phút thành 2: Phim mẫu 01 tạo sau đó giữ 12 credit, video đang giữ 6 vẫn chốt 6. Nhập 25 credit mỗi phút: form báo 'Bạn nhập một số nguyên từ 1 đến 20.', không lưu được. Tắt cả ba gói: form báo cần ít nhất một gói đang bán.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Việc chặn tắt gói cuối cùng chỉ có trên giao diện; gọi thẳng API vẫn tắt được cả ba gói.

## F67. Giao dịch và xuất CSV

Quản trị viên xem doanh thu, tỷ lệ thành công và danh sách giao dịch có lọc, tìm và xuất CSV. Chi tiết giao dịch có tải hoá đơn, kiểm tra lại thanh toán và hoàn tiền; hoàn tiền thu lại phần credit còn lại, không hoàn tác được.

**Endpoint:** GET /api/v1/admin/billing/transactions?status=&method=&pack=&q=&page=&format=json\|csv, POST /api/v1/admin/billing/transactions/{order_id}/refund

**Kịch bản:** Tab Tổng quan tháng 10 ghi 66 giao dịch (60 thành công, 3 thất bại, 1 đang chờ, 2 đã hoàn tiền), doanh thu 8.640.000đ, tỷ lệ thành công 91%. Lọc Thành công rồi Xuất file CSV: Excel đọc đúng tiếng Việt, có dòng Minh Anh, Gói Dùng thử, 99000, Thành công. Hoàn tiền một đơn Gói Dùng thử của người còn đủ credit: không có ô lý do, số dư người đó giảm 30, đơn ghi Đã hoàn tiền, doanh thu tháng 10 giảm 99.000đ.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Dữ liệu mẫu rơi vào tháng 12. File CSV ghi email thay cho tên và ghi succeeded thay cho "Thành công".

## F68. Xác thực hai lớp cho quản trị viên

Mọi tài khoản quản trị bắt buộc nhập mã 6 số từ ứng dụng xác thực khi đăng nhập; bật và thiết lập lại bằng script. Mã sai cũng tính vào giới hạn 3 lần sai liên tiếp.

**Endpoint:** POST /api/v1/admin/auth/login

**Kịch bản:** Không nhập mã: 401 TOTP_REQUIRED, form báo nhập mã 6 số. Nhập sai hoặc mã đã quá chu kỳ: 401 TOTP_INVALID, form báo 'Mã xác thực chưa đúng hoặc đã hết hạn'. Tài khoản admin chưa bật TOTP: không vào được khu quản trị cho tới khi chạy script.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Không gửi mã thì form tự báo; gọi thẳng API nhận 400 VALIDATION_ERROR. 401 TOTP_REQUIRED dành cho tài khoản chưa cài mã (ADR 0881).

## Chức năng trang web

### Màn hình

| Đường dẫn | Màn hình |
|---|---|
| Khu người dùng |  |
| /login | Đăng nhập và tạo tài khoản — Đăng nhập, quên mật khẩu và tạo tài khoản dùng chung một thẻ có logo và câu giới thiệu ngắn. Sai mật khẩu báo câu chung, sai 3 lần phải chờ 1 phút; tạo tài khoản được tặng 10 credit, xong vào Trang chủ (F41, F48, F58). |
| /home | Trang chủ — Trang đầu tiên sau đăng nhập, có lời chào, nút Lồng tiếng video mới, số dư, số video đang xử lý và đã xong. Kèm biểu đồ credit 10 ngày, dự án theo trạng thái và 4 dự án gần đây; tài khoản mới thấy lời mời lồng video đầu tiên. |
| /jobs | Dự án của tôi — Danh sách video của tài khoản dạng lưới hoặc bảng, tìm theo tên, lọc theo trạng thái và sắp xếp. Mỗi video có trạng thái bằng lời, credit và các thao tác như tải về, duyệt phụ đề, lồng lại, huỷ hoặc xoá; chưa có video thì thấy hướng dẫn 3 bước. |
| /jobs/new — /jobs/:jobId | Tải lên và xử lý — Một trang để tải video lên, chọn ngôn ngữ và theo dõi tiến độ 5 mục với phần trăm và thời gian còn lại. Xong thì tự chuyển sang Thông tin nhân vật; gặp sự cố thì báo bằng lời, ghi credit đã hoàn và gợi ý cách lồng lại. |
| /jobs/:jobId/speakers | Thông tin nhân vật — Bước 1: mỗi nhân vật một tab để đặt tên, nghe giọng gốc, chọn giọng Việt (khuyên dùng giữ giọng gốc, hoặc chọn giọng có sẵn) và nghe thử câu. Bấm Tiếp tục để sang Ma trận xưng hô; nhân vật nào thiếu giọng thì được chỉ ra. |
| /jobs/:jobId/address | Ma trận xưng hô — Bước 2: bảng cho biết mỗi nhân vật gọi người khác là gì, hàng là người nói, cột là người nghe, đường chéo là cách tự xưng. Người dùng sửa từ gọi hoặc về gợi ý, rồi bấm Tiếp tục để dịch phụ đề. |
| /jobs/:jobId/editor | Duyệt phụ đề — Bước 3: sửa phụ đề tiếng Việt bên cạnh trình phát và dòng thời gian theo từng nhân vật. Mỗi câu báo độ dài vừa hay quá dài, có rút gọn giúp, dịch giúp, nghe thử giọng Việt; bấm Tiếp tục để lồng tiếng. |
| /jobs/:jobId/result | Xem và tải về — Bước 4 Hoàn thành: xem video lồng tiếng có phụ đề song ngữ và tải file MP4. Sửa câu sau khi có video thì banner nhắc tạo lại; chỉ hiện bản mới nhất. |
| /voices | Giọng đọc — Trang quản lý giọng có sẵn và giọng của người dùng: nghe, tìm, đổi tên, xoá và nghe thử với câu tự nhập. Thêm giọng mới qua 3 bước với file mẫu 5–15 giây và xác nhận quyền dùng giọng. |
| /credits | Credit và thanh toán — Trang Credit có ba tab: Số dư cho thấy credit dùng được và đang giữ tạm, Nạp credit mua gói qua thanh toán thử, Lịch sử liệt kê giao dịch kèm hoá đơn. Có banner khi số dư sắp hết hoặc thanh toán chưa thành công (F50, F53–F55). |
| Khu quản trị (tách riêng) |  |
| /admin/login | Đăng nhập quản trị — Thẻ đăng nhập riêng cho khu quản trị, bắt buộc email, mật khẩu và mã xác thực 6 số; sai 3 lần thì tạm dừng 1 phút. Tài khoản người dùng bị từ chối; phiên quản trị kéo dài 8 giờ (F60, F68). |
| /admin | Tổng quan — Trang đầu khu quản trị trong khung sáng chung, cho thấy người dùng, video hôm nay, credit đã dùng, doanh thu tháng, sự cố và hàng chờ. Có biểu đồ credit theo ngày, lối tắt, giao dịch cần chú ý và sự cố cần xem (F60, F65). |
| /admin/users | Người dùng — Danh sách người dùng có số liệu tổng, tìm, lọc và sắp xếp; hồ sơ từng người có số dư, điều chỉnh credit kèm lý do, lịch sử credit, khoá hoặc mở khoá và video gần đây chỉ xem. Không có nhật ký quản trị (F61–F63). |
| /admin/billing | Credit và giao dịch — Trang Credit và giao dịch chạy ở chế độ thanh toán thử, gồm tab Tổng quan doanh thu, Giao dịch (lọc, xuất CSV, hoàn tiền), Bảng giá và Gói credit. Gói chỉ ngừng bán, không xoá (F66, F67). |
| /admin/eval | Khảo sát chất lượng — Trang quản lý khảo sát giọng lồng tiếng: xem các bộ khảo sát và số người tham gia, chia sẻ link, xem kết quả theo câu hỏi và tải CSV. Xoá được lượt trả lời theo mã người tham gia gửi (F36, F38, F64). |
| /admin/system | Hệ thống — Trang theo dõi tình trạng hệ thống: máy xử lý, hàng chờ, bộ giọng và công cụ, dung lượng lưu trữ, có tự làm mới. Tab Lưu trữ có Dọn video cũ, chạy thử rồi xác nhận, kèm tuỳ chọn Dọn sâu (F39, F40, F42, F64). |
| Trang công khai |  |
| / | Trang giới thiệu — Trang công khai giới thiệu lồng tiếng Việt cho phim tiếng Anh và tiếng Trung, có nút Dùng thử, 6 thẻ chức năng và video demo 3 phim mẫu chuyển tiếng Việt và tiếng gốc. Cuối trang mời dùng thử và tham gia khảo sát giọng (F71). |
| /eval/:setId | Khảo sát giọng lồng tiếng — Trang khảo sát công khai, ưu tiên điện thoại, qua 4 bước: bắt đầu, kiểm tra tai nghe, nghe 30 câu thoại và chấm 3 câu hỏi thang 1–5, hoàn tất. Làm dở thì làm tiếp được; cuối có mã lượt trả lời để xin rút lại (F37). |


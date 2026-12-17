# Nghiệm thu: Hệ thống và đăng nhập

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F39. Kiểm tra sức khoẻ dịch vụ

Web kiểm tra sức khoẻ dịch vụ định kỳ nhưng chỉ báo khi có vấn đề, bằng banner 'Hệ thống đang chậm…' ở Dự án của tôi. Tên thành phần và lỗi cụ thể chỉ hiện ở /admin/system.

**Endpoint:** GET /api/v1/health, GET /api/v1/health/live

**Kịch bản:** Dừng worker GPU: trong 45 giây Dự án của tôi của Minh Anh hiện banner Hệ thống đang chậm (không có chữ worker hay GPU), /admin/system ghi Máy xử lý mất kết nối; /api/v1/health/live vẫn 200. Bật lại: banner tự tắt. Khi hệ thống bình thường, không trang người dùng nào có chữ 'Hệ thống sẵn sàng'.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Banner hiện sau 23 giây, tự tắt 6 giây sau khi bật lại.

## F40. Trang thông tin hệ thống

Trang /admin/system có các tab Tổng quan, Máy xử lý, Hàng chờ, Bộ giọng và công cụ, Lưu trữ, ghi tình trạng bằng lời có màu. Trang tự làm mới mỗi 5 giây; tên kỹ thuật nằm trong Chi tiết kỹ thuật.

**Endpoint:** GET /api/v1/system/status, GET /api/v1/system/capabilities

**Kịch bản:** Đăng nhập quản trị, mở /admin/system: có 5 tab Tổng quan, Máy xử lý, Hàng chờ, Bộ giọng và công cụ, Lưu trữ; tình trạng ghi bằng lời có màu, trang tự gọi lại GET /system/status mỗi 5 giây. Dừng worker-gpu: trong 30 giây tab Máy xử lý báo máy xử lý giọng không hoạt động; tên adapter, đường dẫn chỉ có trong Chi tiết kỹ thuật. Người dùng thường mở /admin/system: về trang đăng nhập quản trị. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Người dùng thường thấy trang "Bạn chưa có quyền vào khu quản trị" kèm nút đăng nhập, không tự chuyển trang.

## F41. Tài khoản và đăng nhập bằng email

Tài khoản đăng nhập bằng email và mật khẩu riêng, thay cho mật khẩu quản trị chung; mỗi tài khoản có vai trò user hoặc admin. Form /login có Quên mật khẩu, Ghi nhớ 7 ngày và liên kết tạo tài khoản; sai 3 lần phải chờ, đúng thì vào Trang chủ.

**Endpoint:** POST /api/v1/auth/login, POST /api/v1/auth/logout, GET /api/v1/auth/me

**Kịch bản:** Mở /jobs khi chưa đăng nhập: GET /api/v1/auth/me trả 401, trang chuyển sang /login. Sai mật khẩu: form báo 'Email hoặc mật khẩu chưa đúng', API trả 401 INVALID_CREDENTIALS, trang không hiện mã lỗi; sai lần thứ ba: 429 RATE_LIMITED, nút Đăng nhập khoá 1 phút. Đúng, có ghi nhớ: cookie HttpOnly có Max-Age 604800, vào Trang chủ, chip tên Minh Anh; không ghi nhớ: cookie không có Max-Age. curl GET /api/v1/jobs với X-API-Key đúng: 200, không header: 401. GET /api/v1/health vẫn 200.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Lần sai thứ ba vẫn trả 401; từ lần thứ tư trả 429 và nút bị khoá khoảng 1 phút.

## F42. Dọn dẹp dung lượng

Quản trị viên dọn video cũ hơn 14, 30 hoặc 60 ngày ở tab Lưu trữ, chạy thử để xem dung lượng sẽ giải phóng rồi mới xác nhận. Dọn thường vẫn cho sửa và tạo lại video; Dọn sâu chỉ còn xem và tải, không hoàn tác được.

**Endpoint:** POST /api/v1/system/cleanup

**Kịch bản:** Ở tab Lưu trữ chọn 30 ngày, bấm Chạy thử: POST /system/cleanup với dry_run true trả dung lượng sẽ giải phóng, không file nào bị xoá. Xác nhận Dọn thường: chỉ mất source_44k.wav, tts/tmp, mix và lượt output cũ; video vẫn sửa và tạo lại được. Dọn sâu: thêm archived_jobs, video đó chỉ còn xem và tải, sửa thì 409 JOB_ARCHIVED. Video mẫu không bị dọn sâu. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Lùi ngày của một video 40 ngày trong CSDL thử để có video đủ cũ.

## F71. Trang giới thiệu công khai

Trang / công khai giới thiệu hệ thống lồng tiếng Việt cho phim tiếng Anh và tiếng Trung, có nút Dùng thử, 6 thẻ chức năng và video demo 3 phim mẫu chuyển được tiếng Việt và tiếng gốc. Không có bảng giá; người đã đăng nhập bấm Dùng thử thì vào Trang chủ.

**Endpoint:** Không gọi API (trang tĩnh)

**Kịch bản:** Mở / trong cửa sổ ẩn danh: trang hiện đủ các phần, không có request nào cần đăng nhập. Chọn phim mẫu thứ hai, bấm phát rồi bấm Tiếng gốc: đoạn tiếp tục từ cùng giây, phụ đề đổi theo. Trang không có phần Bảng giá. Bấm Dùng thử: tới /login.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

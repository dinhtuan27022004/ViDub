# 0942. Trang Người dùng: dữ liệu theo API và các chỗ lệch prototype

- Trạng thái: chấp nhận
- Phạm vi: web/src/admin/pages/AdminUsersPage.tsx, web/src/admin/components/Users/*, web/src/api/admin.ts

## Bối cảnh

Prototype AdminUsers.dc.html làm mọi thứ ở trình duyệt với 6 tài khoản mẫu. Khi nối với Hợp đồng API có các chỗ
lệch:

1. Lý do điều chỉnh credit: prototype nhận từ 4 ký tự; hợp đồng (POST /admin/users/{id}/credits, luồng 7) bắt buộc
   ít nhất 10 ký tự. Lý do khoá: prototype chỉ cần không trống; hợp đồng trả 400 khi ngắn hơn 10 ký tự.
2. Ô “Credit đã tặng tháng 10” không có endpoint nào trả.
3. Tìm kiếm của prototype bỏ dấu (“không cần dấu”); hợp đồng chỉ hứa “không phân biệt hoa thường”.
4. Hồ sơ có “Đã thanh toán” và “Giao dịch gần nhất”; GET /admin/users/{id} không có hai thông tin này.
5. Danh sách video của prototype có tên file và ngôn ngữ; GET /admin/jobs không trả hai trường này.
6. Kế hoạch không có route con cho hồ sơ người dùng.

## Quyết định

- Theo hợp đồng: lý do điều chỉnh và lý do khoá ít nhất 10 ký tự, báo “Lý do hơi ngắn, bạn ghi rõ hơn một chút
  (ít nhất 10 ký tự).”. Số credit 1–500, không trừ quá số dư; 422 ADJUSTMENT_EXCEEDS_BALANCE hiện ở ô số credit.
- Bỏ ô “Credit đã tặng”; còn ba ô Người dùng (users_total và users_new_this_week của /admin/stats), Đang hoạt động,
  Đã khoá (total của GET /admin/users?status=…&page_size=1). Số trên nút lọc Tất cả / Hoạt động / Đã khoá cũng lấy
  như vậy.
- Tìm, lọc, sắp xếp, phân trang chạy ở máy chủ (q gõ xong 0,3 giây mới gửi). Ô tìm ghi “Tìm tên hoặc email”, bỏ
  “(không cần dấu)” cho tới khi máy chủ tìm bỏ dấu.
- “Đã thanh toán” và “Giao dịch gần nhất” đọc GET /admin/billing/transactions?user_id=…&page_size=1 (summary.revenue_vnd,
  summary.succeeded, items[0]); khoá cache nằm dưới `qk.admin.users.detail(id)` để làm mới cùng hồ sơ. Đã nhận =
  bonus + purchased; “Quản trị viên điều chỉnh” hiện khi adjusted ≠ 0.
- Video chỉ đọc lấy GET /admin/jobs?user_id= (5 video mỗi trang): tên, thời lượng, ngày tạo, trạng thái
  (“Chờ người dùng duyệt”), credit theo billing (đang giữ tạm, đã hoàn, đã trừ, miễn phí), câu sự cố bằng lời; id
  job và mã lỗi trong “Chi tiết kỹ thuật”.
- Chi tiết mở trên cùng trang bằng tham số `?user=<id>&tab=so_du|dieu_chinh|lich_su|video|trang_thai`; bộ lọc danh
  sách nằm ở `?q=&status=&sort=&page=` nên “Về danh sách” giữ nguyên bộ lọc.
- Điều chỉnh credit: bấm “Xem lại trước khi lưu” mới tạo Idempotency-Key; lỗi mạng giữ hộp xem lại và gửi lại đúng
  khoá đó nên không cộng hai lần. Thành công thì làm mới hồ sơ, lịch sử, danh sách và /admin/stats.
- Lịch sử credit dùng CreditLedgerTable audience="admin"; câu viết cho chủ tài khoản (“Bạn đã huỷ video”, “chờ bạn
  duyệt”) đổi sang “người dùng”.
- Tài khoản quản trị viên (role admin) không có form điều chỉnh hay nút khoá (máy chủ trả 403), thay bằng một câu
  giải thích.

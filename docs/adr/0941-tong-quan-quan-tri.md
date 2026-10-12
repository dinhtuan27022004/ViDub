# 0941. Trang Tổng quan: số liệu không có trong /admin/stats

- Trạng thái: chấp nhận
- Phạm vi: web/src/admin/pages/AdminDashboardPage.tsx, web/src/admin/components/Dashboard/*

## Bối cảnh

Prototype AdminDashboard.dc.html vẽ vài con số mà GET /api/v1/admin/stats không trả:

- ô Doanh thu ghi “60 giao dịch thành công” (stats chỉ có revenue_this_month_vnd);
- hàng chờ ghi “Video mới sẽ chờ khoảng 2 phút” và “Đang dùng 3 trên 5 chỗ” (stats không có giới hạn hàng chờ hay
  thời gian chờ);
- “Máy xử lý chính đang bận · Đang lồng giọng cho … của …” (không có trong stats);
- danh sách giao dịch có phương thức, mã GD và giờ; recent_orders của stats chỉ có user, pack_name, amount_vnd,
  status; sự cố không có giờ;
- lối tắt “Xem kết quả khảo sát · 14 người đã tham gia”;
- “Đánh dấu đã xem” sự cố không có endpoint lưu.

## Quyết định

- Ô Doanh thu ghi “Chỉ tính giao dịch thành công” (đúng định nghĩa của hợp đồng) thay cho số giao dịch.
- Giới hạn hàng chờ là hằng 5 (QUEUE_FULL: 5 job queued cộng running toàn hệ thống, 06-…-04-mã-lỗi). Thanh 5 chỗ,
  nhãn Bình thường / Gần đầy (còn 1 chỗ) / Đã đầy, câu phụ nói video mới “được bắt đầu ngay”, “sẽ xếp sau N video
  đang chờ” hoặc hàng đã đầy, thay cho thời gian chờ ước tính. Thêm một dòng “Đang chờ người dùng: … chờ thông tin
  nhân vật, … chờ duyệt phụ đề” vì stats có hai số này.
- Khối máy xử lý chính đọc GET /api/v1/system/status (chỉ quản trị viên): job đang chạy, khâu viết bằng lời; lỗi
  thì ẩn khối, phần còn lại vẫn hiện. Tên adapter, id job, tải GPU chỉ nằm trong “Chi tiết kỹ thuật”.
- Giao dịch mới hiện đúng các trường recent_orders có, tóm tắt “N giao dịch mới nhất: …”; lọc “Cần chú ý” là
  pending hoặc failed. Sự cố hiện ““tên video” của người dùng”, câu sự cố bằng lời theo error_code, “Đã hoàn N
  credit”; mã lỗi và job_id trong “Chi tiết kỹ thuật”.
- Lối tắt khảo sát ghi “Điểm chấm giọng lồng tiếng theo từng hệ thống” (không gọi thêm API khảo sát).
- “Đánh dấu đã xem” chỉ là lời nhắc trên máy đang dùng: lưu danh sách job_id trong localStorage
  (`vd-admin-incidents-seen`, bọc try/catch); không đổi dữ liệu trên máy chủ.
- Tab đang mở nằm trên URL (`/admin?tab=credit|giao_dich|su_co`). Biểu đồ đọc `credits_used_daily` của
  `?range=7d|14d|30d`; cột hôm nay nhạt hơn, mặc định đọc số của hôm qua (ngày trọn vẹn gần nhất); có bảng số.

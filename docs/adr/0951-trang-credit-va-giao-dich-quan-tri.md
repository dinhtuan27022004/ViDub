# 0951. Trang Credit và giao dịch: dữ liệu theo API và các chỗ lệch prototype

- Trạng thái: chấp nhận
- Phạm vi: web/src/admin/pages/AdminBillingPage.tsx, web/src/admin/components/Billing/*, web/src/api/adminBilling.ts

## Bối cảnh

Prototype AdminBilling.dc.html tính mọi số ở trình duyệt từ 10 giao dịch mẫu. Hợp đồng API chỉ có tóm tắt của
GET /admin/billing/transactions (tính theo mọi bộ lọc trừ status), GET /admin/billing/packs (orders_succeeded tính
từ trước tới nay), GET /admin/stats. Một số chi tiết của prototype không có nguồn: credit đã tặng trong tháng, nút
"Tải hoá đơn" (GET /billing/orders/{id}/invoice chỉ dành cho chủ đơn), "Kiểm tra lại thanh toán" (không có endpoint
quản trị nào xác nhận đơn). Đơn còn trạng thái `expired` mà prototype không có. Hộp hoàn tiền của prototype nói
"chỉ phần còn lại bị thu, số dư không xuống dưới 0", còn API trả 422 ADJUSTMENT_EXCEEDS_BALANCE khi số dư nhỏ hơn
số credit của gói.

## Quyết định

- "Tháng này" tính theo giờ Asia/Ho_Chi_Minh: from = ngày 1, to = hôm nay. Bốn ô và tab "Giao dịch · N đang chờ"
  dùng summary của transactions?from&to. Doanh thu và lượt mua từng gói, cột "Đã bán tháng N" của bảng gói: một
  lần gọi transactions?pack_id&from&to&page_size=1 cho mỗi gói (summary.revenue_vnd, summary.succeeded). "Credit đã
  bán" = tổng succeeded × credits của gói; "Đã dùng" = tiles.credits_used_this_month. Bỏ ô "Đã tặng".
- Nút lọc trạng thái có thêm "Hết hạn" (expired) theo hợp đồng; số trên mỗi nút lấy từ summary. Tìm, lọc, phân
  trang (10 dòng) chạy ở máy chủ; ô tìm gửi sau 0,3 giây. "Xuất file CSV" gọi format=csv với đúng bộ lọc đang chọn
  và lưu file theo Content-Disposition.
- Chi tiết giao dịch: không có "Tải hoá đơn" (hiện số hoá đơn trong các trường); "Kiểm tra lại thanh toán" của đơn
  đang chờ đọc lại đơn đó từ danh sách. Liên kết "Xem ở trang Người dùng" dùng `/admin/users?user=<id>` (ADR 0942).
- Hoàn tiền: hộp xác nhận nút "Giữ nguyên"/"Hoàn tiền", câu "Hệ thống thu lại N credit của gói này khỏi tài khoản
  người dùng. Bạn không thể hoàn tác.", dòng doanh thu tháng và "Thanh toán thử" khi `simulated`. 422 hiện "Số dư của
  người dùng không đủ để thu lại credit" và hướng sang điều chỉnh ở trang Người dùng; 409 ORDER_NOT_REFUNDABLE báo
  bằng lời. Banner "Thanh toán đang ở chế độ thử" lấy `simulated` của GET /billing/packs (công khai), câu viết lại
  cho dữ liệu thật thay vì "bản mẫu".
- Bảng giá: sửa → danh sách thay đổi → hộp "Áp dụng bảng giá mới?" ("Xem lại"/"Lưu và áp dụng") → PUT với version
  hiện tại; hai trường trang không sửa (low_balance_threshold, order_expiry_minutes) gửi nguyên giá trị. 409
  VERSION_CONFLICT: nạp `details.current`, báo "Bảng giá vừa được lưu ở nơi khác" và giữ bản nháp để xem lại.
- Gói credit: nhãn tối đa 24 ký tự như prototype (API cho 40); tên trùng kiểm ở trình duyệt không phân biệt hoa
  thường, máy chủ vẫn là nơi quyết định (400). Gói mốc để so giá mỗi credit là gói đầu tiên theo sort_order. Không
  cho tắt gói đang bán cuối cùng.

## Hệ quả

Mở tab Tổng quan tốn 2 + số gói lần gọi transactions (mỗi lần page_size 1). Nếu máy chủ thêm doanh thu theo gói vào
summary hoặc endpoint hoá đơn cho quản trị, chỉ cần đổi nguồn số liệu.

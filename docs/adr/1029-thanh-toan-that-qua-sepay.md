# 1029. Thanh toán thật bằng chuyển khoản ngân hàng qua SePay

- Trạng thái: chấp nhận
- Phạm vi: server/app/billing/{providers,service}.py, server/app/routers/billing.py, server/app/schemas/billing.py,
  server/app/settings.py, server/alembic/versions/0010_sepay_provider.py, web/src/user/components/Credits/
- Liên quan: ADR 0602, 0802, 0806

## Bối cảnh

Đến 12/2026 luồng nạp credit chỉ có thanh toán thử (người dùng tự bấm "Tôi đã thanh toán") và cổng sandbox tự
đặt ra để test. Chủ dự án đã có tài khoản SePay: SePay theo dõi tài khoản ngân hàng và gọi webhook cho mỗi giao
dịch. Không có trang thanh toán của bên thứ ba: người mua chuyển khoản bằng mã VietQR.

## Quyết định

- `PAYMENT_PROVIDER=sepay` dùng `SepayProvider`. orders.provider nhận thêm `sepay` (migration 0010).
- Mã QR: ảnh VietQR `https://vietqr.app/img?acc=&bank=&amount=&des=&template=compact&holder=` (cách SePay hướng
  dẫn nhúng), nội dung chuyển khoản là mã đơn bỏ gạch (`GD10567`). next_action thêm `qr_image_url`, `bank_name`,
  `account_number`, `account_name` (null với thanh toán thử và sandbox). Tài khoản nhận lấy từ `SEPAY_BANK`,
  `SEPAY_ACCOUNT_NUMBER`, `SEPAY_ACCOUNT_NAME`. Chỉ mở cách thanh toán `bank_qr`.
- Webhook `POST /billing/webhook`: xác thực bằng `Authorization: Apikey <PAYMENT_WEBHOOK_SECRET>` (kiểu API Key của
  SePay), sai hoặc thiếu là 401 WEBHOOK_SIGNATURE_INVALID. Body là JSON SePay (`id`, `transferType`,
  `transferAmount`, `accountNumber`, `subAccount`, `code`, `content`, `description`, ...). Response có thêm
  `success: true` vì SePay chỉ coi là đã nhận khi body có `{"success": true}`; sandbox vẫn đọc `received`.
- Ghép giao dịch với đơn: chỉ tiền vào, vào đúng `SEPAY_ACCOUNT_NUMBER` (so cả subAccount) khi đã cấu hình; mã đơn
  lấy từ `code` SePay nhận ra, rồi `content`, rồi `description`, khớp `GD-?<số>` không phân biệt hoa thường kể cả
  khi dính liền chữ khác. Đơn phải là đơn SePay. Thiếu tiền: không cộng, ghi log để quản trị xử lý tay (điều chỉnh
  số dư). Đủ hoặc thừa: cộng đúng số credit của gói, thừa thì ghi log.
- Tiền đã về thật nên đơn quá hạn (người dùng chuyển sau 15 phút) hoặc đơn đã expired vì người dùng tạo đơn khác
  vẫn được cộng (`complete_order(accept_expired=True)`).
- Mọi giao dịch tiền vào được ghi vào bảng `payment_events` (migration 0011), UNIQUE(provider, event_id) theo `id`
  của SePay: SePay gửi lại cùng giao dịch thì không xử lý lần hai. `result`: credited, already_paid (chuyển hai lần
  cho một đơn), underpaid, no_code, unknown_order, wrong_account. Dòng khác credited là tiền đã về mà chưa cộng
  credit; quản trị viên xử lý tay rồi đánh dấu `resolved_at`, `resolved_by` (audit `payment.resolve`). Dòng purchase
  vẫn có khoá `order:<ord_id>` như ADR 0802.
- Mọi giao dịch bị bỏ qua (tiền ra, không mã, sai tài khoản, thiếu tiền) vẫn trả 200 `success: true` để SePay
  không gửi lại.
- Web: khi đơn không phải thanh toán thử, trang hiện ảnh VietQR thật và thông tin tài khoản, không có nút "Tôi đã
  thanh toán" hay "Giả lập thất bại", không có nhãn "Thanh toán thử", và hỏi lại đơn mỗi 3 giây tới khi đơn có kết
  quả. Đơn SePay có biên nhận ghi "Biên nhận nạp credit qua chuyển khoản ngân hàng, không phải hoá đơn thuế".

- Thống kê quản trị: khi cổng thật đang bật, doanh thu (summary của GET /admin/billing/transactions khi không lọc
  provider, và `revenue_this_month_vnd` của GET /admin/stats) bỏ đơn thanh toán thử; danh sách giao dịch vẫn hiện mọi
  đơn kèm `provider`, `provider_ref`, `paid_at` (CSV thêm ba cột này), lọc được bằng `provider`. GET /billing/packs
  thêm `provider`. Trang Credit và giao dịch có tab "Tiền vào ngân hàng" (GET /admin/billing/bank-transfers, POST
  .../{id}/resolve) và cảnh báo ở tab Tổng quan khi có khoản chưa khớp.

## Hệ quả

- Hoàn tiền ở trang quản trị chỉ trừ credit và đánh dấu đơn; tiền phải chuyển trả tay qua ngân hàng.
- Webhook cần URL công khai (HTTPS) để SePay gọi được: máy dev dùng tunnel, xem docs/dev/sepay.md.

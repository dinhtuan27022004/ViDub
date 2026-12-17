# 0802. Cổng sandbox và webhook khi chưa có bảng payment_events

- Trạng thái: chấp nhận (thay phần “tạm” của ADR 0604)
- Phạm vi: server/app/billing/providers.py (SandboxProvider), server/app/billing/service.py (handle_webhook), server/app/routers/billing.py

## Bối cảnh

ADR 0604 để webhook trả 501 tới khi có bảng payment_events (chưa có trong 23 bảng, thêm bảng cần migration của
người khác). Kế hoạch chỉ cần payment_events để webhook gửi trùng không cộng hai lần.

## Quyết định

- Làm `SandboxProvider` (PAYMENT_PROVIDER=sandbox): kiểm `X-Signature: t=<unix>,v1=<hmac-sha256 hex của
  "<t>.<body>">` bằng PAYMENT_WEBHOOK_SECRET, lệch quá 300 giây, thiếu header hoặc chưa có secret thì 401
  WEBHOOK_SIGNATURE_INVALID; body sai sau khi chữ ký đúng thì 400 VALIDATION_ERROR.
- Chống trùng không cần bảng: complete_order khoá users rồi orders, chỉ xử lý đơn pending chưa quá hạn, và dòng
  purchase có khoá `order:<ord_id>`. Sự kiện trùng, sự kiện đến sau khi đơn đã có kết quả, đơn không tồn tại hoặc
  đơn của cổng khác đều trả 200 {"received": true} và chỉ ghi log. Khi cần lưu vết sự kiện thì thêm bảng
  payment_events sau, không đổi hợp đồng.
- Sandbox không có trang thanh toán riêng: next_action là mã QR như thanh toán thử với tiền tố `LTV-SBX`.
  POST .../confirm trả 404 SIMULATION_DISABLED khi PAYMENT_PROVIDER khác simulated hoặc đơn không tạo bằng
  thanh toán thử. next_action dựng theo cổng đã tạo đơn (orders.provider).
- PAYMENT_PROVIDER là simulated thì webhook vẫn 404 NOT_FOUND như ADR 0604.

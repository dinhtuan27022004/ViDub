# 0604. Webhook cổng sandbox cần bảng payment_events chưa có

- Trạng thái: chấp nhận (tạm)
- Phạm vi: server/app/routers/billing.py, server/app/billing/{service,providers}.py

## Bối cảnh

POST /billing/webhook (F59, Could) “lưu payment_events UNIQUE(provider, event_id) rồi gọi complete_order”, nhưng
mục Cơ sở dữ liệu của kế hoạch và 23 bảng hiện có không có bảng payment_events. Kế hoạch cũng không nói webhook
trả gì khi PAYMENT_PROVIDER là simulated.

## Quyết định

- Hợp đồng webhook giữ nguyên: body `WebhookEvent` {event_id, type payment.succeeded|payment.failed, order_id,
  provider_ref}, header `X-Signature: t=<unix>,v1=<hex hmac-sha256(PAYMENT_WEBHOOK_SECRET, "<t>.<body>")>`, lệch
  quá 300 giây hoặc chưa có secret là 401 WEBHOOK_SIGNATURE_INVALID; trả 200 {"received": true} kể cả sự kiện
  trùng. Handler đọc body thô để kiểm chữ ký.
- PAYMENT_PROVIDER là simulated thì webhook trả 404 NOT_FOUND (như endpoint không tồn tại).
- Khi làm F59, phần tính năng thêm migration tạo `payment_events` (id, provider, event_id, order_id, payload
  JSONB, created_at, UNIQUE(provider, event_id)) và provider sandbox; trước đó `get_provider()` với sandbox ném
  NotImplementedError (501).

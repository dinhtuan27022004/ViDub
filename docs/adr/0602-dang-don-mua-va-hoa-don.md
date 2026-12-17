# 0602. Một dạng response cho đơn mua; hoá đơn của đơn đã hoàn tiền

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/billing.py, server/app/billing/service.py

## Bối cảnh

Ví dụ của POST /billing/orders có pack, method, provider, next_action, expires_at; ví dụ của GET
/billing/orders/{order_id} chỉ có id, code, status, credits, amount_vnd, paid_at, ledger_entry_id,
balance_after, invoice_no; confirm trả “cùng dạng GET đơn”. Kế hoạch ghi đơn đã hoàn tiền vẫn có hoá đơn, “ghi
thêm Đã hoàn tiền”, nhưng ví dụ JSON không có trường nào cho việc này.

## Quyết định

- Ba endpoint trả chung `OrderResponse` là hợp của hai ví dụ: id, code, status, pack {id, name}, credits,
  amount_vnd, method, provider, next_action (chỉ khi pending, ngược lại null), created_at, expires_at, paid_at,
  ledger_entry_id, balance_after, invoice_no (null khi chưa có). Web chỉ cần một kiểu.
- `next_action.type` là `qr` (thanh toán thử: qr_payload, transfer_note) hoặc `redirect` (sandbox: redirect_url).
- `InvoiceResponse` thêm `refunded_at` (null khi chưa hoàn); trang HTML ghi “Đã hoàn tiền” khi khác null. Đơn
  status refunded vẫn xuất được hoá đơn; trạng thái khác succeeded/refunded trả 409 INVOICE_NOT_AVAILABLE.
- format=html trả `text/html; charset=utf-8` (khai báo trong OpenAPI là response 200 thứ hai).

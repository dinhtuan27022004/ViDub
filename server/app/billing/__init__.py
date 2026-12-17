"""Thanh toán: gói credit, đơn mua, hoá đơn minh hoạ, cổng thanh toán (thử hoặc sandbox), giao dịch quản trị.

- `app.billing.service`: nghiệp vụ đơn và gói (gọi CreditService để ghi sổ, không tự ghi credit_ledger).
- `app.billing.providers`: giao diện `PaymentProvider` và `SimulatedProvider` (PAYMENT_PROVIDER=simulated).
"""

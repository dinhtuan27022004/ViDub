# 0806. Khoá và đồng thời ở đơn mua và cài đặt giá

- Trạng thái: chấp nhận
- Phạm vi: server/app/billing/service.py, server/app/routers/billing.py

## Quyết định

- POST /billing/orders khoá dòng users trước rồi mới tra Idempotency-Key, kiểm gói, đếm giới hạn tần suất và đổi
  đơn pending cũ sang expired, nên hai request cùng khoá gửi đồng thời nhận cùng một đơn. Mã đơn GD-<n> lấy từ
  order_code_seq trong Python để có ngay trong response.
- confirm, complete_order và hoàn tiền khoá users rồi orders (thứ tự chung jobs, users, orders, credit_holds).
- Confirm đơn đã quá hạn: chuyển expired, commit rồi mới trả 410 ORDER_EXPIRED (lỗi bình thường làm rollback).
- PUT /admin/billing/settings giữ pg_advisory_xact_lock trong transaction để hai quản trị viên lưu cùng
  version thì người sau nhận 409 VERSION_CONFLICT. Audit pricing.update ghi before/after bằng tên API kèm version.
- PATCH gói không đổi trường nào thì không ghi audit; tên gói trùng (không phân biệt hoa thường) là 400 kể cả khi
  hai request tạo cùng lúc (bắt IntegrityError của UNIQUE(name)).
- Hoàn tiền ghi audit order.refund với before/after {status, balance}, target = order_id, ledger_id của dòng
  purchase_reversal, không có reason.

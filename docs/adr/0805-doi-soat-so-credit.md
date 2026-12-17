# 0805. Công cụ đối soát python -m app.billing.reconcile

- Trạng thái: chấp nhận
- Phạm vi: server/app/credits/reconcile.py, server/app/billing/reconcile.py

## Bối cảnh

Luồng credit mục 13 liệt kê ba điều phải kiểm và hai chế độ --check|--fix nhưng không nói --fix sửa gì.

## Quyết định

- Kiểm: users.balance = SUM(amount) của sổ; balance_after của dòng mới nhất = users.balance; không có khoản held
  của job đã kết thúc hoặc đã mất; mỗi khoản giữ có dòng hold −amount, khoản charged có dòng charge, khoản
  released có dòng release +amount; đơn succeeded/refunded có dòng purchase, đơn refunded có purchase_reversal,
  đơn chưa thành công không có dòng purchase.
- --fix (một transaction, qua CreditService, khoá jobs rồi users rồi credit_holds): khoản held treo được chốt như
  orchestrator (completed trừ, failed/cancelled theo công tắc tự hoàn, job mất thì hoàn như xoá); dòng chốt thiếu
  được ghi bù; số dư lệch được đặt lại bằng tổng sổ (sổ chỉ thêm dòng là nguồn sự thật). Sai lệch còn lại (thiếu
  dòng hold, dòng purchase) chỉ báo, cần người xem.
- Mã thoát: 0 khi sổ khớp (sau khi sửa với --fix), 1 khi còn sai lệch; mỗi sai lệch in một dòng
  `[loại] đối tượng: chi tiết`.

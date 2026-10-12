# 0600. Hợp đồng HTTP viết trước, NotImplementedError trả 501 và gói router quản trị

- Trạng thái: chấp nhận
- Phạm vi: server/app/main.py, server/app/routers/{me,credits,billing}.py, server/app/routers/admin/,
  server/app/schemas/{me,credits,billing,admin}.py, server/app/credits/service.py, server/app/billing/,
  server/app/admin/

## Bối cảnh

Phần server và web làm song song. Để web viết được màn hình Credit, Trang chủ, khu quản trị trong khi nghiệp vụ
chưa xong, toàn bộ endpoint của nhóm tài khoản, tiền, quản trị phải có route, schema và quyền đúng Hợp đồng API
trước. Kế hoạch không có mã lỗi cho endpoint “chưa làm”, và bảng mã lỗi chốt (`ERROR_CODES`) được test so khớp
đúng từng mã với kế hoạch.

## Quyết định

- Mọi endpoint trong phạm vi khai báo đủ phương thức, đường dẫn, mã thành công, `response_model`, dependency quyền
  (`CurrentUser`, `AdminUser`, `OptionalAdmin`, `OwnedOrder`), header (`Idempotency-Key`, `X-Signature`), tham số
  query (alias `from`, `status`, `format`) và `responses=error_responses(...)`; thân hàm ném `NotImplementedError`.
- `app/main.py` đổi `NotImplementedError` thành `501 {"error": {"code": "NOT_IMPLEMENTED", "message": "Chức năng
  này đang được hoàn thiện.", "details": {}}}`. Đây là mã kỹ thuật tạm của giai đoạn hợp đồng, KHÔNG thêm vào
  `ERROR_CODES` hay `FRAMEWORK_ERROR_CODES` (bảng chốt giữ nguyên); khi mọi endpoint đã có nghiệp vụ thì mã này
  không còn xuất hiện. Kiểm tra dữ liệu (400) và quyền (401, 403) vẫn chạy trước handler nên web thử được ngay.
- Hàm dịch vụ (CreditService phần còn lại, `app.billing.service`, `app.billing.providers`, `app.admin.audit`)
  có chữ ký đầy đủ và docstring mô tả đúng hành vi; phần tính năng hiện thực đúng chữ ký đó. CreditService chỉ
  được nối thêm ở cuối file (giữ nguyên `grant_signup`, `credit_summary`, `held_credits`, `current_pricing`).
- Router quản trị tách thành gói `app/routers/admin/` gồm `auth.py` (/admin/auth/*), `users.py` (/admin/stats,
  /admin/users*, /admin/jobs), `billing.py` (/admin/billing/*); `admin/__init__.py` gộp ba router con thành
  `router` nên `app/routers/__init__.py` không đổi. DELETE /admin/eval/mos/responses/{response_code} thuộc router
  eval.
- Tên model trong OpenAPI không trùng với nhóm khác (DashboardStatusCounts, AdminJobBilling...) để
  openapi-typescript không sinh tên dạng `app__schemas__...`.

## Hệ quả

`tests/test_contract_money_admin.py` khoá phương thức, đường dẫn, mã thành công, response_model, ví dụ của kế
hoạch và các kiểm tra chạy trước handler; test này không phụ thuộc việc handler còn là stub.

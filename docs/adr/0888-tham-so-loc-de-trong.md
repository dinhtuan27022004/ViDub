# 0888. Tham số lọc để trống nghĩa là không lọc

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/query.py; GET /voices, GET /admin/users, GET /admin/users/{user_id}/ledger,
  GET /admin/jobs

## Bối cảnh

Ví dụ của hợp đồng gửi ô lọc rỗng: GET /admin/jobs?user_id=…&status=failed&from=&to=&page=1,
GET /admin/users/{user_id}/ledger?category=&page=1, và GET /credits/ledger ghi “category … bỏ trống là Tất cả”.
FastAPI coi chuỗi rỗng là giá trị sai kiểu (from= không phải ngày, category= không thuộc enum) nên trả 400.

## Quyết định

- Ô lọc rỗng (hoặc chỉ có khoảng trắng) coi như không gửi: dùng `BlankAsNone` (tham số nhận null) hoặc
  `blank_as(mặc định)` (sort) của app.core.query làm metadata của Annotated, không đổi schema OpenAPI.
- Giá trị khác rỗng vẫn kiểm như cũ: status, role, sort, category, gender lạ, from sau to vẫn là 400
  VALIDATION_ERROR.
- Áp cho các endpoint danh sách của phần thư viện giọng và quản trị người dùng; router khác (GET /credits/ledger,
  GET /jobs) dùng lại được cùng helper.

## Hệ quả

Frontend hay script gửi đủ mọi ô lọc (kể cả ô rỗng) theo đúng ví dụ của hợp đồng không bị 400.

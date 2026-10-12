# 0605. Bộ lọc, sắp xếp ở khu quản trị và giới hạn trường của gói

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/admin.py, server/app/routers/admin/{users,billing}.py

## Bối cảnh

Kế hoạch ghi `?sort=created_at` cho GET /admin/users nhưng không liệt kê giá trị; prototype có bốn lựa chọn
“Hoạt động gần đây”, “Mới tham gia”, “Số dư nhiều nhất”, “Nhiều video nhất”. Thêm và sửa gói không ghi giới hạn
độ dài tên, nhãn, cũng không ghi PATCH nhận trường nào.

## Quyết định

- GET /admin/users: `sort` nhận `last_active_at` (mặc định), `created_at`, `balance`, `jobs`, luôn giảm dần (null
  xếp cuối); `status` active|locked, `role` user|admin; giá trị lạ 400.
- GET /admin/stats: `range` 7d|14d|30d, mặc định 14d; credits_used_daily có đúng số ngày đó, kể cả hôm nay.
- GET /admin/jobs: `status` một trong 7 trạng thái; GET /admin/billing/transactions: `status` một trong 5 trạng
  thái đơn, `method` bank_qr|e_wallet|card, `format` json|csv.
- Gói: tên 1–60 ký tự sau khi cắt khoảng trắng, nhãn tối đa 40 ký tự (rỗng thành null), credits 1–10000,
  price_vnd ≥ 1000. POST không nhận sort_order (tự đặt lớn nhất + 1), is_active mặc định true. PATCH nhận name,
  credits, price_vnd, badge, is_active, sort_order; body rỗng hoặc đặt null cho trường bắt buộc là 400.
- Lý do khoá và điều chỉnh: 10–500 ký tự sau khi cắt khoảng trắng; mở khoá nhận body rỗng.

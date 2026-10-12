# 0800. Seed gói credit và cài đặt giá từ configs/billing.yaml

- Trạng thái: chấp nhận
- Phạm vi: configs/billing.yaml, server/app/billing/service.py (seed_packs, ensure_pricing_settings), server/app/billing/seed.py

## Bối cảnh

Thiết kế hệ thống ghi "credit_packs: Seed từ configs/billing.yaml" nhưng không nói định dạng file, lúc nào seed,
và migration không thêm gói nào. Ví dụ của Hợp đồng API dùng bốn gói có ID cố định (pack_2d4f6h8k Gói Dùng thử,
pack_3p5r7t9v Gói Phổ biến, pack_4w6x8y0z Gói Lớn, pack_6k8m2p4r Gói Sinh viên đã ngừng bán). ADR 0212 để mục
`pricing:` của cùng file làm nguồn giá khi CSDL chưa có pricing_settings.

## Quyết định

- configs/billing.yaml có hai mục: `pricing` (tên khoá theo GET /admin/billing/settings: credits_per_minute,
  signup_bonus, low_balance_threshold, order_expiry_minutes, extra_version, rerun_edited, credit_expiry,
  auto_refund_failed, auto_refund_cancelled; giá trị trùng dòng mặc định của migration GĐ3) và `packs` (id, name,
  credits, price_vnd, badge, is_active, sort_order).
- Seed đúng bốn gói của kế hoạch, giữ ID của ví dụ để web, tài liệu và dữ liệu mẫu khớp nhau; Gói Sinh viên seed
  với is_active false (đúng trạng thái trong ví dụ của GET /admin/billing/packs).
- API tự seed lúc khởi động (việc khởi động `seed_billing` trong app.lifecycle) chỉ khi bảng credit_packs còn
  trống, nên không bao giờ ghi đè sửa đổi của quản trị viên. `python -m app.billing.seed` thêm gói còn thiếu
  (theo id hoặc tên, không sửa gói đã có). Cả hai cũng thêm dòng pricing_settings đầu tiên từ `pricing:` khi bảng
  có mà chưa có dòng nào.
- Thêm việc khởi động `expire_pending_orders` (Luồng credit mục 4: đơn quá hạn chuyển expired lúc API khởi động).

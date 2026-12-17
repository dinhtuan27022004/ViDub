# 0601. Lịch sử credit: nhóm lọc, dòng expire, actor; báo giá khi thiếu credit

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/credits.py, server/app/credits/service.py (ledger_page, quote)

## Bối cảnh

Hợp đồng API ánh xạ category của GET /credits/ledger: topup = signup_bonus, purchase; usage = hold; refund =
release; adjustment = adjust, purchase_reversal. Bảng credit_ledger còn loại `expire` (chỉ có khi bật hạn dùng
credit) mà ánh xạ không nhắc. GET /admin/users/{user_id}/ledger “cùng dạng, thêm actor ở dòng adjust và
purchase_reversal”. GET /credits/estimate không ghi balance_after khi thiếu credit.

## Quyết định

- Dòng `expire` thuộc nhóm `adjustment` (credit bị trừ không do dùng video). Dòng `charge` không bao giờ trả ra;
  nó chỉ đổi `hold_status` của dòng hold cùng hold_id.
- `type` trong response nhận signup_bonus, purchase, hold, release, adjust, purchase_reversal, expire.
- Lịch sử của người dùng dùng `LedgerItem` (không có trường actor); khu quản trị dùng `AdminLedgerItem` có
  `actor` ({id, display_name} ở dòng adjust và purchase_reversal, null ở dòng khác).
- `from`/`to` là ngày theo giờ Asia/Ho_Chi_Minh, gồm cả hai đầu; from sau to là 400 VALIDATION_ERROR.
- Báo giá: khi thiếu credit (`enough` false) thì `balance_after` bằng `balance` (không có gì được giữ),
  `shortfall = credits − balance`, `suggested_pack_id` là gói đang bán nhỏ nhất có credits ≥ shortfall; không gói
  nào đủ thì null.
- `minutes_available = balance // credits_per_minute` (phút video lồng được với số dư khả dụng).

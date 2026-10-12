# 0804. Hạn dùng credit: chỉ lưu cài đặt ở phiên bản này

- Trạng thái: chấp nhận
- Phạm vi: server/app/billing/service.py (settings), server/app/credits/service.py

## Bối cảnh

Cài đặt credit_expiry (none, 12_months, 6_months) “chỉ áp cho credit cộng sau khi lưu” và sổ có loại `expire`.
Muốn trừ đúng phần hết hạn phải biết mỗi lần cộng credit hết hạn khi nào và đã dùng bao nhiêu (theo lô), nhưng
credit_ledger không có cột hạn dùng hay số còn lại, kế hoạch cũng không mô tả thuật toán trừ theo lô.

## Quyết định

- GET/PUT /admin/billing/settings và /system/capabilities lưu và trả credit_expiry đúng hợp đồng (cột
  pricing_settings.credit_expiry NULL/12/6), có audit pricing.update.
- Chưa sinh dòng `expire`; mặc định là none nên mọi số liệu mẫu không đổi. Lịch sử credit đã sẵn nhóm dòng expire
  vào adjustment (ADR 0601), đối soát cộng nó như dòng khác. Khi làm thì cần thêm cột hạn dùng cho dòng cộng
  (migration) và một việc định kỳ ghi expire; ghi ở mục issues của workstream.

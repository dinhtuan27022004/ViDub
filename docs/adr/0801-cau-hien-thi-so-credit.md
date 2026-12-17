# 0801. Câu hiển thị của dòng sổ credit và khoản giữ

- Trạng thái: chấp nhận
- Phạm vi: server/app/credits/service.py

## Bối cảnh

GET /credits/ledger trả `description` lấy từ credit_ledger.memo. Chữ ký hợp đồng (ADR 0600) gợi ý “Giữ tạm cho
“<tên>”” và “Điều chỉnh bởi quản trị viên”, còn prototype trang Credit và Quản trị người dùng (quy ước: chữ trên
giao diện lấy nguyên văn từ prototype) dùng câu khác.

## Quyết định

Theo prototype:
- signup_bonus: “Tặng khi đăng ký”; purchase: “Mua <tên gói>”.
- hold purpose dub: “Lồng tiếng “<tên video>””; purpose new_version: “Bản giọng khác “<tên video>”” (prototype
  có “Bản giọng nhanh/đọc chuẩn …”, tên bản giọng không có trong CSDL nên dùng câu chung).
- release do sự cố: “Hoàn credit “<tên>” gặp sự cố”; do huỷ hoặc xoá: “Hoàn credit “<tên>””.
- adjust: “Quản trị viên cộng credit” / “Quản trị viên trừ credit”; lý do riêng ở trường reason.
- purchase_reversal: “Hoàn tiền <tên gói>”; charge (không hiện ra): “Đã trừ credit “<tên>””.
- Mọi dòng sổ và khoản giữ lấy created_at/settled_at từ `utcnow()` (đồng hồ giả của test dùng được).

# 0963. Kịch bản nghiệm thu trong docs/acceptance

- Trạng thái: chấp nhận
- Phạm vi: docs/acceptance/, .github/pull_request_template.md

## Bối cảnh

Yêu cầu phi chức năng: mỗi chức năng must có kịch bản nghiệm thu ngắn, chạy lại trước bốn mốc (CLI đầu-cuối trong
GĐ1, web MVP cuối GĐ1, cổng kiểm tra sau bản fine-tune thử trong GĐ2, đóng băng cuối GĐ3). Bảng chức năng của kế
hoạch có cột Nghiệm thu cho 52 trên 65 chức năng; 13 chức năng (F15, F21, F22, F24, F25, F28, F33, F35, F40, F42,
F44, F47, F70) không có.

## Quyết định

- Mỗi nhóm chức năng (theo nhóm trong bảng của kế hoạch) một file `docs/acceptance/NN-<nhóm>.md`; mỗi chức năng có
  mô tả, endpoint, kịch bản và một ô đánh dấu đạt kèm ngày, người chạy, commit, máy. Kịch bản lấy nguyên văn cột
  Nghiệm thu.
- 13 chức năng thiếu kịch bản được viết từ mô tả và Hợp đồng API (mã lỗi, endpoint), dùng cùng dữ liệu ví dụ, có
  ghi chú "viết từ mô tả" ở cuối.
- `docs/acceptance/README.md` ghi cách chuẩn bị dữ liệu (`scripts/seed_samples.py`), tài khoản và checklist của bốn
  mốc.
- Mẫu PR yêu cầu ghi mã F và kết quả kịch bản của chức năng bị ảnh hưởng.

## Hệ quả

Khi kế hoạch đổi cột Nghiệm thu, cập nhật file tương ứng trong `docs/acceptance/` cùng thay đổi đó.

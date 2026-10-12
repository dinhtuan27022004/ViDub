# 0212. CreditService bước đầu: tặng credit khi đăng ký, đọc số dư và nguồn cài đặt giá

- Trạng thái: chấp nhận
- Phạm vi: server/app/credits/service.py, server/app/settings.py (DUB_BILLING_CONFIG)

## Bối cảnh

POST /auth/register phải tặng credit qua CreditService.grant_signup (khoá signup:usr_..., signup_bonus của cài
đặt giá, mặc định 10); /auth/login, /auth/me, /auth/register trả credits {balance, held, low_balance}. Bảng
pricing_settings chỉ có từ migration GĐ3 (0003); trước đó kế hoạch nói giá đọc từ configs/billing.yaml, nhưng
file này chưa có định dạng chốt (và chưa có trong repo). Kế hoạch không ghi low_balance so với ngưỡng thế nào,
cũng không ghi khi signup_bonus = 0 thì có ghi dòng sổ không.

## Quyết định

- Nguồn giá (`current_pricing`): dòng pricing_settings có id lớn nhất nếu bảng tồn tại
  (`to_regclass('pricing_settings')`) và có dòng; không thì `DUB_BILLING_CONFIG` (mặc định
  `configs/billing.yaml`), đọc các khoá `signup_bonus`, `credits_per_minute`, `low_balance_threshold` trong mục
  `pricing:` (hoặc ở gốc file), giá trị ngoài khoảng CHECK của pricing_settings thì dùng mặc định; không có file
  thì mặc định của kế hoạch: signup_bonus 10, credits_per_minute 1, low_balance_threshold 5.
- `grant_signup(db, user_id, amount=None)`: khoá dòng users bằng `lock_user` (SELECT ... FOR NO KEY UPDATE như
  mọi chỗ khoá users của server, ADR 0209; vẫn tuần tự hoá mọi thay đổi số dư), tra khoá `signup:usr_...`: đã có
  thì trả dòng cũ và không cộng thêm; chưa có thì ghi dòng `signup_bonus` (+amount, balance_after, memo “Tặng
  khi đăng ký”) và tăng users.balance trong transaction của người gọi. UNIQUE(idempotency_key) chặn nốt trường
  hợp chạy song song.
- signup_bonus = 0 (quản trị đặt “không tặng”): không ghi dòng sổ nào (dòng +0 chỉ làm rối lịch sử).
- held = tổng amount của credit_holds status held. low_balance = balance < low_balance_threshold (ngưỡng 0 thì
  không bao giờ thấp); với số mẫu của kế hoạch (12 và 10 so với 5) đều là false.

## Hệ quả

Khi phần billing thêm configs/billing.yaml (gói credit để seed) thì đặt giá mặc định trong mục `pricing:` của
cùng file. Các hàm giữ tạm, chốt, mua gói, điều chỉnh thêm vào cùng module theo mẫu khoá users rồi tra khoá
idempotency.

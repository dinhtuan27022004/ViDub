# Cài đặt thanh toán thật qua SePay

Quyết định thiết kế: [docs/adr/1029](../adr/1029-thanh-toan-that-qua-sepay.md). Người mua quét mã VietQR, chuyển
khoản vào tài khoản ngân hàng đã liên kết SePay; SePay gọi webhook của ViDub và credit được cộng tự động.

```
Người mua ── quét VietQR (số tiền + nội dung GD10567) ──> Ngân hàng ──> SePay
                                                                        │ POST /api/v1/billing/webhook
                                                                        │ Authorization: Apikey <khoá>
Trang Nạp credit <── hỏi lại đơn mỗi 3 giây ── API ViDub <──────────────┘ (ghép mã GD, cộng credit)
```

## 1. Lấy thông tin tài khoản nhận

Trên my.sepay.vn, mục **Ngân hàng**: ghi lại ngân hàng, số tài khoản và tên chủ tài khoản đã liên kết.
Mã ngân hàng cho `SEPAY_BANK` lấy theo https://vietqr.app/banks.json (trường `short_name`, `code` hoặc `bin`),
ví dụ MB Bank là `MBBank` (BIN `970422`), Vietcombank là `Vietcombank` (`970436`).

## 2. Tạo khoá API cho webhook

```bash
openssl rand -hex 32
```

Giữ chuỗi này: nó vừa dán vào SePay (bước 3) vừa đặt vào `.env` (bước 4).

## 3. Tạo webhook trên SePay

Mục **Tích hợp WebHooks** (https://my.sepay.vn/webhooks), bấm **+ Thêm webhook**:

1. **Thông tin cơ bản**: tên `ViDub nạp credit`; sự kiện **Có tiền vào**; URL
   `https://vidub.io.vn/api/v1/billing/webhook` (domain của tunnel Cloudflare, xem mục 5); định dạng dữ liệu JSON.
2. **Tài khoản và bộ lọc**: chọn tài khoản ở bước 1. Không lọc theo tài khoản ảo hay tiền tố mã thanh toán
   (ViDub tự tìm mã `GD…` trong nội dung chuyển khoản).
3. **Bảo mật**: chọn **API Key**, dán khoá ở bước 2. SePay sẽ gửi header `Authorization: Apikey <khoá>`.
4. **Cảnh báo**: tuỳ chọn (báo qua email hoặc Telegram khi webhook lỗi).

Nếu có tuỳ chọn **Tự động gửi lại khi server trả lỗi**, hãy bật: lúc máy tắt hoặc tunnel rớt, SePay gửi lại tối đa
7 lần trong khoảng 33 phút.

## 4. Cấu hình ViDub

Thêm vào `.env` ở gốc repo:

```bash
PAYMENT_PROVIDER=sepay
PAYMENT_WEBHOOK_SECRET=<khoá ở bước 2>
SEPAY_BANK=MBBank
SEPAY_ACCOUNT_NUMBER=<số tài khoản>
SEPAY_ACCOUNT_NAME="<TÊN CHỦ TÀI KHOẢN, viết hoa không dấu>"   # có dấu cách thì phải có ngoặc kép
```

Chạy migration (thêm giá trị `sepay` cho `orders.provider`, bảng `payment_events`) rồi khởi động lại API:

```bash
source scripts/dev-env.sh
(cd server && alembic upgrade head)
pm2 restart vidub-api --update-env
```

`pytest` không bị ảnh hưởng: `server/tests/conftest.py` luôn đặt lại thanh toán thử cho test.

## 5. Mở đường cho SePay gọi vào

SePay phải gọi được URL công khai. Tunnel Cloudflare có tên đã cấu hình ở `.local/cloudflared/vidub.yml`
(`vidub.io.vn` → Vite 15173, Vite chuyển `/api` sang API 18000):

```bash
DUB_TUNNEL=1 pm2 start ecosystem.config.cjs --only vidub-tunnel
pm2 start ecosystem.config.cjs --only vidub-api,vidub-web   # nếu chưa chạy
```

Kiểm tra từ ngoài (phải ra 401 WEBHOOK_SIGNATURE_INVALID, nghĩa là đã tới được API và chặn đúng khi thiếu khoá):

```bash
curl -s -X POST https://vidub.io.vn/api/v1/billing/webhook -H 'Content-Type: application/json' -d '{}'
```

## 6. Thử

1. Trên SePay, mở webhook vừa tạo, bấm **Gửi thử**: lịch sử gửi phải báo thành công (HTTP 200, body có
   `"success": true`). Dữ liệu mẫu không có mã `GD…` nên không cộng credit nào, chỉ ghi log.
2. Thử bằng tiền thật mà rẻ: ở trang quản trị **Credit và giao dịch**, tạo gói thử giá 2.000đ (giá tối thiểu
   1.000đ), đăng nhập tài khoản thường, mua gói đó, quét mã bằng app ngân hàng. Trong vòng khoảng một phút trang
   tự chuyển sang **Xong** và cộng credit. Xong thì tắt gói thử (gói không xoá được, chỉ tắt).

## Vận hành

- Mọi khoản tiền vào đều hiện ở trang quản trị **Credit và giao dịch → Tiền vào ngân hàng**. Khoản không ghép được
  (thiếu tiền, không có mã, sai tài khoản, mã không phải đơn SePay, chuyển trùng) nằm ở mục **Cần xử lý**, tab Tổng
  quan cũng báo. Cộng tay ở tab **Điều chỉnh credit** của người dùng (hoặc chuyển trả tiền) rồi bấm **Đã xử lý**.
  Log vẫn có dòng WARNING chữ `SePay`: `pm2 logs vidub-api | grep SePay`.
- Khi SePay đang bật, doanh thu ở trang quản trị chỉ tính tiền thật; đơn thanh toán thử cũ vẫn hiện trong bảng giao
  dịch với nhãn **Thử**.
- Người mua chuyển chậm sau 15 phút vẫn được cộng (tiền đã về thật). Chuyển hai lần cho một đơn chỉ được cộng một
  lần; lần thứ hai cần hoàn tay.
- **Hoàn tiền** ở trang quản trị chỉ trừ credit và đánh dấu đơn; tiền phải chuyển trả tay qua ngân hàng.
- Đổi khoá: tạo khoá mới, sửa ở SePay và `.env` cùng lúc, rồi `pm2 restart vidub-api --update-env`.
- Quay về thanh toán thử: `PAYMENT_PROVIDER=simulated`. Đơn SePay cũ vẫn giữ nguyên.

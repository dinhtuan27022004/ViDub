# 0961. Dữ liệu seed cho ngày bảo vệ và mốc thời gian

- Trạng thái: chấp nhận
- Phạm vi: scripts/seed_samples.py

## Bối cảnh

Kế hoạch yêu cầu `scripts/seed_samples.py` dựng 3 đến 5 job mẫu (is_sample), quantri@example.com, Minh Anh
(12 credit, sở hữu job mẫu) và dữ liệu cho khu quản trị, ghi sổ qua CreditService rồi chạy
`python -m app.billing.reconcile --check`. Các kịch bản nghiệm thu dùng số liệu cụ thể (Minh Anh 12 credit, Phim mẫu
01 có ba lượt r1 đến r3, 248 người dùng, 3.120 credit đã dùng tháng này...) và lấy "hôm nay" là 10/10/2026. Sổ
credit chỉ thêm dòng, nên số liệu phải sinh bằng chính dịch vụ thật chứ không chèn thẳng bảng.

## Quyết định

- Seed chỉ chạy trên CSDL chưa có tài khoản nào ngoài tài khoản hệ thống; `--reset-db --yes` xoá schema public rồi
  `alembic upgrade head`. Cần đủ `data/samples/sample_en_01` và `sample_zh_01` (source.mp4 + sample.json).
- Mọi thay đổi credit đi qua CreditService và BillingService (grant_signup, quote, hold, settle_for_job,
  create_order/confirm_order, refund, adjust). "Thời gian lùi": đồng hồ `app.core.timeutil` được đặt về thời điểm
  của từng sự kiện; `created_at`/`updated_at` vốn do CSDL điền bằng `now()` được điền từ cùng đồng hồ qua sự kiện
  before_insert/before_update của SQLAlchemy. Hành động sau commit (SSE, Celery) bị bỏ: dữ liệu lịch sử không phát
  sự kiện, không đẩy task.
- Mốc thời gian tính lùi từ thời điểm chạy (`--now` để cố định), theo ngày giờ Việt Nam; giờ trong ngày lấy theo
  ví dụ UTC của kế hoạch. Chạy ngày khác 10/10/2026 thì ngày tháng đổi nhưng số liệu (12 credit, số đơn, số người
  dùng mới tuần này...) giữ nguyên.
- Video của Minh Anh chạy pipeline thật (`python -m dubcore.run <khâu>` bằng venv của adapter theo `--profile`) và
  nhập kết quả bằng `app.core.jobfile_sync` như runner; trạng thái job ghi thẳng. Profile GPU: mỗi khâu ngoài venv
  core chờ GPU còn trống (`--gpu-min-free-mb`, mặc định 9000) và giữ `.cache/gpu.lock`. Phim mẫu 01 chạy r1, r2, r3
  bằng ba adapter TTS (`--run-adapters`, mặc định chọn theo profile) để nghe so sánh.
- Người dùng khác chỉ là dòng CSDL sinh ngẫu nhiên có hạt giống cố định (`--seed`), trừ 3 video đang xếp hàng có
  file đầu vào để worker chạy được.
- Mật khẩu quản trị sinh ngẫu nhiên (hoặc `--admin-password`), in cùng secret TOTP và mã QR ở cuối; không ghi ra file.
- Cuối cùng chạy `python -m app.billing.reconcile --check` và in số liệu Tổng quan để đối chiếu với nghiệm thu F65,
  F67; mã thoát khác 0 khi đối soát lệch.

## Hệ quả

`make seed` (máy dev) và `make seed-docker` (trong container api) dùng chung script. Bản dựng bằng profile dev dùng
adapter mock nên audio là âm thanh giả; máy demo chạy `--profile gpu12` để có giọng thật.

# 0211. Giá trị mặc định của cấu hình server

- Trạng thái: chấp nhận
- Phạm vi: server/app/settings.py

## Bối cảnh

`.env.example` của kế hoạch liệt kê DATABASE_URL, REDIS_URL, API_KEY, SECRET_KEY, PAYMENT_PROVIDER,
PAYMENT_WEBHOOK_SECRET, DUB_PROFILE, GPU_MODE, DUB_TRACE; conventions thêm MIGRATION_DATABASE_URL (role chủ),
DUB_DATA_DIR, DUB_CONFIG. Máy dev có dịch vụ khác ở cổng 5432, 6379 nên mặc định localhost dễ nối nhầm.

## Quyết định

- DATABASE_URL, REDIS_URL mặc định theo tên dịch vụ docker-compose (`postgres:5432`, `redis:6379`); máy dev đặt
  qua scripts/dev-env.sh. MIGRATION_DATABASE_URL thiếu thì dùng DATABASE_URL.
- Thiếu SECRET_KEY: profile dev, cpu_debug dùng khoá dev cố định (cảnh báo một lần); profile khác dừng khi khởi
  động. Thiếu API_KEY thì tắt X-API-Key (mọi khoá trả 401).
- 500 MB và 10 MB tính theo MiB như client_max_body_size của Nginx; mọi giới hạn khác đúng số của kế hoạch và
  đổi được bằng biến môi trường cùng tên trường.
- DUB_PROFILE mặc định gpu12, GPU_MODE local, PAYMENT_PROVIDER simulated, COOKIE_SECURE tự động theo scheme.

## Hệ quả

scripts/dev-env.sh nên export MIGRATION_DATABASE_URL (role dub_owner) để `alembic upgrade head` chạy được không
cần gõ thêm.

# 0990. Nginx giữ Host có cổng và không chuyển hướng POST /api/v1/jobs

- Trạng thái: chấp nhận
- Phạm vi: docker/nginx/default.conf, scripts/docker_smoke.sh

## Bối cảnh

Chạy thử trọn một job qua Nginx của Docker (cổng 18080) lộ ra hai lỗi mà test không bắt được vì test gọi thẳng API:

1. `location /api/v1/jobs/ { proxy_pass ...; }` có dấu `/` cuối. Theo tài liệu Nginx, prefix kết thúc bằng `/` đi
   kèm `proxy_pass` làm request đúng bằng chuỗi đó nhưng thiếu `/` cuối (`POST /api/v1/jobs`, tải video lên) nhận
   301 sang `/api/v1/jobs/`; trình duyệt và curl theo 301 bằng GET nên không tải lên được.
2. `proxy_set_header Host $host` bỏ cổng. API kiểm Origin của request ghi dùng cookie theo host:port (Hợp đồng
   API, Xác thực; `app/auth/origin.py`), nên mọi POST/PUT/PATCH/DELETE từ `http://localhost:18080` bị 403
   `origin_mismatch`. Trên cổng 80 lỗi không lộ ra vì cổng mặc định bị bỏ ở cả hai phía.

## Quyết định

- Đổi prefix thành `location /api/v1/jobs` (không `/` cuối); SSE `/api/v1/jobs/{id}/events` vẫn là location regex
  lồng bên trong, các đường khác của `/api` và `/internal` đi qua location chung.
- Mọi `proxy_set_header Host` dùng `$http_host` (giữ nguyên Host trình duyệt gửi, kể cả cổng), đúng như Vite khi dev
  giữ Host (không bật changeOrigin).
- Thêm `scripts/docker_smoke.sh`: kiểm health có đủ worker rồi chạy trọn một job profile dev qua Nginx bằng curl
  (đăng ký, tải lên, xác nhận nhân vật, duyệt ma trận, duyệt phụ đề, chờ completed, tải video), gửi Origin như
  trình duyệt. Chạy sau mỗi lần dựng lại image.

## Hệ quả

Web trong Docker dùng được ở mọi cổng công bố (18080 trên máy dev, 80 trên máy demo). Không đổi mã server.

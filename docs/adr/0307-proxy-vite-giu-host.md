# 0307. Proxy của Vite giữ nguyên Host, không cắt luồng SSE

- Trạng thái: chấp nhận
- Phạm vi: web/vite.config.ts; lưu ý cho server (kiểm Origin)

## Bối cảnh

Hợp đồng: "Request ghi dùng cookie phải có Origin trùng host"; "Khi dev, Vite chuyển tiếp /api sang API". Proxy
mặc định của Vite (`changeOrigin: true` khi khai bằng chuỗi) đổi Host thành 127.0.0.1:18000 trong khi trình duyệt
gửi Origin http://127.0.0.1:15173, làm request ghi bị từ chối. Luồng SSE và upload 500 MB không được bị cắt bởi timeout.

## Quyết định

- `/api` và `/internal` proxy tới `http://127.0.0.1:${DUB_API_PORT:-18000}` (hoặc `DUB_API_URL`) với
  `changeOrigin: false`, `xfwd: true`, không timeout; đóng request tới API khi trình duyệt ngắt (EventSource.close).
- Dev server ở 127.0.0.1:15173 (strictPort), preview dùng cùng cổng và proxy.

## Hệ quả

Server so Origin với Host (hoặc X-Forwarded-Host) là chạy đúng cả sau Nginx lẫn qua Vite. e2e chạy Vite ở cổng
riêng (`E2E_PORT`, mặc định 15183) và trỏ proxy vào cổng chết để không gọi nhầm API thật.

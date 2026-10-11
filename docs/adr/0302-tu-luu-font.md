# 0302. Font Be Vietnam Pro và JetBrains Mono đóng gói cùng app

- Trạng thái: chấp nhận
- Phạm vi: web/src/main.tsx

## Bối cảnh

Prototype nạp font qua `fonts.googleapis.com`. Hệ thống chỉ chạy trong LAN (yêu cầu phi chức năng về bảo mật) và
trang giới thiệu phải mở được không cần request ngoài; máy demo có thể không có Internet.

## Quyết định

Dùng `@fontsource/be-vietnam-pro` (400, 500, 600, 700) và `@fontsource/jetbrains-mono` (400, 500): Vite đóng gói
file woff2/woff vào `dist/assets`, tách theo bảng chữ (vietnamese, latin-ext, latin) bằng `unicode-range` nên
trình duyệt chỉ tải phần cần.

## Hệ quả

Không có request tới máy chủ font bên ngoài; giao diện hiển thị đúng font cả khi không có mạng ngoài.

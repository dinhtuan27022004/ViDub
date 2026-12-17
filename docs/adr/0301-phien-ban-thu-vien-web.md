# 0301. Phiên bản thư viện của web

- Trạng thái: chấp nhận
- Phạm vi: web/package.json

## Bối cảnh

Kế hoạch chốt React 18 + Vite + TypeScript + Mantine + TanStack Query + react-router v6 + openapi-typescript.
Tại thời điểm dựng (10/2026) bản mới nhất của nhiều thư viện đã yêu cầu React 19 hoặc Node 22, trong khi máy dev
dùng Node 20.20.

## Quyết định

- React 18.3.1; Mantine 8.3.18 (bản cuối hỗ trợ React 18, Mantine 9 bắt buộc React 19).
- react-router-dom 6.30 với data router; bật các cờ `future.v7_*` để hành vi giống v7 và không có cảnh báo.
- TypeScript 5.9 (typescript-eslint cần < 6.1, openapi-typescript 7 cần ^5).
- ESLint 10 (flat config) + typescript-eslint `strictTypeChecked`, eslint-plugin-react-hooks 7 (`recommended-latest`,
  gồm luật của React Compiler), eslint-plugin-react-refresh, eslint-plugin-boundaries 7 (luật `boundaries/dependencies`
  thay cho `element-types` cũ) cộng `no-restricted-imports` chặn `src/user` ↔ `src/admin`.
- Vite 8.3, Playwright 1.64 (chỉ Chromium, trình duyệt ở `.cache/playwright`), Vitest 4.1 cho unit test phần logic
  (Vitest 5 cần Node 22). Gói ghim đúng phiên bản trong package.json, có package-lock.json.

## Hệ quả

- Lên React 19 sau này kéo theo Mantine 9; không nằm trong phiên bản 1.
- Luật hooks của React Compiler khắt khe (không đọc/ghi ref khi render, không setState đồng bộ trong effect):
  trang mới phải tuân theo để `npm run lint` qua.

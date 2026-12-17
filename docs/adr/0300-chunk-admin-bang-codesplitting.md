# 0300. Chunk khu quản trị: `codeSplitting.groups` của Vite 8 thay cho `manualChunks`

- Trạng thái: chấp nhận
- Phạm vi: web/vite.config.ts, web/src/router.tsx, web/src/admin, web/scripts/check-bundle.mjs

## Bối cảnh

Thiết kế hệ thống yêu cầu khu quản trị `/admin/*` là "chunk nạp lười riêng" và "frontend người dùng không chứa
mã quản trị"; nhiệm vụ ghi dùng `manualChunks`. Vite 8 build bằng Rolldown: `output.manualChunks` chỉ còn để
tương thích (deprecated), cách chuẩn là `output.codeSplitting.groups`. Mặc định một group kéo theo mọi phụ thuộc
của module nó bắt (`includeDependenciesRecursively: true`), có thể kéo React, Mantine vào chunk admin và làm
chunk chính phải import chunk admin.

## Quyết định

- Route `/admin/*` là một route nạp lười (`lazy` của react-router) trỏ tới `src/admin/AdminApp.tsx`; cây route con
  của khu quản trị (`<Routes>`) nằm trong chunk đó.
- `build.rolldownOptions.output.codeSplitting.groups` có group `admin` bắt `src/admin/**` và `src/api/admin.ts`
  (API riêng của khu quản trị), `includeDependenciesRecursively: false`. Thêm hai group `vendor-react`,
  `vendor-mantine` cho thư viện trang nào cũng tải.
- `npm run build` chạy thêm `scripts/check-bundle.mjs`: đọc `dist/.vite/manifest.json`, khẳng định có đúng một
  chunk `admin`, chunk đó chỉ được import động, và các chunk tải ban đầu không chứa chuỗi chỉ có ở mã quản trị.
- Trang người dùng cũng nạp lười theo từng route để bundle ban đầu nhỏ.

## Hệ quả

- Thêm trang quản trị: chỉ cần đặt file trong `src/admin` và khai route trong `AdminApp.tsx`; group tự gom.
- Nếu ai đó import `src/admin` từ chỗ khác, ESLint boundaries chặn và build cũng báo lỗi qua check-bundle.

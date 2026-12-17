import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/500.css';
import '@fontsource/be-vietnam-pro/600.css';
import '@fontsource/be-vietnam-pro/700.css';
import '@fontsource/be-vietnam-pro/800.css';
import '@fontsource/be-vietnam-pro/900.css';
import '@fontsource/jetbrains-mono/400.css';
import '@fontsource/jetbrains-mono/500.css';
import '@fontsource/jetbrains-mono/700.css';
import '@mantine/core/styles.layer.css';
import './shared/styles/global.css';

import { localStorageColorSchemeManager, MantineProvider } from '@mantine/core';
import { QueryClientProvider } from '@tanstack/react-query';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { RouterProvider } from 'react-router-dom';

import { setUnauthorizedHandler } from '@/api/client';
import { queryClient } from '@/api/queryClient';
import { loginPathFor, routeArea } from '@/shared/routes';
import { cssVariablesResolver, theme } from '@/shared/theme/theme';

import { createAppRouter } from './router';

const router = createAppRouter();

/** Giao diện sáng/tối: mặc định theo máy, lựa chọn của người dùng lưu ở localStorage (khoá `vidub-theme`). */
const colorSchemeManager = localStorageColorSchemeManager({ key: 'vidub-theme' });

/**
 * Sau khi triển khai bản mới, tab đang mở vẫn trỏ tới chunk JS có tên băm cũ (đã bị thay): nạp trang con (Duyệt phụ
 * đề, khu quản trị...) thì lỗi. Vite phát 'vite:preloadError' khi đó: tải lại một lần để lấy index.html mới. Cờ trong
 * sessionStorage (hết hạn sau 10 giây) chặn vòng lặp tải lại nếu lỗi do nguyên nhân khác.
 */
window.addEventListener('vite:preloadError', (event) => {
  const KEY = 'vidub:reloaded-for-chunk';
  try {
    const last = Number(window.sessionStorage.getItem(KEY) ?? '0');
    if (Date.now() - last < 10_000) return;
    window.sessionStorage.setItem(KEY, String(Date.now()));
  } catch {
    // sessionStorage bị chặn: vẫn tải lại một lần.
  }
  event.preventDefault();
  window.location.reload();
});

/**
 * PWA: đăng ký public/sw.js để cài được lên màn hình chính điện thoại. Service worker chỉ cần HTTPS hoặc localhost;
 * lỗi đăng ký (trình duyệt chặn, chế độ riêng tư) không ảnh hưởng gì tới ứng dụng.
 */
if ('serviceWorker' in navigator && window.isSecureContext) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => undefined);
  });
}

/**
 * Phiên hết hạn hoặc bị thu hồi giữa chừng (API trả 401 UNAUTHORIZED): chuyển sang trang đăng nhập của đúng khu,
 * giữ đường quay lại, rồi bỏ cache của phiên cũ. Trang công khai và trang đăng nhập không bị chuyển.
 */
let redirecting = false;
setUnauthorizedHandler(() => {
  const { pathname, search, hash } = window.location;
  const area = routeArea(pathname);
  if (redirecting || area === 'public' || area === 'admin-login') return;
  redirecting = true;
  const target = loginPathFor(area === 'admin' ? 'admin' : 'user', `${pathname}${search}${hash}`);
  void router.navigate(target, { replace: true }).finally(() => {
    queryClient.clear();
    redirecting = false;
  });
});

const container = document.getElementById('root');
if (!container) throw new Error('Thiếu phần tử #root trong index.html');

createRoot(container).render(
  <StrictMode>
    <MantineProvider
      theme={theme}
      cssVariablesResolver={cssVariablesResolver}
      colorSchemeManager={colorSchemeManager}
      defaultColorScheme="auto"
    >
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} future={{ v7_startTransition: true }} />
      </QueryClientProvider>
    </MantineProvider>
  </StrictMode>,
);

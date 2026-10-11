import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/500.css';
import '@fontsource/be-vietnam-pro/600.css';
import '@fontsource/be-vietnam-pro/700.css';
import '@fontsource/jetbrains-mono/400.css';
import '@fontsource/jetbrains-mono/500.css';
import '@mantine/core/styles.layer.css';
import './shared/styles/global.css';

import { MantineProvider } from '@mantine/core';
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
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} forceColorScheme="light">
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} future={{ v7_startTransition: true }} />
      </QueryClientProvider>
    </MantineProvider>
  </StrictMode>,
);

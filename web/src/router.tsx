/**
 * Bảng route của app: một bản build, hai cây route tách nhau (docs/spec/07-…-01-thành-phần.md).
 * - Cây người dùng (src/user): /, /login, /home, /jobs, /jobs/new, /jobs/:jobId(+/speakers|address|editor|result),
 *   /voices, /credits.
 * - Khu quản trị (src/admin): /admin/* nạp lười thành chunk "admin" riêng.
 * - Trang công khai (src/public): /eval/:setId.
 * - Đường cũ /system và /eval tự chuyển sang /admin/system và /admin/eval (F64).
 */
import { createBrowserRouter, Navigate, type RouteObject } from 'react-router-dom';

import { RouteErrorPage } from '@/shared/components/RouteErrorPage';
import { paths, routePatterns } from '@/shared/routes';

import { RootFallback, RootLayout } from './RootLayout';
import { userAppRoute, userNotFoundRoute, userPublicRoutes } from './user/routes';

export const routes: RouteObject[] = [
  {
    id: 'root',
    element: <RootLayout />,
    HydrateFallback: RootFallback,
    errorElement: <RouteErrorPage />,
    children: [
      ...userPublicRoutes,
      userAppRoute,
      {
        path: routePatterns.mos,
        lazy: async () => ({ Component: (await import('./public/MosPage')).MosPage }),
      },
      {
        path: `${routePatterns.adminRoot}/*`,
        lazy: async () => ({ Component: (await import('./admin/AdminApp')).AdminApp }),
      },
      { path: routePatterns.legacySystem, element: <Navigate to={paths.admin.system} replace /> },
      { path: routePatterns.legacyEval, element: <Navigate to={paths.admin.eval} replace /> },
      userNotFoundRoute,
    ],
  },
];

export function createAppRouter() {
  return createBrowserRouter(routes, {
    future: {
      v7_fetcherPersist: true,
      v7_normalizeFormMethod: true,
      v7_partialHydration: true,
      v7_relativeSplatPath: true,
      v7_skipActionErrorRevalidation: true,
    },
  });
}

export type AppRouter = ReturnType<typeof createAppRouter>;

/**
 * Cây route của ứng dụng người dùng (docs/spec/05-chức-năng-trang-web--02-màn-hình.md). Mỗi trang nạp lười
 * thành chunk riêng; khu người dùng được bảo vệ bởi RequireUser và nằm trong AppShell.
 */
import type { RouteObject } from 'react-router-dom';

import { routePatterns } from '@/shared/routes';

import { RequireUser } from './auth/RequireUser';
import { AppShell } from './components/AppShell';

/** Trang công khai của khu người dùng: giới thiệu và đăng nhập. */
export const userPublicRoutes: RouteObject[] = [
  {
    path: routePatterns.landing,
    lazy: async () => ({ Component: (await import('./pages/HomePage')).HomePage }),
  },
  {
    path: routePatterns.login,
    lazy: async () => ({ Component: (await import('./pages/LoginPage')).LoginPage }),
  },
];

/** Trang cần đăng nhập, trong khung có thanh trên cùng. */
export const userAppRoute: RouteObject = {
  element: (
    <RequireUser>
      <AppShell />
    </RequireUser>
  ),
  children: [
    {
      path: routePatterns.home,
      lazy: async () => ({ Component: (await import('./pages/DashboardPage')).DashboardPage }),
    },
    {
      path: routePatterns.jobs,
      lazy: async () => ({ Component: (await import('./pages/JobsPage')).JobsPage }),
    },
    {
      path: routePatterns.jobNew,
      lazy: async () => ({ Component: (await import('./pages/JobUploadPage')).JobUploadPage }),
    },
    {
      path: routePatterns.job,
      lazy: async () => ({ Component: (await import('./pages/JobUploadPage')).JobUploadPage }),
    },
    {
      path: routePatterns.jobSpeakers,
      lazy: async () => ({ Component: (await import('./pages/SpeakersPage')).SpeakersPage }),
    },
    {
      path: routePatterns.jobAddress,
      lazy: async () => ({ Component: (await import('./pages/AddressPage')).AddressPage }),
    },
    {
      path: routePatterns.jobEditor,
      lazy: async () => ({ Component: (await import('./pages/EditorPage')).EditorPage }),
    },
    {
      path: routePatterns.jobResult,
      lazy: async () => ({ Component: (await import('./pages/ResultPage')).ResultPage }),
    },
    {
      path: routePatterns.voices,
      lazy: async () => ({ Component: (await import('./pages/VoicesPage')).VoicesPage }),
    },
    {
      path: routePatterns.credits,
      lazy: async () => ({ Component: (await import('./pages/CreditsPage')).CreditsPage }),
    },
  ],
};

/** Đường dẫn không khớp trang nào. */
export const userNotFoundRoute: RouteObject = {
  path: '*',
  lazy: async () => ({ Component: (await import('./pages/NotFoundPage')).NotFoundPage }),
};

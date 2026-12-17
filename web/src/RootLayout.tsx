import { Outlet, ScrollRestoration } from 'react-router-dom';

import { LoadingState } from '@/shared/components/LoadingState';

/** Gốc của mọi trang: cuộn về đầu khi đổi trang (giữ vị trí khi bấm Quay lại). */
export function RootLayout() {
  return (
    <>
      <ScrollRestoration />
      <Outlet />
    </>
  );
}

/** Hiện trong lúc nạp phần mã của trang đầu tiên. */
export function RootFallback() {
  return <LoadingState label="Đang mở…" />;
}

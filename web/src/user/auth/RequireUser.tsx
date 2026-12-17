import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';

import { isApiError } from '@/api/client';
import { ErrorState } from '@/shared/components/ErrorState';
import { LoadingState } from '@/shared/components/LoadingState';
import { loginPathFor } from '@/shared/routes';

import { useMe } from './useMe';
import classes from './RequireUser.module.css';

/**
 * Chặn khu người dùng khi chưa đăng nhập: GET /api/v1/auth/me trả 401 thì chuyển sang /login kèm ?next= để
 * quay lại đúng trang sau khi đăng nhập (F41).
 */
export function RequireUser({ children }: { children: ReactNode }) {
  const me = useMe();
  const location = useLocation();

  if (isApiError(me.error) && me.error.status === 401) {
    return <Navigate to={loginPathFor('user', `${location.pathname}${location.search}${location.hash}`)} replace />;
  }
  // Đã có phiên: lỗi tạm thời khi hỏi lại (mất mạng) không làm mất trang đang mở.
  if (me.data) return <>{children}</>;
  if (me.isError) {
    return (
      <div className={classes.center}>
        <ErrorState error={me.error} onRetry={() => void me.refetch()} />
      </div>
    );
  }
  return (
    <div className={classes.center}>
      <LoadingState />
    </div>
  );
}

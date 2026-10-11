import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';

import { isApiError } from '@/api/client';
import { ErrorState } from '@/shared/components/ErrorState';
import { LoadingState } from '@/shared/components/LoadingState';
import { loginPathFor } from '@/shared/routes';

import classes from './RequireAdmin.module.css';
import { useAdminMe } from './useAdminMe';

/**
 * Chặn khu quản trị khi chưa có phiên quản trị: GET /api/v1/admin/auth/me trả 401 (không có admin_session)
 * hoặc 403 (phiên người dùng thường) thì chuyển sang /admin/login kèm ?next= (F60). Mọi quyền vẫn do API kiểm.
 */
export function RequireAdmin({ children }: { children: ReactNode }) {
  const me = useAdminMe();
  const location = useLocation();

  if (isApiError(me.error) && (me.error.status === 401 || me.error.status === 403)) {
    return <Navigate to={loginPathFor('admin', `${location.pathname}${location.search}${location.hash}`)} replace />;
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

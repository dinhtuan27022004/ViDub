import { Button } from '@mantine/core';
import type { ReactNode } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';

import { isApiError } from '@/api/client';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconShield } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { loginPathFor, paths } from '@/shared/routes';

import classes from './RequireAdmin.module.css';
import { useAdminMe } from './useAdminMe';

/**
 * Chặn khu quản trị khi chưa có phiên quản trị (F60): GET /api/v1/admin/auth/me trả 401 (không có admin_session
 * hoặc hết hạn) thì chuyển sang /admin/login kèm ?next=; 403 (đang đăng nhập bằng tài khoản người dùng) thì báo
 * chưa có quyền, kèm lối đăng nhập bằng tài khoản quản trị. Mọi quyền vẫn do API kiểm.
 */
export function RequireAdmin({ children }: { children: ReactNode }) {
  const me = useAdminMe();
  const location = useLocation();
  const here = `${location.pathname}${location.search}${location.hash}`;

  if (isApiError(me.error) && me.error.status === 401) {
    return <Navigate to={loginPathFor('admin', here)} replace />;
  }
  if (isApiError(me.error) && me.error.status === 403) {
    return (
      <div className={classes.center}>
        <EmptyState
          role="alert"
          iconTone="danger"
          icon={<IconShield size={24} />}
          title="Bạn chưa có quyền vào khu quản trị"
          description="Tài khoản đang đăng nhập là tài khoản người dùng. Bạn đăng nhập bằng tài khoản quản trị để tiếp tục."
          actions={
            <>
              <Button component={Link} to={loginPathFor('admin', here)}>
                Đăng nhập quản trị
              </Button>
              <Button component={Link} to={paths.home} variant="default">
                Về trang người dùng
              </Button>
            </>
          }
        />
      </div>
    );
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

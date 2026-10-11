import { AuthLayout, AuthLead, AuthTitle } from '@/shared/components/AuthLayout';
import { IconShield } from '@/shared/components/icons';
import { LogoMark } from '@/shared/components/Logo';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import classes from './AdminLoginPage.module.css';

/**
 * /admin/login — Đăng nhập quản trị (F60, F68): email, mật khẩu và mã xác thực 6 số bắt buộc; tài khoản người dùng
 * bị từ chối; phiên 8 giờ. Form dùng adminLogin() trong src/api/admin.ts (prototype AdminLogin.dc.html).
 */
export function AdminLoginPage() {
  usePageTitle('Đăng nhập quản trị');
  return (
    <AuthLayout
      labelledBy="admin-auth-title"
      aside={
        <>
          <div className={classes.brand}>
            <span className={classes.wordmark}>
              <LogoMark />
              <span>Lồng Tiếng Việt</span>
            </span>
            <span className={classes.badge}>
              <IconShield size={12} />
              Khu quản trị
            </span>
          </div>
          <AuthLead>Trang riêng cho nhóm vận hành, tách khỏi trang của người dùng.</AuthLead>
        </>
      }
    >
      <AuthTitle id="admin-auth-title">Đăng nhập khu quản trị</AuthTitle>
    </AuthLayout>
  );
}

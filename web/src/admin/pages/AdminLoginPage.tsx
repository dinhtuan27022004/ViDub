import { Navigate, Link, useSearchParams } from 'react-router-dom';

import { AuthLayout, AuthLead, AuthTitle } from '@/shared/components/AuthLayout';
import { IconChevronLeft, IconShield, IconShieldCheck } from '@/shared/components/icons';
import { LogoMark } from '@/shared/components/Logo';
import { useHealth } from '@/shared/hooks/useHealth';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { NEXT_PARAM, paths, safeNextPath } from '@/shared/routes';

import { useAdminMe } from '../auth/useAdminMe';
import { AdminLoginForm } from '../components/Login/AdminLoginForm';

import classes from './AdminLoginPage.module.css';

const HEALTH_LABEL = {
  ok: 'Hệ thống sẵn sàng',
  degraded: 'Hệ thống đang chậm',
  down: 'Hệ thống đang gặp sự cố',
} as const;

/**
 * /admin/login — Đăng nhập quản trị (F60, F68; prototype AdminLogin.dc.html): email, mật khẩu và mã xác thực 6 số
 * bắt buộc; sai 3 lần liên tiếp thì chờ 1 phút; tài khoản người dùng bị từ chối; phiên 8 giờ. Đã có phiên quản
 * trị thì vào thẳng trang trong ?next= (hoặc Tổng quan).
 */
export function AdminLoginPage() {
  usePageTitle('Đăng nhập quản trị');
  const [searchParams] = useSearchParams();
  const nextPath = safeNextPath(searchParams.get(NEXT_PARAM), 'admin');
  const me = useAdminMe();
  const health = useHealth();

  if (me.data) return <Navigate to={nextPath} replace />;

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
          <div className={classes.side}>
            {health.status !== 'unknown' ? (
              <span className={classes.health} data-status={health.status}>
                <span aria-hidden="true" className={classes.healthDot} />
                {HEALTH_LABEL[health.status]}
              </span>
            ) : null}
            <p className={classes.sideNote}>
              Người tham gia khảo sát giọng lồng tiếng không cần đăng nhập, họ chỉ cần mở link khảo sát được chia
              sẻ.
            </p>
          </div>
          <div className={classes.userLink}>
            <span>Bạn không phải quản trị viên?</span>
            <Link to={paths.login} className={classes.backLink}>
              <IconChevronLeft size={16} />
              Về trang người dùng
            </Link>
          </div>
        </>
      }
    >
      <div className={classes.titleRow}>
        <span aria-hidden="true" className={classes.titleIcon}>
          <IconShieldCheck size={22} />
        </span>
        <AuthTitle id="admin-auth-title">Đăng nhập khu quản trị</AuthTitle>
      </div>
      <p className={classes.lead}>Bạn cần email quản trị, mật khẩu và mã xác thực 6 số trên điện thoại.</p>
      <AdminLoginForm nextPath={nextPath} />
    </AuthLayout>
  );
}

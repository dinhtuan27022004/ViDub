import { Navigate, Link, useSearchParams } from 'react-router-dom';

import { AuthLayout, AuthLead, AuthTitle, BrandLogo } from '@/shared/components/AuthLayout';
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
 * trị thì vào thẳng trang trong ?next= (hoặc Tổng quan). Giao diện theo prototype AdminLoginGold.dc.html: dải sọc
 * cảnh báo, ảnh nền mờ ở cột trái, luôn nền tối.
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
      variant="admin"
      labelledBy="admin-auth-title"
      aside={
        <>
          <div className={classes.brand}>
            <BrandLogo />
            <span className={classes.badge}>
              <ShieldIcon />
              Khu quản trị
            </span>
          </div>
          <AuthLead>Trang riêng cho nhóm vận hành, tách khỏi trang của người dùng.</AuthLead>
          <div className={classes.side}>
            {health.status !== 'unknown' ? (
              <span role="status" className={classes.health} data-status={health.status}>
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
              <ChevronLeftIcon />
              Về trang người dùng
            </Link>
          </div>
        </>
      }
    >
      <div className={classes.heading}>
        <div className={classes.titleRow}>
          <span aria-hidden="true" className={classes.titleIcon}>
            <ShieldCheckIcon />
          </span>
          <AuthTitle id="admin-auth-title">Đăng nhập khu quản trị</AuthTitle>
        </div>
        <p className={classes.lead}>Bạn cần email quản trị, mật khẩu và mã xác thực 6 số trên điện thoại.</p>
      </div>
      <AdminLoginForm nextPath={nextPath} />
    </AuthLayout>
  );
}

function ShieldIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z" />
    </svg>
  );
}

function ShieldCheckIcon() {
  return (
    <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z" />
      <path d="M8.5 12l2.5 2.5 4.5-5" />
    </svg>
  );
}

function ChevronLeftIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M15 6l-6 6 6 6" />
    </svg>
  );
}

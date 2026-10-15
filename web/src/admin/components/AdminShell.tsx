import type { ReactNode } from 'react';
import { Link, Outlet, useLocation } from 'react-router-dom';

import { initials } from '@/shared/format';
import { IconCredit, IconGrid, IconHeadphones, IconServer, IconShield, IconUsers } from '@/shared/components/icons';
import { Logo } from '@/shared/components/Logo';
import { ThemeToggle } from '@/shared/components/ThemeToggle';
import { paths } from '@/shared/routes';

import { useAdminLogout, useAdminMe } from '../auth/useAdminMe';

import classes from './AdminShell.module.css';

interface AdminNavItem {
  to: string;
  label: string;
  icon: ReactNode;
}

const NAV: readonly AdminNavItem[] = [
  { to: paths.admin.dashboard, label: 'Tổng quan', icon: <IconGrid size={22} strokeWidth={1.9} /> },
  { to: paths.admin.users, label: 'Người dùng', icon: <IconUsers size={22} strokeWidth={1.9} /> },
  { to: paths.admin.billing, label: 'Credit và giao dịch', icon: <IconCredit size={22} strokeWidth={1.9} /> },
  { to: paths.admin.eval, label: 'Khảo sát chất lượng', icon: <IconHeadphones size={22} strokeWidth={1.9} /> },
  { to: paths.admin.system, label: 'Hệ thống', icon: <IconServer size={22} strokeWidth={1.9} /> },
];

function isActive(pathname: string, to: string): 'page' | 'true' | undefined {
  if (pathname === to) return 'page';
  if (to !== paths.admin.dashboard && pathname.startsWith(`${to}/`)) return 'true';
  return undefined;
}

/**
 * Khung khu quản trị theo prototype "Đỏ nhung": thanh bên 280px nền mặt thẻ với logo "Lồng Tiếng Việt · Quản trị",
 * nhãn "Khu quản trị", 5 mục (mục đang mở nền đỏ nhạt, chữ đỏ đậm, vạch trái 4px), cuối thanh là người đang đăng
 * nhập, nút sáng/tối và Đăng xuất; thanh bên dính theo khi cuộn. Nội dung rộng tối đa 1400px. Màn hình hẹp thì thanh
 * bên thành thanh trên gọn, 5 mục cuộn ngang.
 */
export function AdminShell() {
  const { pathname } = useLocation();
  const me = useAdminMe();
  const logout = useAdminLogout();
  const name = me.data?.user.display_name ?? '';
  const email = me.data?.user.email;

  return (
    <div className={classes.shell}>
      <aside aria-label="Thanh điều hướng quản trị" className={classes.sidebar}>
        <div className={classes.brand}>
          <Logo to={paths.admin.dashboard} label="Lồng Tiếng Việt · Quản trị" size="sm" className={classes.logo} />
          <span className={classes.areaBadge}>
            <IconShield size={13} strokeWidth={2.2} />
            Khu quản trị
          </span>
        </div>
        <nav aria-label="Trang quản trị" className={classes.nav}>
          {NAV.map((item) => {
            const current = isActive(pathname, item.to);
            return (
              <Link
                key={item.to}
                to={item.to}
                aria-current={current}
                className={classes.navItem}
                data-active={current ? true : undefined}
              >
                {item.icon}
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div aria-hidden="true" className={classes.spacer} />
        <div className={classes.account}>
          <span className={classes.person}>
            <span aria-hidden="true" className={classes.avatar}>
              {initials(name)}
            </span>
            <span className={classes.names}>
              <span className={classes.name}>{name}</span>
              {email ? <span className={classes.email}>{email}</span> : null}
            </span>
          </span>
          <span className={classes.accountActions}>
            <ThemeToggle />
            <button
              type="button"
              className={classes.logout}
              onClick={() => logout.mutate()}
              disabled={logout.isPending}
            >
              Đăng xuất
            </button>
          </span>
          {logout.isError ? (
            <span role="alert" className={classes.logoutError}>
              Chưa đăng xuất được, bạn thử lại nhé.
            </span>
          ) : null}
        </div>
      </aside>
      <div className={classes.content}>
        <main className={classes.main}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}

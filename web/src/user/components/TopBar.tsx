import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';

import { balanceQuery } from '@/api/queries';
import { formatNumber, initials } from '@/shared/format';
import { IconCredit, IconPlus } from '@/shared/components/icons';
import { Logo } from '@/shared/components/Logo';
import { paths } from '@/shared/routes';

import { useLogout, useMe } from '../auth/useMe';

import classes from './TopBar.module.css';

interface NavItemProps {
  to: string;
  /** Mục cũng sáng khi mở trang con (ví dụ /jobs/job_7k2m9qxa/editor thuộc "Dự án của tôi"). */
  section?: string;
  children: ReactNode;
}

function NavItem({ to, section, children }: NavItemProps) {
  const { pathname } = useLocation();
  const exact = pathname === to;
  const inSection = !exact && section !== undefined && pathname.startsWith(`${section}/`);
  const current = exact ? 'page' : inSection ? 'true' : undefined;
  return (
    <Link to={to} aria-current={current} className={classes.navItem} data-active={current ? true : undefined}>
      {children}
    </Link>
  );
}

/**
 * Thanh trên cùng của khu người dùng theo prototype: logo về Trang chủ, menu Dự án của tôi, Giọng đọc, Credit,
 * chip số dư có nút + mở /credits, tên người dùng và Đăng xuất. Không có chấm trạng thái, không có liên kết
 * vào khu quản trị hay khảo sát.
 */
export function TopBar() {
  const me = useMe();
  const balance = useQuery(balanceQuery());
  const logout = useLogout();
  const balanceValue = balance.data?.balance ?? me.data?.credits.balance ?? null;
  const balanceLabel = balanceValue === null ? '…' : formatNumber(balanceValue);
  const name = me.data?.display_name ?? '';

  return (
    <header className={classes.header}>
      <div className={classes.inner}>
        <Logo to={paths.home} title="Về trang chủ" />
        <nav aria-label="Điều hướng chính" className={classes.nav}>
          <NavItem to={paths.jobs} section={paths.jobs}>
            Dự án của tôi
          </NavItem>
          <NavItem to={paths.voices}>Giọng đọc</NavItem>
          <NavItem to={paths.credits}>Credit</NavItem>
        </nav>
        <div className={classes.account}>
          <Link
            to={paths.credits}
            className={classes.balance}
            aria-label={balanceValue === null ? 'Số dư credit. Nạp credit' : `Số dư ${balanceLabel} credit. Nạp credit`}
          >
            <IconCredit className={classes.coin} />
            <span className="vd-num">{balanceLabel}</span>
            <span aria-hidden="true" className={classes.plus}>
              <IconPlus size={16} strokeWidth={2.5} />
            </span>
          </Link>
          <span className={classes.user}>
            <span aria-hidden="true" className={classes.avatar}>
              {initials(name)}
            </span>
            {name}
          </span>
          <button
            type="button"
            className={classes.logout}
            onClick={() => logout.mutate()}
            disabled={logout.isPending}
          >
            Đăng xuất
          </button>
          {logout.isError ? (
            <span role="alert" className={classes.logoutError}>
              Chưa đăng xuất được, bạn thử lại nhé.
            </span>
          ) : null}
        </div>
      </div>
    </header>
  );
}

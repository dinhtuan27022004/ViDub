import { Menu } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';

import { balanceQuery } from '@/api/queries';
import { formatNumber, initials } from '@/shared/format';
import { IconPlus } from '@/shared/components/icons';
import { Logo } from '@/shared/components/Logo';
import { ThemeToggle } from '@/shared/components/ThemeToggle';
import { paths } from '@/shared/routes';

import { useLogout, useMe } from '../auth/useMe';

import classes from './TopBar.module.css';

/** Thời gian chip "+N" bay lên khi số dư tăng (khớp keyframes gain trong TopBar.module.css). */
const GAIN_MS = 1600;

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

/** Đồng xu trong chip số dư (nền gradient đỏ, ký hiệu tiền nét trắng) theo prototype. */
function CoinMark() {
  return (
    <span aria-hidden="true" className={classes.coin}>
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" focusable="false">
        <path d="M12 6v12M8 10h6a2 2 0 0 1 0 4H9" />
      </svg>
    </span>
  );
}

/**
 * Số dư đang hiện và chip "+N" khi số dư vừa tăng (nạp credit xong, được hoàn credit): số nảy nhẹ, chip bay lên rồi
 * mờ dần. Lần nạp đầu tiên (từ chưa có số) không tính là tăng.
 */
function useBalanceGain(value: number | null): { gain: number | null; gainKey: number } {
  const previous = useRef<number | null>(value);
  const [state, setState] = useState<{ gain: number | null; gainKey: number }>({ gain: null, gainKey: 0 });
  useEffect(() => {
    const before = previous.current;
    previous.current = value;
    if (before === null || value === null || value <= before) return undefined;
    setState((s) => ({ gain: value - before, gainKey: s.gainKey + 1 }));
    const timer = setTimeout(() => setState((s) => ({ ...s, gain: null })), GAIN_MS);
    return () => clearTimeout(timer);
  }, [value]);
  return state;
}

/**
 * Thanh trên cùng của khu người dùng theo prototype "Đỏ nhung": logo về Trang chủ, menu Dự án của tôi, Giọng đọc,
 * Credit, nút sáng/tối, chip số dư (đồng xu, số, nút + mở /credits), avatar, tên người dùng và Đăng xuất. Không có
 * chấm trạng thái, không có liên kết vào khu quản trị hay khảo sát. Điện thoại: hàng trên là logo, nút sáng/tối, số
 * dư và avatar (bấm mở menu có tên và Đăng xuất); hàng dưới là menu chính cuộn ngang.
 */
export function TopBar() {
  const me = useMe();
  const balance = useQuery(balanceQuery());
  const logout = useLogout();
  const balanceValue = balance.data?.balance ?? me.data?.credits.balance ?? null;
  const balanceLabel = balanceValue === null ? '…' : formatNumber(balanceValue);
  const name = me.data?.display_name ?? '';
  const { gain, gainKey } = useBalanceGain(balanceValue);

  return (
    <header className={classes.header}>
      <div className={classes.inner}>
        <Logo to={paths.home} title="Về trang chủ" className={classes.logo} />
        <nav aria-label="Điều hướng chính" className={classes.nav}>
          <NavItem to={paths.jobs} section={paths.jobs}>
            Dự án của tôi
          </NavItem>
          <NavItem to={paths.voices}>Giọng đọc</NavItem>
          <NavItem to={paths.credits}>Credit</NavItem>
        </nav>
        <div className={classes.account}>
          <ThemeToggle />
          <Link
            to={paths.credits}
            className={classes.balance}
            aria-label={balanceValue === null ? 'Số dư credit. Nạp credit' : `Số dư ${balanceLabel} credit. Nạp credit`}
          >
            <CoinMark />
            <span key={gainKey} className={gainKey > 0 ? `vd-num ${classes.amount} ${classes.bump}` : `vd-num ${classes.amount}`}>
              {balanceLabel}
            </span>
            <span aria-hidden="true" className={classes.plus}>
              <IconPlus size={18} strokeWidth={2.6} />
            </span>
            {gain !== null ? (
              <span key={`gain-${gainKey}`} aria-hidden="true" className={classes.gain}>
                +{formatNumber(gain)}
              </span>
            ) : null}
          </Link>
          <span className={classes.user}>
            <span aria-hidden="true" className={classes.avatar}>
              {initials(name)}
            </span>
            <strong className={classes.userName}>{name}</strong>
          </span>
          <button
            type="button"
            className={classes.logout}
            onClick={() => logout.mutate()}
            disabled={logout.isPending}
          >
            Đăng xuất
          </button>
          {/* Điện thoại: tên và Đăng xuất gom vào menu mở từ avatar (CSS ẩn hai mục trên, hiện nút này). */}
          <Menu position="bottom-end" withinPortal>
            <Menu.Target>
              <button type="button" className={classes.accountMenu} aria-label={`Tài khoản ${name}`}>
                <span aria-hidden="true" className={classes.avatar}>
                  {initials(name)}
                </span>
              </button>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Label>{name}</Menu.Label>
              <Menu.Item onClick={() => logout.mutate()} disabled={logout.isPending}>
                Đăng xuất
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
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

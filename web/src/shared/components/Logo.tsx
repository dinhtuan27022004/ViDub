import { Link } from 'react-router-dom';

import classes from './Logo.module.css';

/** Biểu tượng hai bóng thoại của Lồng Tiếng Việt (28×28). */
export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" fill="none" aria-hidden="true" focusable="false">
      <path d="M5 3h11a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H10l-4 3.5V15H5a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3z" fill="#2348C9" />
      <path
        d="M12 10h11a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3h-1v3.5L18 23h-6a3 3 0 0 1-3-3v-7a3 3 0 0 1 3-3z"
        fill="#FFFFFF"
        stroke="#14171C"
        strokeWidth="1.75"
        strokeLinejoin="round"
      />
      <path d="M13.5 15.5v2M16 13.5v6M18.5 14.5v4M21 15.5v2" stroke="#14171C" strokeWidth="1.75" strokeLinecap="round" />
    </svg>
  );
}

export interface LogoProps {
  /** Đích khi bấm logo. */
  to: string;
  /** Chữ cạnh biểu tượng; khu quản trị ghi "Lồng Tiếng Việt · Quản trị". */
  label?: string;
  /** title của liên kết, ví dụ "Về trang chủ". */
  title?: string;
  size?: 'md' | 'sm';
}

/** Logo kèm tên app, là liên kết (thanh trên cùng, thanh bên, thẻ đăng nhập). */
export function Logo({ to, label = 'Lồng Tiếng Việt', title, size = 'md' }: LogoProps) {
  return (
    <Link to={to} title={title} className={classes.logo} data-size={size}>
      <LogoMark />
      <span>{label}</span>
    </Link>
  );
}

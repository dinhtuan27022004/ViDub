import { Link } from 'react-router-dom';

import classes from './Logo.module.css';

/**
 * Biểu tượng hai bóng thoại của Lồng Tiếng Việt theo prototype "Đỏ nhung": bóng sau màu đỏ chủ đạo, bóng trước nền
 * mặt thẻ viền màu chữ có sóng âm (tự đổi theo giao diện sáng/tối); `onDark` cho trang luôn nền tối.
 */
export function LogoMark({ size = 36, onDark = false }: { size?: number; onDark?: boolean }) {
  const face = onDark ? '#0B0B0F' : 'var(--vd-color-surface)';
  const ink = onDark ? '#FFFFFF' : 'var(--vd-color-text)';
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <rect x="2" y="4" width="20" height="15" rx="4" fill="var(--vd-color-primary)" />
      <path d="M7 19l-2 5 6-5" fill="var(--vd-color-primary)" />
      <rect x="12" y="11" width="18" height="14" rx="4" fill={face} stroke={ink} strokeWidth="1.8" />
      <path d="M17 15v6M20 13.5v9M23 16v4M26 17v2" stroke={ink} strokeWidth="1.8" strokeLinecap="round" />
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
  /** md: thanh trên cùng (chữ 21px); sm: thanh bên quản trị, thẻ đăng nhập (chữ 19px). */
  size?: 'md' | 'sm';
  /** Chữ trắng trên nền luôn tối (trang công khai điện ảnh). */
  onDark?: boolean;
  className?: string;
}

/** Logo kèm tên app, là liên kết (thanh trên cùng, thanh bên, thẻ đăng nhập). */
export function Logo({ to, label = 'Lồng Tiếng Việt', title, size = 'md', onDark = false, className }: LogoProps) {
  return (
    <Link
      to={to}
      title={title}
      className={className ? `${classes.logo} ${className}` : classes.logo}
      data-size={size}
      data-on-dark={onDark || undefined}
    >
      <LogoMark size={size === 'sm' ? 34 : 36} onDark={onDark} />
      <span>{label}</span>
    </Link>
  );
}

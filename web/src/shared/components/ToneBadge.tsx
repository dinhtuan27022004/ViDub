import type { ReactNode } from 'react';

import type { Tone } from '../theme/tokens';

import classes from './ToneBadge.module.css';

export interface ToneBadgeProps {
  tone?: Tone;
  children: ReactNode;
  /** Chấm tròn trước chữ (nhãn trạng thái); live: chấm nhấp nháy (đang chạy). */
  dot?: boolean | 'live';
  /** sm: nhãn nhỏ trong ô bảng, cạnh tiêu đề (mặc định); md: cao 30px như huy hiệu trạng thái. */
  size?: 'sm' | 'md';
  className?: string;
}

/** Nhãn bo tròn theo sắc thái: "Ví dụ có sẵn", "Đang giữ tạm", "Nạp", "Khuyên dùng". */
export function ToneBadge({ tone = 'neutral', children, dot = false, size = 'sm', className }: ToneBadgeProps) {
  return (
    <span className={className ? `${classes.badge} ${className}` : classes.badge} data-tone={tone} data-size={size}>
      {dot ? <span aria-hidden="true" className={classes.dot} data-live={dot === 'live' || undefined} /> : null}
      {children}
    </span>
  );
}

import type { ReactNode } from 'react';

import type { Tone } from '../theme/tokens';

import classes from './ToneBadge.module.css';

export interface ToneBadgeProps {
  tone?: Tone;
  children: ReactNode;
  className?: string;
}

/** Nhãn nhỏ góc bo 6px: "Ví dụ có sẵn", "Đang giữ tạm", "Nạp", "Khuyên dùng". */
export function ToneBadge({ tone = 'neutral', children, className }: ToneBadgeProps) {
  return (
    <span className={className ? `${classes.badge} ${className}` : classes.badge} data-tone={tone}>
      {children}
    </span>
  );
}

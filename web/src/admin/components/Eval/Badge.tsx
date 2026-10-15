import type { ReactNode } from 'react';

import type { Tone } from '@/shared/theme/tokens';

import classes from './Eval.module.css';

/** Nhãn bo tròn cao 30px của trang Khảo sát chất lượng ("Đang dùng", "Tốt", "Chỉ để tham khảo"); `dot` thêm chấm màu. */
export function Badge({
  tone = 'neutral',
  dot = false,
  className,
  children,
}: {
  tone?: Tone;
  dot?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={className ? `${classes.badge} ${className}` : classes.badge}
      data-tone={tone}
      data-dot={dot ? '' : undefined}
    >
      {children}
    </span>
  );
}

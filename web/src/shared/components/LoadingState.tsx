import { Loader } from '@mantine/core';

import classes from './LoadingState.module.css';

export interface LoadingStateProps {
  /** Câu cạnh vòng xoay; mặc định "Đang tải…". */
  label?: string;
  /**
   * page: vòng xoay giữa vùng nội dung (chiếm chỗ); inline: một dòng nhỏ; skeleton: các khối xám ánh sáng chạy
   * qua như prototype (câu "Đang tải…" chỉ cho trình đọc màn hình).
   */
  variant?: 'page' | 'inline' | 'skeleton';
  /** skeleton: số khối và chiều cao mỗi khối (px). */
  rows?: number;
  rowHeight?: number;
  className?: string;
}

/** Trạng thái đang tải dùng chung. */
export function LoadingState({
  label = 'Đang tải…',
  variant = 'page',
  rows = 3,
  rowHeight = 120,
  className,
}: LoadingStateProps) {
  const rootClass = className ? `${classes.root} ${className}` : classes.root;
  if (variant === 'skeleton') {
    return (
      <div role="status" aria-live="polite" aria-busy="true" className={rootClass} data-variant={variant}>
        {Array.from({ length: Math.max(1, rows) }, (_, index) => (
          <span
            // Các khối tĩnh, không đổi thứ tự.
            key={index}
            aria-hidden="true"
            className={`vd-skeleton ${classes.block}`}
            style={{ height: rowHeight, animationDelay: `calc(var(--vd-motion-k) * ${index * 90}ms)` }}
          />
        ))}
        <span className="vd-sr-only">{label}</span>
      </div>
    );
  }
  return (
    <div role="status" aria-live="polite" aria-busy="true" className={rootClass} data-variant={variant}>
      <Loader size={variant === 'page' ? 'md' : 'sm'} />
      <span className={classes.label}>{label}</span>
    </div>
  );
}

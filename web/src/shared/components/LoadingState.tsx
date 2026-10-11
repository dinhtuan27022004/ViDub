import { Loader } from '@mantine/core';

import classes from './LoadingState.module.css';

export interface LoadingStateProps {
  /** Câu cạnh vòng xoay; mặc định "Đang tải…". */
  label?: string;
  /** page: giữa vùng nội dung (chiếm chỗ); inline: một dòng nhỏ. */
  variant?: 'page' | 'inline';
  className?: string;
}

/** Trạng thái đang tải dùng chung. */
export function LoadingState({ label = 'Đang tải…', variant = 'page', className }: LoadingStateProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-busy="true"
      className={className ? `${classes.root} ${className}` : classes.root}
      data-variant={variant}
    >
      <Loader size={variant === 'page' ? 'md' : 'sm'} />
      <span className={classes.label}>{label}</span>
    </div>
  );
}

import type { JobStatus } from '@/api/types';

import { JOB_STATUS_META, jobStatusLabel } from '../jobStatus';

import classes from './StatusBadge.module.css';

export interface StatusBadgeProps {
  status: JobStatus;
  /** Khu quản trị ghi "Chờ người dùng duyệt" thay cho "Chờ bạn duyệt". */
  audience?: 'user' | 'admin';
  /** pill: nhãn bo tròn có chấm (mặc định); dot: chỉ chấm màu có vòng, tên đọc qua aria-label và title. */
  variant?: 'pill' | 'dot';
  className?: string;
}

/**
 * Trạng thái video bằng lời và màu theo prototype "Đỏ nhung": nhãn bo tròn nền nhạt, viền và chấm cùng sắc thái;
 * "Đang xử lý" màu xanh dương có chấm nhấp nháy.
 */
export function StatusBadge({ status, audience = 'user', variant = 'pill', className }: StatusBadgeProps) {
  const meta = JOB_STATUS_META[status];
  const label = jobStatusLabel(status, audience);
  if (variant === 'dot') {
    return (
      <span
        role="img"
        aria-label={label}
        title={label}
        className={className ? `${classes.dot} ${className}` : classes.dot}
        data-tone={meta.tone}
        data-live={meta.live || undefined}
      />
    );
  }
  return (
    <span
      className={className ? `${classes.pill} ${className}` : classes.pill}
      data-tone={meta.tone}
      data-status={status}
    >
      <span aria-hidden="true" className={classes.pillDot} data-live={meta.live || undefined} />
      {label}
    </span>
  );
}

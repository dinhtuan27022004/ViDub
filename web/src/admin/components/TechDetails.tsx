import type { ReactNode } from 'react';

import classes from './TechDetails.module.css';

export interface TechDetailsProps {
  /** Mỗi phần tử một dòng chữ mono: id nội bộ, mã lỗi, đường dẫn API, tên adapter. */
  lines: readonly ReactNode[];
  summary?: string;
}

/**
 * Khối "Chi tiết kỹ thuật" thu gọn. Chỉ dùng trong khu quản trị: trang người dùng không bao giờ hiện chuỗi kỹ
 * thuật (mã lỗi, id nội bộ, tên adapter).
 */
export function TechDetails({ lines, summary = 'Chi tiết kỹ thuật' }: TechDetailsProps) {
  if (lines.length === 0) return null;
  return (
    <details className={classes.details}>
      <summary className={classes.summary}>{summary}</summary>
      <div className={classes.lines}>
        {lines.map((line, index) => (
          // Các dòng tĩnh, không đổi thứ tự.
          <span key={index}>{line}</span>
        ))}
      </div>
    </details>
  );
}

import type { ReactNode } from 'react';

import classes from './EmptyState.module.css';

export interface EmptyStateProps {
  title: ReactNode;
  /** Một câu: điều gì xảy ra và bạn làm gì tiếp theo. */
  description?: ReactNode;
  /** Biểu tượng trong vòng tròn. */
  icon?: ReactNode;
  /** primary: vòng đỏ nhạt 72px (chưa có dữ liệu); neutral: vòng xám 60px (lọc không ra kết quả); danger: lỗi. */
  iconTone?: 'primary' | 'neutral' | 'danger';
  /** Nút hành động (một nút chính hoặc một nút phụ). */
  actions?: ReactNode;
  /** Nội dung thêm giữa mô tả và nút, ví dụ 3 bước hướng dẫn. */
  children?: ReactNode;
  /** Ghi chú nhỏ cuối khung. */
  footnote?: ReactNode;
  /** Cấp tiêu đề (mặc định h2). */
  headingLevel?: 2 | 3;
  role?: 'status' | 'alert';
  className?: string;
}

/**
 * Khung trống nét đứt theo prototype "Đỏ nhung" ("3 bước để có video lồng tiếng Việt", "Không tìm thấy video
 * nào", "Mất kết nối"): biểu tượng trong vòng tròn nảy ra, khung hiện dần; khung lỗi (role="alert") rung nhẹ.
 */
export function EmptyState({
  title,
  description,
  icon,
  iconTone = 'primary',
  actions,
  children,
  footnote,
  headingLevel = 2,
  role,
  className,
}: EmptyStateProps) {
  const Heading = headingLevel === 3 ? 'h3' : 'h2';
  return (
    <section
      role={role}
      className={className ? `${classes.box} ${className}` : classes.box}
      data-tone={iconTone}
      data-motion={role === 'alert' ? 'shake' : 'fade'}
    >
      {icon ? (
        <span aria-hidden="true" className={classes.icon} data-tone={iconTone}>
          {icon}
        </span>
      ) : null}
      <Heading className={classes.title} data-tone={iconTone}>
        {title}
      </Heading>
      {description ? <p className={classes.description}>{description}</p> : null}
      {children}
      {actions ? <div className={classes.actions}>{actions}</div> : null}
      {footnote ? <p className={classes.footnote}>{footnote}</p> : null}
    </section>
  );
}

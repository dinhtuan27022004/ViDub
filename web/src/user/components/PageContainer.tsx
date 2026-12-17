import type { ReactNode } from 'react';

import classes from './PageContainer.module.css';

export interface PageContainerProps {
  children: ReactNode;
  /** stack: các khối cách nhau 32px (Trang chủ); flow: để trang tự xếp. */
  layout?: 'flow' | 'stack';
  className?: string;
}

/** Vùng nội dung chính của trang người dùng: rộng tối đa 1400px, lề 40px trên (28px sau JobHeader), 80px dưới. */
export function PageContainer({ children, layout = 'flow', className }: PageContainerProps) {
  return (
    <main className={className ? `${classes.main} ${className}` : classes.main} data-layout={layout}>
      {children}
    </main>
  );
}

export interface PageHeaderProps {
  title: ReactNode;
  /** Nút chính của trang (mỗi màn hình một nút chính). */
  actions?: ReactNode;
}

/** Tiêu đề trang (h1) và nút chính cùng hàng, xuống dòng khi hẹp. */
export function PageHeader({ title, actions }: PageHeaderProps) {
  return (
    <div className={classes.header}>
      <div className={classes.titleWrap}>
        <h1 className={classes.title}>{title}</h1>
      </div>
      {actions ? <div className={classes.actions}>{actions}</div> : null}
    </div>
  );
}

import type { ReactNode } from 'react';

import classes from './AdminPageHeader.module.css';

export interface AdminPageHeaderProps {
  title: ReactNode;
  /** Bên phải tiêu đề: nút hoặc chip trạng thái (ví dụ "Mọi thứ hoạt động bình thường"). */
  actions?: ReactNode;
}

/** Tiêu đề trang khu quản trị (h1, 32–44px) theo prototype, cách nội dung 28px. */
export function AdminPageHeader({ title, actions }: AdminPageHeaderProps) {
  return (
    <div className={classes.header}>
      <div className={classes.titleWrap}>
        <h1 className={classes.title}>{title}</h1>
      </div>
      {actions ? <div className={classes.actions}>{actions}</div> : null}
    </div>
  );
}

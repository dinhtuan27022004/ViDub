import type { ReactNode } from 'react';

import type { Tone } from '../theme/tokens';

import { IconAlertCircle, IconCheckCircle, IconInfo, IconWarning } from './icons';
import classes from './Notice.module.css';

export type NoticeTone = Exclude<Tone, 'violet'>;

export interface NoticeProps {
  tone?: NoticeTone;
  /** Dòng đậm: chuyện gì đang xảy ra. */
  title?: ReactNode;
  /** Một câu lý do hoặc việc bạn làm tiếp. */
  children?: ReactNode;
  /** Thay biểu tượng mặc định theo sắc thái. */
  icon?: ReactNode;
  /** Một hoặc hai nút sửa, nằm cùng hàng (xuống dòng khi hẹp). */
  actions?: ReactNode;
  /** Chữ nhỏ bên phải, ví dụ "Tự kiểm tra lại sau 12 giây". */
  aside?: ReactNode;
  /** status (mặc định) hoặc alert cho lỗi cần đọc ngay; none khi nội dung đổi liên tục. */
  role?: 'status' | 'alert' | 'none';
  className?: string;
}

function defaultIcon(tone: NoticeTone): ReactNode {
  switch (tone) {
    case 'success':
      return <IconCheckCircle size={20} />;
    case 'warning':
      return <IconWarning size={20} />;
    case 'danger':
      return <IconAlertCircle size={20} />;
    case 'info':
    case 'neutral':
      return <IconInfo size={20} />;
  }
}

/** Banner báo trạng thái theo prototype: viền và nền theo sắc thái, tiêu đề đậm, một câu giải thích. */
export function Notice({ tone = 'info', title, children, icon, actions, aside, role = 'status', className }: NoticeProps) {
  return (
    <div
      role={role === 'none' ? undefined : role}
      className={className ? `${classes.notice} ${className}` : classes.notice}
      data-tone={tone}
    >
      <span className={classes.icon}>{icon ?? defaultIcon(tone)}</span>
      <div className={classes.body}>
        {title ? <div className={classes.title}>{title}</div> : null}
        {children ? <div className={classes.text}>{children}</div> : null}
      </div>
      {aside ? <span className={classes.aside}>{aside}</span> : null}
      {actions ? <div className={classes.actions}>{actions}</div> : null}
    </div>
  );
}

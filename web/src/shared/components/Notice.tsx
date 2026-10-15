import type { ReactNode } from 'react';

import type { Tone } from '../theme/tokens';

import { IconAlertCircle, IconCheckCircle, IconClose, IconInfo, IconWarning } from './icons';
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
  /** Có thì hiện nút X ở góc phải để đóng banner. */
  onClose?: () => void;
  /** aria-label của nút X (mặc định "Đóng thông báo"). */
  closeLabel?: string;
  /**
   * banner: khối trong luồng trang (mặc định); toast: thông báo nổi góc dưới phải nền than (đổi trạng thái video ở
   * Dự án của tôi), điện thoại trải ngang đáy màn hình.
   */
  variant?: 'banner' | 'toast';
  /** status (mặc định) hoặc alert cho lỗi cần đọc ngay (banner rung nhẹ khi hiện); none khi nội dung đổi liên tục. */
  role?: 'status' | 'alert' | 'none';
  className?: string;
}

function defaultIcon(tone: NoticeTone): ReactNode {
  switch (tone) {
    case 'success':
      return <IconCheckCircle size={20} strokeWidth={2.2} />;
    case 'warning':
      return <IconWarning size={20} strokeWidth={2.2} />;
    case 'danger':
      return <IconAlertCircle size={20} strokeWidth={2.2} />;
    case 'info':
    case 'neutral':
      return <IconInfo size={20} strokeWidth={2.2} />;
  }
}

/**
 * Banner báo trạng thái theo prototype "Đỏ nhung": nền nhạt và viền theo sắc thái, biểu tượng trong vòng tròn, tiêu
 * đề đậm, một câu giải thích; hiện ra bằng hiệu ứng nảy nhẹ (lỗi role="alert" thì rung nhẹ).
 */
export function Notice({
  tone = 'info',
  title,
  children,
  icon,
  actions,
  aside,
  onClose,
  closeLabel = 'Đóng thông báo',
  variant = 'banner',
  role = 'status',
  className,
}: NoticeProps) {
  return (
    <div
      role={role === 'none' ? undefined : role}
      className={className ? `${classes.notice} ${className}` : classes.notice}
      data-tone={tone}
      data-variant={variant}
      data-motion={role === 'alert' ? 'shake' : 'pop'}
    >
      <span aria-hidden="true" className={classes.icon}>
        {icon ?? defaultIcon(tone)}
      </span>
      <div className={classes.body}>
        {title ? <div className={classes.title}>{title}</div> : null}
        {children ? <div className={classes.text}>{children}</div> : null}
      </div>
      {aside ? <span className={classes.aside}>{aside}</span> : null}
      {actions || onClose ? (
        <div className={classes.actions}>
          {actions}
          {onClose ? (
            <button type="button" className={classes.close} aria-label={closeLabel} title={closeLabel} onClick={onClose}>
              <IconClose size={18} strokeWidth={2.4} />
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

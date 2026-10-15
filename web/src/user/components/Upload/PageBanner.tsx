import type { ReactNode } from 'react';

import type { NoticeTone } from '@/shared/components/Notice';

import { IconCheckRound, IconErrorRound, IconInfoRound, IconWarnTriangle, IconX } from './uploadIcons';
import classes from './Upload.module.css';

export interface PageBannerProps {
  tone: NoticeTone;
  title: ReactNode;
  children?: ReactNode;
  /** Nút sửa cùng hàng (ví dụ "Nạp thêm credit"). */
  actions?: ReactNode;
  /** Có nút "Đóng thông báo". */
  onClose?: () => void;
}

function bannerIcon(tone: NoticeTone): ReactNode {
  switch (tone) {
    case 'success':
      return <IconCheckRound className={classes.drawIcon} />;
    case 'warning':
      return <IconWarnTriangle />;
    case 'danger':
      return <IconErrorRound />;
    case 'info':
    case 'neutral':
      return <IconInfoRound />;
  }
}

/**
 * Banner báo trạng thái của trang Tải lên và xử lý (artboard UploadGold.dc.html, khối .banner): nền nhạt theo sắc
 * thái, biểu tượng 26px, tiêu đề đậm và một câu; banner thành công vẽ dấu tick khi hiện. "Đang dừng" và các tin
 * thông thường dùng nền xám trung tính như artboard.
 */
export function PageBanner({ tone, title, children, actions, onClose }: PageBannerProps) {
  return (
    <div role="status" className={`${classes.banner} ${classes.fadeUp}`} data-tone={tone}>
      <span aria-hidden="true" className={classes.bannerIcon}>
        {bannerIcon(tone)}
      </span>
      <div className={classes.bannerBody}>
        <strong className={classes.bannerTitle}>{title}</strong>
        {children ? <span>{children}</span> : null}
      </div>
      {actions}
      {onClose ? (
        <button type="button" className={classes.bannerClose} aria-label="Đóng thông báo" onClick={onClose}>
          <IconX size={18} />
        </button>
      ) : null}
    </div>
  );
}

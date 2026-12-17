/** Mảnh giao diện dùng chung trong trang Credit: banner, vòng xoay, khối báo lỗi tải (artboard CreditsGold). */
import type { ReactNode } from 'react';

import { friendlyError } from '@/shared/errors';
import { IconAlertCircle, IconCheckCircle, IconClose, IconInfo, IconRefresh, IconWarning } from '@/shared/components/icons';

import classes from './Credits.module.css';

export type BannerTone = 'warning' | 'success' | 'danger' | 'info';

export interface BannerProps {
  tone: BannerTone;
  title?: ReactNode;
  children?: ReactNode;
  icon?: ReactNode;
  role?: 'status' | 'alert';
  /** Có thì hiện nút "Đóng thông báo". */
  onClose?: () => void;
  className?: string;
}

function bannerIcon(tone: BannerTone): ReactNode {
  switch (tone) {
    case 'warning':
      return <IconWarning size={24} strokeWidth={2} />;
    case 'success':
      return <IconCheckCircle size={24} strokeWidth={2.2} className={classes.tick} />;
    case 'danger':
      return <IconWarning size={24} strokeWidth={2} />;
    case 'info':
      return <IconInfo size={22} strokeWidth={2.2} />;
  }
}

/** Banner lớn bo 16px: tiêu đề đậm và một câu, hiện ra bằng chuyển động trượt lên (lỗi thì rung nhẹ). */
export function Banner({ tone, title, children, icon, role = 'status', onClose, className }: BannerProps) {
  const motion = tone === 'danger' ? classes.shake : classes.fadeUp;
  return (
    <div
      role={role}
      data-tone={tone}
      className={[classes.banner, motion, className].filter(Boolean).join(' ')}
    >
      <span aria-hidden="true" className={classes.bannerIcon}>
        {icon ?? bannerIcon(tone)}
      </span>
      <div className={classes.bannerBody}>
        {title ? <span className={classes.bannerTitle}>{title}</span> : null}
        {children}
      </div>
      {onClose ? (
        <button
          type="button"
          className={`${classes.iconBtn} ${classes.bannerClose}`}
          aria-label="Đóng thông báo"
          onClick={onClose}
        >
          <IconClose size={18} strokeWidth={2.4} />
        </button>
      ) : null}
    </div>
  );
}

export interface SpinnerProps {
  size?: 'sm' | 'md' | 'lg';
  /** Vòng xoay trắng trên nút đỏ. */
  onBrand?: boolean;
}

export function Spinner({ size = 'md', onBrand = false }: SpinnerProps) {
  const cls = [
    classes.spinner,
    size === 'sm' ? classes.spinnerSm : size === 'lg' ? classes.spinnerLg : '',
    onBrand ? classes.spinnerOnBrand : '',
  ]
    .filter(Boolean)
    .join(' ');
  return <span aria-hidden="true" className={cls} />;
}

export interface LoadErrorProps {
  error: unknown;
  onRetry: () => void;
  /** card: thẻ lớn thay cả trang; box: khung đỏ nhạt trong một tab. */
  variant?: 'card' | 'box';
}

/** Báo lỗi tải bằng lời (không hiện mã lỗi) với nút "Thử lại". */
export function LoadError({ error, onRetry, variant = 'box' }: LoadErrorProps) {
  const f = friendlyError(error);
  const retry = (
    <button type="button" className={`${classes.btn} ${classes.btnSm}`} onClick={onRetry}>
      <IconRefresh size={18} strokeWidth={2.4} />
      Thử lại
    </button>
  );
  if (variant === 'card') {
    return (
      <section role="alert" className={`${classes.card} ${classes.errorCard} ${classes.shake}`}>
        <span aria-hidden="true" className={`${classes.errIco} ${classes.errIcoLg}`}>
          <IconAlertCircle size={30} strokeWidth={2} />
        </span>
        <h2>{f.title}</h2>
        <p>{f.text}</p>
        {retry}
      </section>
    );
  }
  return (
    <div role="alert" className={`${classes.errorBox} ${classes.shake}`}>
      <span aria-hidden="true" className={classes.errIco}>
        <IconAlertCircle size={26} strokeWidth={2} />
      </span>
      <strong>{f.title}</strong>
      <span className={classes.hint}>{f.text}</span>
      {retry}
    </div>
  );
}

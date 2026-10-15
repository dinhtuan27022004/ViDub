import { Button } from '@mantine/core';

import { IconPause, IconPlay, IconRefresh } from '@/shared/components/icons';

import classes from './System.module.css';

const RING_R = 9;
const RING_LEN = 2 * Math.PI * RING_R;

export interface RefreshControlsProps {
  paused: boolean;
  /** Số giây còn lại tới lần tự cập nhật (0–period). */
  secondsLeft: number;
  periodSeconds: number;
  /** "Cập nhật lúc 14:32:10" hoặc câu báo không kết nối được. */
  updatedLabel: string;
  updatedTone: 'normal' | 'down';
  refreshing: boolean;
  onTogglePause: () => void;
  onRefresh: () => void;
}

/** Vòng đếm ngược "Tự cập nhật sau 5 giây", nút "Dừng tự cập nhật" và "Cập nhật ngay". */
export function RefreshControls({
  paused,
  secondsLeft,
  periodSeconds,
  updatedLabel,
  updatedTone,
  refreshing,
  onTogglePause,
  onRefresh,
}: RefreshControlsProps) {
  const fraction = paused ? 1 : Math.min(1, Math.max(0, secondsLeft / periodSeconds));
  return (
    <div className={classes.refresh}>
      <span className={classes.refreshInfo}>
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          aria-hidden="true"
          className={classes.ring}
          data-paused={paused ? '' : undefined}
        >
          <circle cx="12" cy="12" r={RING_R} fill="none" strokeWidth="2.5" className={classes.ringTrack} />
          <circle
            cx="12"
            cy="12"
            r={RING_R}
            fill="none"
            strokeWidth="2.5"
            strokeLinecap="round"
            transform="rotate(-90 12 12)"
            strokeDasharray={RING_LEN}
            strokeDashoffset={RING_LEN * (1 - fraction)}
            className={classes.ringFill}
          />
        </svg>
        <span className={classes.refreshText}>
          <span className={classes.refreshLabel} aria-live="off">
            {paused ? 'Đã tạm dừng tự cập nhật' : refreshing ? 'Đang cập nhật…' : `Tự cập nhật sau ${secondsLeft} giây`}
          </span>
          <span className={classes.updated} data-tone={updatedTone}>
            {updatedLabel}
          </span>
        </span>
      </span>
      <Button
        variant="default"
        className={paused ? `${classes.btnStrong} ${classes.btnOn}` : classes.btnStrong}
        leftSection={paused ? <IconPlay size={16} /> : <IconPause size={16} />}
        onClick={onTogglePause}
      >
        {paused ? 'Tiếp tục tự cập nhật' : 'Dừng tự cập nhật'}
      </Button>
      <Button
        variant="default"
        className={classes.btnStrong}
        leftSection={<IconRefresh size={16} />}
        onClick={onRefresh}
        loading={refreshing}
      >
        Cập nhật ngay
      </Button>
    </div>
  );
}

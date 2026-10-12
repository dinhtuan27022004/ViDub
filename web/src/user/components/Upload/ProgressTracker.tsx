import type { ReactNode } from 'react';

import { IconCheck, IconClose } from '@/shared/components/icons';

import type { TrackerView } from './uploadLogic';
import classes from './Upload.module.css';

export interface ProgressTrackerProps {
  view: TrackerView;
  /** Dòng dưới tracker: thời gian còn lại, dung lượng đã gửi, chỗ trong hàng chờ. */
  subline?: ReactNode;
  /** Câu khi đã sẵn sàng ("Đang tự chuyển sang Thông tin nhân vật…"). */
  readyText?: ReactNode;
  /** Nội dung thêm cuối khung (credit khi lồng tiếp...). */
  children?: ReactNode;
}

/**
 * Tracker 5 mục ngang "Chuẩn bị nhân vật" (prototype JobProgress.dc.html): Tải video lên, Tách lời khỏi nhạc nền,
 * Nhận dạng lời thoại, Nhận ra nhân vật, Thông tin nhân vật; mỗi mục ghi trạng thái bằng lời và phần trăm.
 */
export function ProgressTracker({ view, subline, readyText, children }: ProgressTrackerProps) {
  return (
    <section aria-labelledby="chuan-bi" className={classes.card}>
      <div className={classes.trackerHead}>
        <h2 id="chuan-bi" className={classes.cardTitle}>
          {view.title}
        </h2>
        <span className={`${classes.percent} vd-num`} data-tone={view.tone}>
          {view.percent}%
        </span>
      </div>
      <ol aria-label="Các bước hệ thống xử lý" className={classes.tracker}>
        {view.items.map((it, i) => {
          const prev = i > 0 ? view.items[i - 1] : undefined;
          const linePct = prev ? (prev.state === 'done' ? 100 : prev.state === 'running' ? Math.round(prev.fraction * 100) : 0) : 0;
          const current = it.state === 'running' || it.state === 'next' || it.state === 'failed';
          return (
            <li key={it.label} aria-current={current ? 'step' : undefined} className={classes.trackItem} data-state={it.state}>
              {prev ? (
                <span aria-hidden="true" className={classes.trackLine}>
                  <span className={classes.trackLineFill} style={{ width: `${linePct}%` }} />
                </span>
              ) : null}
              <span aria-hidden="true" className={classes.trackDot} data-state={it.state}>
                {it.state === 'done' ? <IconCheck size={16} strokeWidth={2.5} /> : null}
                {it.state === 'failed' ? <IconClose size={16} strokeWidth={2.5} /> : null}
                {it.state !== 'done' && it.state !== 'failed' ? i + 1 : null}
              </span>
              <span className={classes.trackLabel} data-state={it.state}>
                {it.label}
              </span>
              <span className={`${classes.trackState} vd-num`} data-state={it.state}>
                {it.stateText}
              </span>
            </li>
          );
        })}
      </ol>
      {view.ready && readyText ? (
        <p role="status" className={classes.readyText}>
          {readyText}
        </p>
      ) : null}
      {subline ? (
        <p aria-live="off" className={classes.subline}>
          {subline}
        </p>
      ) : null}
      {children}
    </section>
  );
}

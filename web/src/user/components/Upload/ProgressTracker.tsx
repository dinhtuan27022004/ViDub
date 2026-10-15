import type { CSSProperties, ReactNode } from 'react';

import { IconStepTick, IconX } from './uploadIcons';
import type { TrackerView } from './uploadLogic';
import classes from './Upload.module.css';

export interface ProgressTrackerProps {
  view: TrackerView;
  /** Dòng dưới tracker: thời gian còn lại, dung lượng đã gửi, chỗ trong hàng chờ. */
  subline?: ReactNode;
  /** Câu nhỏ dưới dòng phụ ("Bạn giữ trang này mở cho tới khi tải lên xong nhé."). */
  note?: ReactNode;
  /** Câu khi đã sẵn sàng ("Đang tự chuyển sang Thông tin nhân vật…"). */
  readyText?: ReactNode;
  /** Đang đếm ngược để tự mở Thông tin nhân vật: chấm nhịp và thanh đếm 1,5 giây. */
  autoContinue?: boolean;
  /** Nội dung thêm cuối khung (credit khi lồng tiếp...). */
  children?: ReactNode;
  /** Nút ngay trong khung, dưới dòng phụ (ví dụ "Huỷ tải lên"). */
  actions?: ReactNode;
}

/**
 * Tracker 5 mục "Chuẩn bị nhân vật" (artboard UploadGold.dc.html): nhãn trạng thái, tiêu đề và phần trăm lớn, thanh
 * sọc chạy, rồi 5 chấm Tải video lên, Tách lời khỏi nhạc nền, Nhận dạng lời thoại, Nhận ra nhân vật, Thông tin nhân
 * vật; đường nối giữa hai chấm tô dần theo tiến độ mục trước, mục xong hiện dấu tick tự vẽ, mục đang chạy có vòng
 * nhịp. Mỗi mục ghi trạng thái bằng lời và phần trăm. Điện thoại: các mục xếp dọc.
 */
export function ProgressTracker({
  view,
  subline,
  note,
  readyText,
  autoContinue = false,
  children,
  actions,
}: ProgressTrackerProps) {
  return (
    <section aria-labelledby="chuan-bi" className={`${classes.card} ${classes.trackerCard} ${classes.fadeUp}`}>
      <div className={classes.trackerHead}>
        <div className={classes.trackerHeading}>
          <span className={classes.badge} data-tone={view.tone}>
            <span className={classes.badgeDot} aria-hidden="true" />
            {view.badge}
          </span>
          <h2 id="chuan-bi" className={classes.trackerTitle}>
            {view.title}
          </h2>
        </div>
        <span className={`${classes.percent} vd-num`} data-tone={view.tone}>
          {view.percent}%
        </span>
      </div>
      <div className={classes.bar} aria-hidden="true">
        <div className={classes.barFill} data-tone={view.tone} style={{ width: `${view.percent}%` }} />
      </div>
      <ol aria-label="Các bước hệ thống xử lý" className={classes.tracker}>
        {view.items.map((it, i) => {
          const prev = i > 0 ? view.items[i - 1] : undefined;
          const linePct = prev ? (prev.state === 'done' ? 100 : prev.state === 'running' ? Math.round(prev.fraction * 100) : 0) : 0;
          const current = it.state === 'running' || it.state === 'next' || it.state === 'failed';
          const delay = { '--delay': `${120 + i * 70}ms` } as CSSProperties;
          return (
            <li
              key={it.label}
              aria-current={current ? 'step' : undefined}
              className={`${classes.trackItem} ${classes.fadeUp}`}
              data-state={it.state}
              style={delay}
            >
              {prev ? (
                <span aria-hidden="true" className={classes.trackLine}>
                  <span className={classes.trackLineFill} style={{ width: `${linePct}%` }} />
                </span>
              ) : null}
              <span aria-hidden="true" className={classes.trackDot} data-state={it.state}>
                {it.state === 'done' ? <IconStepTick className={classes.drawIcon} /> : null}
                {it.state === 'failed' ? <IconX size={20} strokeWidth={3} /> : null}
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
        <div role="status" className={`${classes.ready} ${classes.fadeUp}`}>
          <span className={classes.readyLine}>
            {autoContinue ? (
              <span className={classes.dots} aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
            ) : null}
            {readyText}
          </span>
          {autoContinue ? (
            <span className={classes.countdown} aria-hidden="true">
              <span />
            </span>
          ) : null}
        </div>
      ) : null}
      {subline || note ? (
        <p aria-live="off" className={`${classes.subline} vd-num`}>
          {subline ? <span className={classes.sublineMain}>{subline}</span> : null}
          {note ? <span className={classes.sublineNote}>{note}</span> : null}
        </p>
      ) : null}
      {children}
      {actions ? <div className={classes.trackerActions}>{actions}</div> : null}
    </section>
  );
}

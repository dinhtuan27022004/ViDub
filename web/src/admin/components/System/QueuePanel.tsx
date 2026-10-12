import type { SystemStatus } from '@/api/adminSystem';

import { TechDetails } from '../TechDetails';

import { Pill } from './MachinePanel';
import classes from './System.module.css';
import { STAGE_STEP, type SysTone, type WorkerState } from './systemModel';

export interface QueuePanelProps {
  status: SystemStatus;
  gpu: WorkerState;
  /** limits.max_active_jobs của capabilities; null khi không đọc được (không vẽ thanh chỗ). */
  maxActive: number | null;
}

/** Tab Hàng chờ: video đang xử lý và đang xếp hàng của mọi người dùng (chỉ đọc). */
export function QueuePanel({ status, gpu, maxActive }: QueuePanelProps) {
  const items = [...status.queue.items].sort((a, b) => a.position - b.position);
  const running = items.filter((q) => q.status === 'running').length;
  const queued = items.length - running;
  const down = gpu === 'down' || gpu === 'never';
  const slow = gpu === 'slow';
  const pill: { tone: SysTone; label: string } = down
    ? { tone: 'down', label: 'Tạm dừng' }
    : slow
      ? { tone: 'warn', label: 'Chậm hơn bình thường' }
      : { tone: 'ok', label: 'Bình thường' };
  const sub = down
    ? 'Video mới vẫn được nhận nhưng phải chờ máy xử lý chính kết nối lại. Nếu video không xong được, credit tự hoàn cho người dùng.'
    : slow
      ? 'Video mới sẽ chờ lâu hơn bình thường vì máy xử lý đang chậm.'
      : queued > 0
        ? 'Video mới xếp sau các video đang chờ và tự bắt đầu khi có chỗ.'
        : 'Video mới bắt đầu ngay khi được tải lên.';
  const capacity = maxActive && maxActive > 0 ? maxActive : null;
  const used = Math.min(items.length, capacity ?? items.length);
  const slots = capacity
    ? Array.from({ length: capacity }, (_, i) =>
        i < running ? (down ? 'paused' : 'running') : i < items.length ? 'queued' : 'free',
      )
    : [];

  return (
    <section aria-labelledby="queue-title" className={classes.card}>
      <div className={classes.cardHead}>
        <h2 id="queue-title" className={classes.h2}>
          Hàng chờ xử lý
        </h2>
        <Pill tone={pill.tone} label={pill.label} />
      </div>
      <p className={classes.sub}>
        {running} video đang xử lý, {queued} video đang xếp hàng.
      </p>
      <p className={classes.sub}>{sub}</p>
      {capacity ? (
        <div className={classes.slots}>
          <div className={classes.slotsHead}>
            <span>
              Đang dùng {used} trên {capacity} chỗ
            </span>
            <span className={classes.muted}>Còn trống {Math.max(0, capacity - items.length)} chỗ</span>
          </div>
          <div
            role="img"
            aria-label={`${running} chỗ ${down ? 'có video đang xử lý nhưng tạm dừng' : 'đang xử lý'}, ${queued} chỗ đang xếp hàng, ${Math.max(0, capacity - items.length)} chỗ còn trống`}
            className={classes.slotBar}
          >
            {slots.map((kind, i) => (
              // Ô theo thứ tự chỗ trong hàng chờ.
              <span key={i} className={classes.slot} data-kind={kind} />
            ))}
          </div>
          <div aria-hidden="true" className={classes.legend}>
            <span className={classes.legendItem}>
              <span className={classes.legendSwatch} data-kind={down ? 'paused' : 'running'} />
              {down ? 'Đang xử lý, tạm dừng' : 'Đang xử lý'}
            </span>
            <span className={classes.legendItem}>
              <span className={classes.legendSwatch} data-kind="queued" />
              Đang xếp hàng
            </span>
            <span className={classes.legendItem}>
              <span className={classes.legendSwatch} />
              Còn trống
            </span>
          </div>
        </div>
      ) : null}
      {items.length === 0 ? (
        <p className={classes.sub}>Không có video nào đang xử lý hay xếp hàng.</p>
      ) : (
        <ol aria-label="Video trong hàng chờ" className={classes.list}>
          {items.map((q) => {
            const isRunning = q.status === 'running';
            const label = isRunning ? (down ? 'Tạm dừng' : 'Đang xử lý') : 'Đang xếp hàng';
            const tone: SysTone = isRunning ? (down ? 'down' : 'busy') : 'off';
            const step = isRunning
              ? q.current_stage
                ? down
                  ? `Tạm dừng ở bước ${STAGE_STEP[q.current_stage]}`
                  : `Đang ở bước ${STAGE_STEP[q.current_stage]}${slow ? ', chậm hơn bình thường' : ''}`
                : 'Đang chuẩn bị'
              : down
                ? 'Chờ máy xử lý chính kết nối lại'
                : 'Chờ tới lượt';
            return (
              <li key={q.job_id} className={classes.queueItem}>
                <span aria-hidden="true" className={classes.position}>
                  {q.position}
                </span>
                <div className={classes.queueText}>
                  <span className={classes.queueTitle}>{q.title}</span>
                  <span className={classes.muted}>{q.owner_name}</span>
                  <span>{step}</span>
                </div>
                <Pill tone={tone} label={label} />
              </li>
            );
          })}
        </ol>
      )}
      <TechDetails
        lines={[
          ...items.map((q) => `${q.job_id} · ${q.status} · ${q.current_stage ?? '—'} · position ${q.position} · ${q.owner_id}`),
          `tasks_queued ${status.queue.tasks_queued}`,
          capacity ? `max_active_jobs ${capacity} (queued + running)` : 'max_active_jobs: chưa đọc được capabilities',
        ]}
      />
    </section>
  );
}

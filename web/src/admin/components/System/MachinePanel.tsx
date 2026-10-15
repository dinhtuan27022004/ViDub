import type { SystemStatus } from '@/api/adminSystem';
import { IconWarning } from '@/shared/components/icons';
import { formatNumber } from '@/shared/format';

import { TechDetails } from '../TechDetails';

import { Dot, Pill } from './StatusParts';
import classes from './System.module.css';
import {
  formatClock,
  heartbeatAge,
  HEARTBEAT_EVERY_S,
  STAGE_ACTIVITY,
  STAGE_STEP,
  WORKER_PILL,
  type WorkerState,
} from './systemModel';

/** Số lần đo mức bận giữ lại trên biểu đồ cột. */
export const LOAD_HISTORY = 12;

export interface MachinePanelProps {
  status: SystemStatus;
  now: number;
  /** Mức bận (%) của các lần hỏi gần nhất, cũ trước. */
  history: readonly number[];
  gpu: WorkerState;
  cpu: WorkerState;
}

function gb(mb: number): string {
  return formatNumber(mb / 1024, 1);
}

/** Nhiệt độ GPU nếu máy chủ có gửi (`temperature_c`, chưa có trong hợp đồng hiện tại; ADR 0950). */
function temperatureOf(gpu: SystemStatus['gpu']): number | null {
  const value = (gpu as SystemStatus['gpu'] & { temperature_c?: unknown }).temperature_c;
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/** Tab Máy xử lý: máy xử lý chính (GPU) và các máy chạy việc. */
export function MachinePanel({ status, now, history, gpu, cpu }: MachinePanelProps) {
  const g = status.gpu;
  const pill = WORKER_PILL[gpu];
  const stale = gpu === 'slow' || gpu === 'down' || gpu === 'never';
  const age = heartbeatAge(g.last_heartbeat, now);
  const last = g.last_heartbeat ? formatClock(g.last_heartbeat) : null;
  const memPct =
    g.memory_total_mb && g.memory_used_mb !== null ? Math.round((g.memory_used_mb / g.memory_total_mb) * 100) : null;
  const temperature = temperatureOf(g);
  const job = g.current_job_id ? status.queue.items.find((q) => q.job_id === g.current_job_id) : undefined;
  const stage = g.current_stage;
  const slots = Array.from({ length: LOAD_HISTORY }, (_, i) => history[history.length - LOAD_HISTORY + i] ?? null);

  const staleNote =
    gpu === 'slow'
      ? `Máy báo cáo chậm. Số liệu dưới đây lấy từ lần báo cáo cuối lúc ${last ?? '—'}.`
      : gpu === 'down'
        ? `Máy chưa kết nối lại. Số liệu dưới đây lấy từ lần báo cáo cuối lúc ${last ?? '—'}.`
        : 'Máy xử lý chính chưa báo cáo lần nào nên chưa có số liệu.';

  const workers: {
    name: string;
    does: string;
    state: WorkerState;
    detail: string;
    waiting: string | null;
    beat: string;
  }[] = [
    {
      name: 'Việc nhẹ',
      does: 'Tách âm thanh khỏi video và ghép thành video.',
      state: cpu,
      detail:
        cpu === 'down' || cpu === 'never'
          ? 'Tách âm thanh và ghép video tạm dừng'
          : cpu === 'slow'
            ? 'Vẫn chạy nhưng chậm hơn bình thường'
            : 'Sẵn sàng nhận việc',
      waiting: null,
      beat: beatText(cpu, status.cpu_worker.last_heartbeat, now),
    },
    {
      name: 'Việc nặng',
      does: 'Tách lời thoại, chép, dịch và lồng giọng. Chạy trên máy xử lý chính.',
      state: gpu,
      detail:
        gpu === 'busy'
          ? job && stage
            ? `Đang ${STAGE_ACTIVITY[stage].toLocaleLowerCase('vi')} cho “${job.title}”`
            : 'Đang xử lý một video'
          : gpu === 'idle'
            ? 'Không có việc đang làm'
            : gpu === 'slow'
              ? 'Vẫn đang chạy, chậm hơn bình thường'
              : 'Video đang lồng tạm dừng',
      waiting: `Đang chờ: ${status.queue.items.filter((q) => q.status === 'queued').length} video`,
      beat: beatText(gpu, g.last_heartbeat, now),
    },
    {
      name: 'Nghe thử',
      does: 'Nghe thử giọng, đọc lại hoặc dịch lại một câu. Chạy chung máy xử lý chính.',
      state: gpu === 'busy' ? 'idle' : gpu,
      detail:
        gpu === 'down' || gpu === 'never'
          ? 'Người dùng tạm chưa nghe thử được'
          : gpu === 'slow'
            ? 'Nghe thử có thể phải chờ vài giây'
            : 'Sẵn sàng cho người dùng nghe thử',
      waiting: `Đang chờ: ${status.queue.tasks_queued} việc`,
      beat: beatText(gpu, g.last_heartbeat, now),
    },
  ];

  return (
    <div className={classes.row}>
      <section aria-labelledby="machine-title" className={`${classes.card} ${classes.fade}`}>
        <div className={classes.cardHead}>
          <div>
            <h2 id="machine-title" className={classes.h2}>
              Máy xử lý chính
            </h2>
            <p className={classes.sub}>{g.name ?? 'Chưa biết tên card đồ hoạ'}</p>
          </div>
          <Pill tone={pill.tone} label={pill.label} />
        </div>
        {stale ? (
          <div role="status" className={classes.stale} data-tone={gpu === 'slow' ? 'warn' : 'down'}>
            <IconWarning size={20} />
            <span>{staleNote}</span>
          </div>
        ) : null}
        <div className={classes.tiles}>
          <div className={classes.tile}>
            <div className={classes.tileLabel}>Mức bận</div>
            <div className={classes.tileValue} data-stale={stale ? '' : undefined}>
              {g.utilization_percent === null ? 'Chưa có' : `${g.utilization_percent}%`}
            </div>
            <div
              role="img"
              aria-label={`Mức bận ${history.length} lần đo gần nhất: ${history.map((v) => `${v}%`).join(', ') || 'chưa có'}`}
              className={classes.bars}
              data-stale={stale ? '' : undefined}
            >
              {slots.map((v, i) => (
                <span
                  // Cột theo vị trí trên trục thời gian.
                  key={i}
                  className={classes.barCol}
                  data-v={v === null ? undefined : `${v}%`}
                  data-empty={v === null ? '' : undefined}
                  data-last={i === slots.length - 1 && v !== null ? '' : undefined}
                  style={{ height: v === null ? '10%' : `${Math.max(8, v)}%` }}
                />
              ))}
            </div>
            <div className={classes.tileNote}>
              {stale
                ? last
                  ? `Theo lần báo cáo cuối lúc ${last}`
                  : 'Chưa có số đo'
                : `${history.length} lần đo gần nhất, 5 giây một lần`}
            </div>
          </div>
          <div className={classes.tile}>
            <div className={classes.tileLabel}>Bộ nhớ đang dùng</div>
            {g.memory_used_mb !== null && g.memory_total_mb ? (
              <>
                <div className={classes.tileValue} data-stale={stale ? '' : undefined}>
                  {gb(g.memory_used_mb)} <span className={classes.tileUnit}>/ {gb(g.memory_total_mb)} GB</span>
                </div>
                <div aria-hidden="true" className={classes.meter}>
                  <div
                    className={classes.meterFill}
                    data-tone={memPct !== null && memPct >= 90 ? 'warn' : undefined}
                    data-stale={stale ? '' : undefined}
                    style={{ width: `${memPct ?? 0}%` }}
                  />
                </div>
                <div className={classes.tileNote}>Đã dùng {memPct}% bộ nhớ</div>
              </>
            ) : (
              <>
                <div className={classes.tileValue} data-stale="">
                  Chưa có
                </div>
                <div className={classes.tileNote}>Máy chưa gửi số đo bộ nhớ</div>
              </>
            )}
          </div>
          <div className={classes.tile}>
            <div className={classes.tileLabel}>Nhiệt độ</div>
            <div className={classes.tileValue} data-stale={stale || temperature === null ? '' : undefined}>
              {temperature === null ? 'Chưa có' : `${Math.round(temperature)} °C`}
            </div>
            <div className={classes.tileNote}>
              {temperature === null ? 'Máy chưa gửi số đo nhiệt độ' : 'Theo lần báo cáo gần nhất'}
            </div>
          </div>
          <div className={classes.tile}>
            <div className={classes.tileLabel}>Lần báo cáo cuối</div>
            <div className={classes.tileValue} data-stale={gpu === 'down' || gpu === 'never' ? '' : undefined}>
              {gpu === 'down' ? 'Mất kết nối' : age === null ? 'Chưa có' : `${age} giây trước`}
            </div>
            <div className={classes.tileNote}>
              {gpu === 'down'
                ? `Lần cuối lúc ${last ?? '—'}`
                : gpu === 'slow'
                  ? `Chậm hơn bình thường (${HEARTBEAT_EVERY_S} giây)`
                  : `Máy báo cáo mỗi ${HEARTBEAT_EVERY_S} giây`}
            </div>
          </div>
        </div>
        <h3 className={classes.h3}>{stale ? 'Lần báo cáo cuối, máy đang làm' : 'Máy đang làm gì'}</h3>
        <ul className={classes.list}>
          <li className={classes.doing}>
            <Dot tone={g.current_job_id ? (stale ? 'off' : 'busy') : 'off'} />
            <span className={classes.doingText}>
              {g.current_job_id && stage ? (
                <>
                  <span className={classes.doingWhat}>
                    {STAGE_ACTIVITY[stage]} cho “{job?.title ?? 'một video'}”
                  </span>
                  <span className={classes.muted}>
                    {job ? `Video của ${job.owner_name}, bước ${STAGE_STEP[stage]}` : `Bước ${STAGE_STEP[stage]}`}
                  </span>
                </>
              ) : (
                <>
                  <span className={classes.doingWhat}>Không có video nào đang xử lý</span>
                  <span className={classes.muted}>Máy vẫn giữ sẵn giọng nghe thử cho người dùng</span>
                </>
              )}
            </span>
          </li>
        </ul>
        <TechDetails
          lines={[
            `gpu ${g.name ?? 'chưa có tên'} · online ${g.online} · last_heartbeat ${last ?? 'chưa có'}`,
            `utilization_percent ${g.utilization_percent ?? 'null'} · memory ${g.memory_used_mb ?? 'null'} / ${g.memory_total_mb ?? 'null'} MB · temp ${temperature ?? 'null'}`,
            `current ${g.current_stage ?? '—'} · ${g.current_adapter ?? '—'} · ${g.current_job_id ?? '—'}`,
            `profile ${status.profile}`,
          ]}
        />
      </section>

      <section
        aria-labelledby="workers-title"
        className={`${classes.card} ${classes.fade}`}
        style={{ animationDelay: 'calc(var(--vd-motion-k) * 90ms)' }}
      >
        <h2 id="workers-title" className={classes.h2}>
          Máy chạy việc
        </h2>
        <ul className={`${classes.list} ${classes.workers}`}>
          {workers.map((w) => {
            const p = WORKER_PILL[w.state];
            return (
              <li key={w.name} className={classes.worker}>
                <div className={classes.workerHead}>
                  <span>{w.name}</span>
                  <Pill tone={p.tone} label={w.state === 'idle' ? 'Sẵn sàng' : p.label} />
                </div>
                <span className={classes.muted}>{w.does}</span>
                <span className={classes.workerDetail}>{w.detail}</span>
                <span className={`${classes.muted} vd-num`}>{[w.waiting, w.beat].filter(Boolean).join(' · ')}</span>
              </li>
            );
          })}
        </ul>
        <TechDetails
          lines={[
            'queues: cpu · gpu · gpu_interactive',
            `tasks_queued (gpu_interactive) ${status.queue.tasks_queued}`,
            `heartbeat mỗi ${HEARTBEAT_EVERY_S} s · offline khi quá 30 s`,
            `cpu_worker online ${status.cpu_worker.online} · last_heartbeat ${status.cpu_worker.last_heartbeat ?? 'chưa có'}`,
          ]}
        />
      </section>
    </div>
  );
}

function beatText(state: WorkerState, lastHeartbeat: string | null, now: number): string {
  if (state === 'never') return 'Chưa báo cáo lần nào';
  if (state === 'down') return lastHeartbeat ? `Lần cuối lúc ${formatClock(lastHeartbeat)}` : 'Mất kết nối';
  const age = heartbeatAge(lastHeartbeat, now);
  return age === null ? 'Đang báo cáo' : `Báo cáo ${age} giây trước`;
}

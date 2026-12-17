/**
 * Các khối của Trang chủ (prototype DashboardGold.dc.html): thẻ số dư đen ánh đỏ (số đếm lên, "+N credit" bay lên khi
 * số dư tăng), ô Đang xử lý / Đã xong, lời mời tài khoản mới, "Cần bạn xem", biểu đồ credit 10 ngày, dự án theo
 * trạng thái, "Dự án gần đây" và khung chờ.
 */
import { Button } from '@mantine/core';
import { useState, type CSSProperties, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

import type { Dashboard, JobStatus } from '@/api/types';
import { IconAlertCircle, IconArrowRight, IconCheck, IconChevronRight, IconPlay, IconPlus, IconSubtitles, IconUsers } from '@/shared/components/icons';
import { formatCredits, formatDayAtTime, formatDuration, formatNumber } from '@/shared/format';
import { jobEntryPath, paths } from '@/shared/routes';

import { JobStatusPill, JobThumbnail } from '../Jobs/JobParts';
import { IconWave } from '../Jobs/localIcons';

import classes from './Dashboard.module.css';
import { statusMix, todoItems, usageBars, type TodoItem } from './dashboardView';
import { useCountUp } from './useCountUp';

/** Độ trễ hiện lần lượt (ms, nhân --vd-motion-k). */
function delay(ms: number): CSSProperties {
  return { animationDelay: `calc(var(--vd-motion-k) * ${ms}ms)` };
}

/* ------------------------------------------------------------------ số liệu nhanh */

export interface BalanceCardProps {
  /** Số dư hiện tại (credit); null khi chưa biết. */
  balance: number | null;
  /** Tên trên thẻ (chữ in hoa). */
  name: string | null;
  /** Tài khoản mới có credit tặng: lần đầu hiện "+N credit" bay lên. */
  gift: boolean;
}

/**
 * Thẻ số dư đen ánh đỏ (luôn tối ở cả hai giao diện): số đếm lên từ 0, rồi đếm tiếp mỗi khi số dư đổi; số dư tăng
 * (hoặc credit tặng của tài khoản mới) thì "+N credit" bay lên.
 */
export function BalanceCard({ balance, name, gift }: BalanceCardProps) {
  const shown = useCountUp(balance ?? 0);
  // "Điều chỉnh state khi dữ liệu đổi" ngay khi vẽ: so số dư mới với số dư lần trước.
  const [prev, setPrev] = useState<number | null>(null);
  const [gain, setGain] = useState<{ n: number; id: number } | null>(null);
  if (balance !== prev) {
    setPrev(balance);
    if (balance !== null) {
      const n = prev === null ? (gift ? balance : 0) : balance - prev;
      if (n > 0) setGain({ n, id: (gain?.id ?? 0) + 1 });
    }
  }
  return (
    <li className={`${classes.balance} vd-on-dark`}>
      <div className={classes.balanceTop}>
        <span className={classes.balanceLabel}>Số dư</span>
        <span aria-hidden="true" className={classes.chip} />
      </div>
      <div className={classes.balanceValueRow}>
        <span key={gain?.id ?? 0} className={`${classes.balanceValue} vd-num`} data-bump={gain !== null}>
          {balance === null ? '…' : formatNumber(shown)}
        </span>{' '}
        <span className={classes.balanceUnit}>credit</span>
        {gain ? (
          <span
            key={`gain-${String(gain.id)}`}
            aria-hidden="true"
            className={classes.gain}
            onAnimationEnd={() => setGain(null)}
          >
            +{formatNumber(gain.n)} credit
          </span>
        ) : null}
      </div>
      <div className={classes.balanceFoot}>
        {name ? <span className={`${classes.balanceName} vd-mono`}>{name.toLocaleUpperCase('vi')}</span> : <span />}
        <Link to={paths.credits} className={classes.topup}>
          <IconPlus size={18} strokeWidth={2.6} />
          Nạp credit
        </Link>
      </div>
    </li>
  );
}

export function StatCard({ label, value, kind, index }: { label: string; value: number; kind: 'running' | 'done'; index: number }) {
  return (
    <li className={classes.stat} style={delay(60 + index * 70)}>
      <div className={classes.statHead}>
        <span className={classes.statLabel}>{label}</span>
        <span aria-hidden="true" className={classes.statIcon} data-kind={kind}>
          {kind === 'running' ? (
            <IconWave size={26} barClassName={classes.waveBar} />
          ) : (
            <IconCheck size={26} strokeWidth={2.6} />
          )}
        </span>
      </div>
      <div className={classes.statValueRow}>
        <span className={`${classes.statValue} vd-num`}>{formatNumber(value)}</span>{' '}
        <span className={classes.statUnit}>video</span>
      </div>
    </li>
  );
}

/** Sáu vạch sóng âm của lời mời: vị trí x và độ lệch nhịp (giây). */
const WELCOME_WAVE: readonly (readonly [number, number])[] = [
  [0, 0],
  [10, 0.3],
  [20, 0.6],
  [30, 0.15],
  [40, 0.45],
  [50, 0.75],
];

/** Lời mời lồng video đầu tiên (tài khoản chưa có video): ảnh phim mở làm nền, luôn tối. */
export function WelcomeCard({ text }: { text: string }) {
  return (
    <li className={`${classes.promo} vd-on-dark`} style={delay(90)}>
      <span aria-hidden="true" className={classes.promoBg} />
      <section aria-labelledby="welcome-title" className={classes.promoBody}>
        <svg aria-hidden="true" width="60" height="26" viewBox="0 0 60 26" className={classes.promoWave}>
          {WELCOME_WAVE.map(([x, lag]) => (
            <rect
              key={x}
              className={classes.waveBar}
              x={x}
              y="0"
              width="6"
              height="26"
              rx="3"
              style={{ animationDelay: `-${String(lag)}s` }}
            />
          ))}
        </svg>
        <h2 id="welcome-title" className={classes.promoTitle}>
          Lồng tiếng video đầu tiên của bạn
        </h2>
        <p className={classes.promoText}>{text}</p>
        <div>
          <Button component={Link} to={paths.jobNew} leftSection={<IconPlus size={18} strokeWidth={2.8} />}>
            Lồng tiếng video mới
          </Button>
        </div>
      </section>
    </li>
  );
}

/* ------------------------------------------------------------------ cần bạn xem */

function TodoIcon({ status }: { status: JobStatus }): ReactNode {
  switch (status) {
    case 'awaiting_speakers':
      return <IconUsers size={22} strokeWidth={2.2} />;
    case 'awaiting_review':
      return <IconSubtitles size={22} strokeWidth={2.2} />;
    case 'failed':
      return <IconAlertCircle size={22} strokeWidth={2.4} />;
    default:
      return <IconWave size={22} barClassName={classes.waveBar} />;
  }
}

function todoTone(status: JobStatus): 'warning' | 'danger' | 'run' {
  if (status === 'failed') return 'danger';
  if (status === 'running' || status === 'queued') return 'run';
  return 'warning';
}

/** Bốn vạch tiến độ (4 bước của người dùng) dưới dòng "Bước 2 trên 4". */
function StepSegments({ step }: { step: number }) {
  return (
    <span aria-hidden="true" className={classes.segs}>
      {[1, 2, 3, 4].map((n) => (
        <span key={n} className={classes.seg} data-state={n < step ? 'done' : n === step ? 'current' : 'todo'} />
      ))}
    </span>
  );
}

function TodoRow({ item }: { item: TodoItem }) {
  return (
    <li className={classes.todoRow}>
      <div className={classes.todoMain}>
        <span aria-hidden="true" className={classes.todoIcon} data-tone={todoTone(item.status)}>
          <TodoIcon status={item.status} />
        </span>
        <span className={classes.todoHead}>
          <strong className={classes.todoTitle}>{item.title}</strong>
          <JobStatusPill status={item.status} />
        </span>
      </div>
      <div className={classes.todoBody}>
        <span className={classes.todoText}>{item.text}</span>
        {item.step !== null ? <StepSegments step={item.step} /> : null}
      </div>
      <Link to={item.to} className={classes.todoAction} aria-label={`${item.action}: ${item.title}`}>
        {item.action}
        <IconChevronRight size={16} strokeWidth={2.4} />
      </Link>
    </li>
  );
}

export function TodoCard({ data }: { data: Dashboard }) {
  const items = todoItems(data.recent_jobs);
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="todo-title" className={classes.panel} style={delay(160)}>
      <div className={classes.panelHead}>
        <h2 id="todo-title" className={classes.panelTitle}>
          Cần bạn xem
        </h2>
      </div>
      <ul className={classes.todoList}>
        {items.map((item) => (
          <TodoRow key={item.id} item={item} />
        ))}
      </ul>
    </section>
  );
}

/* ------------------------------------------------------------------ hoạt động */

export function UsageCard({ data, creditsPerMinute }: { data: Dashboard; creditsPerMinute: number }) {
  const bars = usageBars(data.usage_by_day);
  const minutes = Math.floor(data.usage_total / Math.max(1, creditsPerMinute));
  return (
    <section aria-labelledby="usage-title" className={`${classes.panel} ${classes.usage}`} style={delay(220)}>
      <div className={classes.panelHead}>
        <h2 id="usage-title" className={classes.panelTitle}>
          Credit đã dùng 10 ngày qua
        </h2>
        <span className={classes.panelAside}>
          <strong className={`${classes.strong} vd-num`}>{formatCredits(data.usage_total)}</strong> · khoảng{' '}
          {formatNumber(minutes)} phút video
        </span>
      </div>
      <ul aria-label="Credit đã dùng theo ngày" className={classes.bars}>
        {bars.map((bar, i) => (
          <li key={bar.date} aria-label={bar.aria} className={classes.barItem}>
            <span aria-hidden="true" className={`${classes.barValue} vd-num`}>
              {bar.credits > 0 ? formatNumber(bar.credits) : ''}
            </span>
            <span
              aria-hidden="true"
              className={classes.bar}
              data-empty={bar.credits === 0}
              data-today={bar.isToday}
              style={{ height: `${String(bar.height)}px`, ...delay(260 + i * 45) }}
            />
          </li>
        ))}
      </ul>
      <div aria-hidden="true" className={classes.barDays}>
        {bars.map((bar) => (
          <span key={bar.date} className={classes.barDay} data-today={bar.isToday}>
            {bar.day}
          </span>
        ))}
      </div>
      <p className={classes.panelNote}>
        {data.held.credits > 0
          ? `Đang giữ tạm ${formatCredits(data.held.credits)} cho ${formatNumber(data.held.jobs)} video chưa xong, chưa tính vào biểu đồ. `
          : null}
        <Link to={paths.credits} className={classes.inlineLink}>
          Xem lịch sử credit
        </Link>
      </p>
    </section>
  );
}

export function StatusMixCard({ data }: { data: Dashboard }) {
  const rows = statusMix(data.status_counts, data.total_jobs);
  return (
    <section aria-labelledby="mix-title" className={`${classes.panel} ${classes.mix}`} style={delay(280)}>
      <div className={classes.panelHead}>
        <h2 id="mix-title" className={classes.panelTitle}>
          Dự án theo trạng thái
        </h2>
        <span className={classes.panelAside}>
          <strong className={`${classes.strong} vd-num`}>{formatNumber(data.total_jobs)}</strong> dự án
        </span>
      </div>
      <div aria-hidden="true" className={classes.stack}>
        {rows.map((row, i) => (
          <span key={row.key} style={{ flex: `${String(row.count)} 1 0`, background: row.color, ...delay(320 + i * 60) }} />
        ))}
      </div>
      <ul className={classes.mixList}>
        {rows.map((row) => (
          <li key={row.key} className={classes.mixRow}>
            <span aria-hidden="true" className={classes.mixSwatch} style={{ background: row.color }} />
            <span className={classes.mixLabel}>{row.label}</span>
            <span className={`${classes.mixCount} vd-num`}>{formatNumber(row.count)}</span>
            <span className={`${classes.mixPercent} vd-num`}>{row.percent}</span>
          </li>
        ))}
      </ul>
      <Link to={paths.jobs} className={classes.moreLink}>
        Xem dự án của tôi
        <IconChevronRight size={16} strokeWidth={2.4} />
      </Link>
    </section>
  );
}

/* ------------------------------------------------------------------ dự án gần đây */

export function RecentProjects({ data }: { data: Dashboard }) {
  return (
    <section aria-labelledby="recent-title" className={classes.recent}>
      <div className={classes.recentHead}>
        <h2 id="recent-title" className={`${classes.panelTitle} ${classes.recentTitleHead}`} style={delay(300)}>
          Dự án gần đây
        </h2>
        <Link to={paths.jobs} className={classes.moreLink}>
          Xem tất cả
          <IconChevronRight size={16} strokeWidth={2.4} />
        </Link>
      </div>
      <ul className={classes.recentGrid}>
        {data.recent_jobs.map((job, i) => (
          <li key={job.id} className={classes.recentItem} style={delay(340 + i * 70)}>
            <Link to={jobEntryPath(job.id, job.status)} aria-label={`Mở ${job.title}`} className={classes.recentCard}>
              <span aria-hidden="true" className={classes.recentThumb}>
                <JobThumbnail job={job} />
                <span className={classes.play}>
                  <IconPlay size={22} />
                </span>
                <span className={`${classes.recentDuration} vd-mono vd-num`}>{formatDuration(job.duration)}</span>
              </span>
              <span className={classes.recentBody}>
                <span className={classes.recentTitle}>{job.title}</span>
                <JobStatusPill status={job.status} className={classes.badge} />
                <span className={classes.recentFoot}>
                  <span className={`${classes.recentCreated} vd-num`}>{formatDayAtTime(job.created_at)}</span>
                  <span aria-hidden="true" className={classes.open}>
                    Mở
                    <IconArrowRight size={16} strokeWidth={2.4} />
                  </span>
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

/* ------------------------------------------------------------------ khung chờ */

function Bone({ className, style }: { className?: string; style?: CSSProperties }) {
  return <span className={className ? `vd-skeleton ${className}` : 'vd-skeleton'} style={style} />;
}

/** Khung chờ của Trang chủ khi số liệu đang tải lần đầu: giữ bố cục các khối để trang không nhảy. */
export function DashboardSkeleton() {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className={classes.skeleton}>
      <span className="vd-sr-only">Đang tải…</span>
      <div aria-hidden="true" className={classes.glance}>
        <Bone className={classes.skelBlock} style={{ height: 260, borderRadius: 24 }} />
        <Bone className={classes.skelBlock} style={{ height: 260, borderRadius: 20 }} />
        <Bone className={classes.skelBlock} style={{ height: 260, borderRadius: 20 }} />
      </div>
      <div aria-hidden="true" className={`${classes.panel} ${classes.skelPanel}`}>
        <Bone className={classes.skelBlock} style={{ width: 200, height: 28 }} />
        <Bone className={classes.skelBlock} style={{ height: 56 }} />
        <Bone className={classes.skelBlock} style={{ height: 56 }} />
      </div>
      <div aria-hidden="true" className={classes.activity}>
        <Bone className={`${classes.skelBlock} ${classes.usage}`} style={{ height: 340, borderRadius: 20 }} />
        <Bone className={`${classes.skelBlock} ${classes.mix}`} style={{ height: 340, borderRadius: 20 }} />
      </div>
      <div aria-hidden="true" className={classes.recentGrid}>
        {[0, 1, 2, 3].map((i) => (
          <Bone key={i} className={classes.skelBlock} style={{ height: 320, borderRadius: 20 }} />
        ))}
      </div>
    </div>
  );
}

import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import type { AdminStats, SystemStatus } from '@/api/admin';
import {
  IconChevronRight,
  IconCredit,
  IconHeadphones,
  IconServer,
  IconUsers,
} from '@/shared/components/icons';
import { formatMoney, formatNumber, formatTime } from '@/shared/format';
import { paths } from '@/shared/routes';

import { TechDetails } from '../TechDetails';

import classes from './Dashboard.module.css';
import { gpuActivity, monthOf, queueView } from './dashboardModel';

interface TileProps {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  noteTone?: 'success';
  children?: ReactNode;
}

export function StatTile({ label, value, note, noteTone, children }: TileProps) {
  return (
    <div className={classes.tile}>
      <div className={classes.tileLabel}>{label}</div>
      <div className={classes.tileValue}>{value}</div>
      {note ? (
        <div className={classes.tileNote} data-tone={noteTone}>
          {note}
        </div>
      ) : null}
      {children}
    </div>
  );
}

/** Năm ô số liệu đầu trang (tiles của GET /admin/stats). */
export function StatTiles({ stats, today, onIncidents }: { stats: AdminStats; today: string; onIncidents: () => void }) {
  const t = stats.tiles;
  const month = monthOf(today);
  return (
    <div className={classes.tiles}>
      <StatTile
        label="Người dùng"
        value={formatNumber(t.users_total)}
        note={`+${formatNumber(t.users_new_this_week)} người mới tuần này`}
        noteTone="success"
      />
      <StatTile label="Video hôm nay" value={formatNumber(t.jobs_today)} note={`Tính đến ${formatTime(stats.generated_at)}`} />
      <StatTile
        label="Credit đã dùng tháng này"
        value={formatNumber(t.credits_used_this_month)}
        note={`Từ 01/${String(month).padStart(2, '0')} đến hôm nay`}
      />
      <StatTile
        label={`Doanh thu tháng ${month}`}
        value={formatMoney(t.revenue_this_month_vnd)}
        note="Chỉ tính giao dịch thành công"
      />
      <StatTile
        label="Video gặp sự cố 24 giờ qua"
        value={formatNumber(t.jobs_failed_24h)}
        note={t.jobs_failed_24h > 0 ? 'Đã hoàn credit tự động' : 'Không có sự cố nào'}
      >
        {t.jobs_failed_24h > 0 ? (
          <button type="button" className={classes.tileLink} onClick={onIncidents}>
            Xem sự cố
            <IconChevronRight size={16} />
          </button>
        ) : null}
      </StatTile>
    </div>
  );
}

/** Thẻ "Hàng chờ xử lý": 5 chỗ chạy cùng lúc và máy xử lý chính đang làm gì. */
export function QueueCard({ stats, system }: { stats: AdminStats; system: SystemStatus | undefined }) {
  const view = queueView(stats.queue);
  const gpu = system?.gpu;
  const current = gpu?.current_job_id ? system?.queue.items.find((i) => i.job_id === gpu.current_job_id) : undefined;
  const slotCount = (kind: (typeof view.slots)[number]) => view.slots.filter((k) => k === kind).length;
  const slotsLabel = `${slotCount('running')} chỗ đang xử lý, ${slotCount('queued')} chỗ đang xếp hàng, ${view.free} chỗ còn trống`;
  const tech = [
    `running ${view.running} · queued ${view.queued} · limit ${view.limit} (queued + running)`,
    `awaiting_speakers ${stats.queue.awaiting_speakers} · awaiting_review ${stats.queue.awaiting_review}`,
  ];
  if (gpu) {
    const vram =
      gpu.memory_used_mb !== null && gpu.memory_total_mb !== null
        ? ` · vram ${formatNumber(gpu.memory_used_mb / 1024, 1)} / ${formatNumber(gpu.memory_total_mb / 1024, 1)} GB`
        : '';
    const load = gpu.utilization_percent !== null ? `gpu load ${gpu.utilization_percent}%` : 'gpu';
    tech.push(`${load}${vram} · ${gpu.online ? 'online' : 'offline'}`);
    if (gpu.current_job_id) {
      tech.push([gpu.current_stage, gpu.current_adapter, gpu.current_job_id].filter(Boolean).join(' · '));
    }
  }
  return (
    <section aria-labelledby="queue-title" className={classes.card}>
      <div className={classes.cardHead}>
        <h2 id="queue-title" className={classes.cardTitle}>
          Hàng chờ xử lý
        </h2>
        <span className={classes.pill} data-tone={view.badge.tone}>
          {view.badge.label}
        </span>
      </div>
      <p className={classes.headline}>{view.headline}</p>
      <p className={classes.sub}>{view.detail}</p>
      {view.waitingUsers ? <p className={classes.sub}>{view.waitingUsers}</p> : null}
      <div className={classes.slotsHead}>
        <span className={classes.slotsUsed}>
          Đang dùng {Math.min(view.used, view.limit)} trên {view.limit} chỗ
        </span>
        <span className={classes.slotsFree}>Còn trống {view.free} chỗ</span>
      </div>
      <div role="img" aria-label={slotsLabel} className={classes.slots}>
        {view.slots.map((kind, i) => (
          // Ô cố định theo vị trí.
          <span key={i} className={classes.slot} data-kind={kind} />
        ))}
      </div>
      <div aria-hidden="true" className={classes.legend}>
        <span className={classes.legendItem}>
          <span className={classes.legendSwatch} data-kind="running" />
          Đang xử lý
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
      {gpu ? (
        <div className={classes.machine} data-tone={gpu.online ? undefined : 'warning'}>
          <span aria-hidden="true" className={classes.machineIcon}>
            <IconServer size={18} />
          </span>
          <span>
            {!gpu.online ? (
              <>
                <span className={classes.machineTitle}>Máy xử lý chính chưa kết nối</span>
                Video vẫn được nhận và nằm chờ trong hàng cho tới khi máy chạy lại.
              </>
            ) : gpu.current_job_id ? (
              <>
                <span className={classes.machineTitle}>Máy xử lý chính đang bận</span>
                {gpuActivity(gpu.current_stage, current?.title ?? null, current?.owner_name ?? null)}
              </>
            ) : (
              <>
                <span className={classes.machineTitle}>Máy xử lý chính đang rảnh</span>
                Video mới sẽ được xử lý ngay khi có.
              </>
            )}
          </span>
        </div>
      ) : null}
      <Link to={paths.admin.system} className={classes.moreLink}>
        Xem chi tiết ở trang Hệ thống
        <IconChevronRight size={16} />
      </Link>
      <TechDetails lines={tech} />
    </section>
  );
}

const SHORTCUTS = [
  {
    to: paths.admin.users,
    title: 'Điều chỉnh credit cho người dùng',
    note: 'Cộng hoặc trừ credit, kèm lý do',
    icon: <IconUsers size={18} />,
  },
  {
    to: paths.admin.billing,
    title: 'Sửa bảng giá và gói credit',
    note: 'Giá mỗi phút và các gói đang bán',
    icon: <IconCredit size={18} />,
  },
  {
    to: paths.admin.eval,
    title: 'Xem kết quả khảo sát',
    note: 'Điểm chấm giọng lồng tiếng theo từng hệ thống',
    icon: <IconHeadphones size={18} />,
  },
  {
    to: paths.admin.system,
    title: 'Tình trạng máy xử lý',
    note: 'Máy xử lý, hàng chờ và ổ lưu trữ',
    icon: <IconServer size={18} />,
  },
] as const;

export function Shortcuts() {
  return (
    <section aria-labelledby="links-title" className={classes.card}>
      <h2 id="links-title" className={classes.cardTitle}>
        Lối tắt
      </h2>
      <ul className={classes.shortcuts}>
        {SHORTCUTS.map((s) => (
          <li key={s.to}>
            <Link to={s.to} className={classes.shortcut}>
              <span aria-hidden="true" className={classes.shortcutIcon}>
                {s.icon}
              </span>
              <span className={classes.shortcutText}>
                <span className={classes.shortcutTitle}>{s.title}</span>
                <span className={classes.shortcutNote}>{s.note}</span>
              </span>
              <IconChevronRight size={18} className={classes.shortcutChevron} />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

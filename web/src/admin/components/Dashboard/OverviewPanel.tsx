import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import type { AdminStats, SystemStatus } from '@/api/admin';
import {
  IconAlertCircle,
  IconChevronRight,
  IconCredit,
  IconHeadphones,
  IconServer,
  IconUsers,
} from '@/shared/components/icons';
import { formatMoney, formatNumber, formatTime } from '@/shared/format';
import { paths } from '@/shared/routes';

import { TechDetails } from '../TechDetails';

import { CountUp, KitBadge, StatTile } from './AdminKit';
import classes from './Dashboard.module.css';
import { gpuActivity, monthOf, queueView } from './dashboardModel';
import { delay, kit } from './kitStyle';

/** Máy quay (ô "Video hôm nay"), nét như icons.tsx. */
function IconVideo() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M4 6h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z" />
      <path d="M17 10.5l5-3v9l-5-3" />
    </svg>
  );
}

/** Tờ tiền (ô "Doanh thu"). */
function IconMoney() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M3 6h18v12H3z" />
      <circle cx="12" cy="12" r="2.5" />
      <path d="M6.5 9v.01M17.5 15v.01" />
    </svg>
  );
}

/** Năm ô số liệu đầu trang (tiles của GET /admin/stats), số đếm lên khi hiện. */
export function StatTiles({ stats, today, onIncidents }: { stats: AdminStats; today: string; onIncidents: () => void }) {
  const t = stats.tiles;
  const month = monthOf(today);
  const tiles: {
    label: string;
    value: number;
    format: (n: number) => string;
    note: string;
    noteTone?: 'success';
    icon: ReactNode;
    iconTone?: 'danger';
    link?: boolean;
  }[] = [
    {
      label: 'Người dùng',
      value: t.users_total,
      format: formatNumber,
      note: `+${formatNumber(t.users_new_this_week)} người mới tuần này`,
      noteTone: 'success',
      icon: <IconUsers size={20} strokeWidth={1.9} />,
    },
    {
      label: 'Video hôm nay',
      value: t.jobs_today,
      format: formatNumber,
      note: `Tính đến ${formatTime(stats.generated_at)}`,
      icon: <IconVideo />,
    },
    {
      label: 'Credit đã dùng tháng này',
      value: t.credits_used_this_month,
      format: formatNumber,
      note: `Từ 01/${String(month).padStart(2, '0')} đến hôm nay`,
      icon: <IconCredit size={20} strokeWidth={1.9} />,
    },
    {
      label: `Doanh thu tháng ${month}`,
      value: t.revenue_this_month_vnd,
      format: formatMoney,
      note: 'Chỉ tính giao dịch thành công',
      icon: <IconMoney />,
    },
    {
      label: 'Video gặp sự cố 24 giờ qua',
      value: t.jobs_failed_24h,
      format: formatNumber,
      note: t.jobs_failed_24h > 0 ? 'Đã hoàn credit tự động' : 'Không có sự cố nào',
      icon: <IconAlertCircle size={20} strokeWidth={1.9} />,
      iconTone: t.jobs_failed_24h > 0 ? 'danger' : undefined,
      link: t.jobs_failed_24h > 0,
    },
  ];
  return (
    <div className={classes.tiles}>
      {tiles.map((tile, i) => (
        <StatTile
          key={tile.label}
          label={tile.label}
          value={<CountUp value={tile.value} format={tile.format} />}
          note={tile.note}
          noteTone={tile.noteTone}
          icon={tile.icon}
          iconTone={tile.iconTone}
          wait={140 + i * 70}
        >
          {tile.link ? (
            <button type="button" className={`${kit.link} ${classes.tileLink}`} onClick={onIncidents}>
              Xem sự cố
              <IconChevronRight size={16} strokeWidth={2} />
            </button>
          ) : null}
        </StatTile>
      ))}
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
    <section aria-labelledby="queue-title" className={`${kit.card} ${kit.pad} vd-fade-up`} style={delay(420)}>
      <div className={kit.headRow}>
        <h2 id="queue-title" className={kit.title}>
          Hàng chờ xử lý
        </h2>
        <KitBadge tone={view.badge.tone} dot>
          {view.badge.label}
        </KitBadge>
      </div>
      <p className={classes.headline}>{view.headline}</p>
      <p className={kit.text}>{view.detail}</p>
      {view.waitingUsers ? <p className={kit.text}>{view.waitingUsers}</p> : null}
      <div className={classes.slotsHead}>
        <strong className={classes.slotsUsed}>
          Đang dùng {Math.min(view.used, view.limit)} trên {view.limit} chỗ
        </strong>
        <span className={classes.slotsFree}>Còn trống {view.free} chỗ</span>
      </div>
      <div role="img" aria-label={slotsLabel} className={classes.slots}>
        {view.slots.map((kind, i) => (
          // Ô cố định theo vị trí.
          <span key={i} className={`${classes.slot} vd-pop`} data-kind={kind} style={delay(520 + i * 80)} />
        ))}
      </div>
      <div aria-hidden="true" className={classes.legend}>
        <span className={classes.legendItem}>
          <span className={classes.swatch} data-kind="running" />
          Đang xử lý
        </span>
        <span className={classes.legendItem}>
          <span className={classes.swatch} data-kind="queued" />
          Đang xếp hàng
        </span>
        <span className={classes.legendItem}>
          <span className={classes.swatch} />
          Còn trống
        </span>
      </div>
      {gpu ? (
        <div className={classes.machine} data-tone={gpu.online ? undefined : 'warning'}>
          <span aria-hidden="true" className={classes.machineIcon}>
            <IconServer size={20} strokeWidth={1.9} />
          </span>
          <span>
            {!gpu.online ? (
              <>
                <span className={classes.machineTitle}>Máy xử lý chính chưa kết nối</span>
                Video vẫn được nhận và nằm chờ trong hàng cho tới khi máy chạy lại.
              </>
            ) : gpu.current_job_id ? (
              <>
                <span className={classes.machineTitle}>
                  Máy xử lý chính đang bận
                  <span aria-hidden="true" className={`${classes.machineDot} ${kit.live}`} />
                </span>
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
      <Link to={paths.admin.system} className={kit.link}>
        Xem chi tiết ở trang Hệ thống
        <IconChevronRight size={16} strokeWidth={2} />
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
    icon: <IconUsers size={20} strokeWidth={1.9} />,
  },
  {
    to: paths.admin.billing,
    title: 'Sửa bảng giá và gói credit',
    note: 'Giá mỗi phút và các gói đang bán',
    icon: <IconCredit size={20} strokeWidth={1.9} />,
  },
  {
    to: paths.admin.eval,
    title: 'Xem kết quả khảo sát',
    note: 'Điểm chấm giọng lồng tiếng theo từng hệ thống',
    icon: <IconHeadphones size={20} strokeWidth={1.9} />,
  },
  {
    to: paths.admin.system,
    title: 'Tình trạng máy xử lý',
    note: 'Máy xử lý, hàng chờ và ổ lưu trữ',
    icon: <IconServer size={20} strokeWidth={1.9} />,
  },
] as const;

export function Shortcuts() {
  return (
    <section aria-labelledby="links-title" className={`${kit.card} ${kit.pad} vd-fade-up`} style={delay(500)}>
      <h2 id="links-title" className={kit.title}>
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
              <IconChevronRight size={18} strokeWidth={2} className={classes.shortcutChevron} />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

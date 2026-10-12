/**
 * Các khối của Trang chủ (prototype Dashboard.dc.html): biểu đồ credit 10 ngày, dự án theo trạng thái,
 * "Cần bạn xem" và "Dự án gần đây".
 */
import { Link } from 'react-router-dom';

import type { Dashboard } from '@/api/types';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { formatCredits, formatDayAtTime, formatDuration, formatNumber } from '@/shared/format';
import { jobEntryPath, paths } from '@/shared/routes';

import { JobThumbnail } from '../Jobs/JobParts';

import classes from './Dashboard.module.css';
import { statusMix, todoItems, usageBars } from './dashboardView';

export function UsageCard({ data, creditsPerMinute }: { data: Dashboard; creditsPerMinute: number }) {
  const bars = usageBars(data.usage_by_day);
  const minutes = Math.floor(data.usage_total / Math.max(1, creditsPerMinute));
  return (
    <section aria-labelledby="usage-title" className={`${classes.panel} ${classes.usage}`}>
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
        {bars.map((bar) => (
          <li key={bar.date} aria-label={bar.aria} className={classes.barItem}>
            <span aria-hidden="true" className={`${classes.barValue} vd-num`}>
              {bar.credits > 0 ? formatNumber(bar.credits) : ''}
            </span>
            <span
              aria-hidden="true"
              className={classes.bar}
              data-empty={bar.credits === 0}
              style={{ height: `${bar.height}px` }}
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
    <section aria-labelledby="mix-title" className={`${classes.panel} ${classes.mix}`}>
      <div className={classes.panelHead}>
        <h2 id="mix-title" className={classes.panelTitle}>
          Dự án theo trạng thái
        </h2>
        <span className={classes.panelAside}>
          <strong className={`${classes.strong} vd-num`}>{formatNumber(data.total_jobs)}</strong> dự án
        </span>
      </div>
      <div aria-hidden="true" className={classes.stack}>
        {rows.map((row) => (
          <span key={row.key} style={{ flex: `${row.count} 1 0`, background: row.color }} />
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
      <Link to={paths.jobs} className={classes.panelLink}>
        Xem dự án của tôi
      </Link>
    </section>
  );
}

export function TodoCard({ data }: { data: Dashboard }) {
  const items = todoItems(data.recent_jobs);
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="todo-title" className={classes.panel}>
      <div className={classes.panelHead}>
        <h2 id="todo-title" className={classes.panelTitle}>
          Cần bạn xem
        </h2>
      </div>
      <ul className={classes.todoList}>
        {items.map((item) => (
          <li key={item.id} className={classes.todoRow}>
            <span className={classes.todoMain}>
              <span className={classes.todoTitle}>{item.title}</span>
              <StatusBadge status={item.status} />
            </span>
            <span className={classes.todoText}>{item.text}</span>
            <Link to={item.to} className={classes.panelLink} aria-label={`${item.action}: ${item.title}`}>
              {item.action}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function RecentProjects({ data }: { data: Dashboard }) {
  return (
    <section aria-labelledby="recent-title" className={classes.recent}>
      <div className={classes.recentHead}>
        <h2 id="recent-title" className={classes.panelTitle}>
          Dự án gần đây
        </h2>
        <Link to={paths.jobs} className={classes.headLink}>
          Xem tất cả
        </Link>
      </div>
      <ul className={classes.recentGrid}>
        {data.recent_jobs.map((job) => (
          <li key={job.id} className={classes.recentCard}>
            <span aria-hidden="true" className={classes.recentThumb}>
              <JobThumbnail job={job} />
              <span className={`${classes.recentDuration} vd-mono`}>{formatDuration(job.duration)}</span>
            </span>
            <span className={classes.recentBody}>
              <span className={classes.recentTitle}>{job.title}</span>
              <StatusBadge status={job.status} className={classes.badge} />
              <span className={classes.recentFoot}>
                <span className={`${classes.recentCreated} vd-num`}>{formatDayAtTime(job.created_at)}</span>
                <Link
                  to={jobEntryPath(job.id, job.status)}
                  aria-label={`Mở ${job.title}`}
                  className={classes.panelLink}
                >
                  Mở
                </Link>
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

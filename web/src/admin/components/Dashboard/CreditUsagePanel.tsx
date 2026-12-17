import { SegmentedControl } from '@mantine/core';
import { useState } from 'react';

import type { AdminStats, AdminStatsRange } from '@/api/admin';
import { ErrorState } from '@/shared/components/ErrorState';
import { formatNumber, formatTime } from '@/shared/format';

import { Bone, CountUp, SkeletonBlocks, StatTile } from './AdminKit';
import classes from './Dashboard.module.css';
import { chartScale, dayMonth, monthOf, monthSpans, usageSummary, weekdayOf } from './dashboardModel';
import { delay, kit } from './kitStyle';

const RANGES: readonly { value: AdminStatsRange; label: string; days: number; minWidth: number }[] = [
  { value: '7d', label: '7 ngày', days: 7, minWidth: 320 },
  { value: '14d', label: '14 ngày', days: 14, minWidth: 520 },
  { value: '30d', label: '30 ngày', days: 30, minWidth: 600 },
];

const DEFAULT_RANGE = { value: '14d', label: '14 ngày', days: 14, minWidth: 520 } as const;
const PLOT_HEIGHT = 240;
/** Nhịp vẽ dần của prototype: mỗi cột mọc trong 605ms, cột cuối bắt đầu sau 495ms. */
const BAR_STAGGER = 495;
const BAR_GROW = 605;

interface CreditUsagePanelProps {
  range: AdminStatsRange;
  onRangeChange: (range: AdminStatsRange) => void;
  stats: AdminStats | undefined;
  /** Ngày hôm nay theo giờ Việt Nam (2026-10-08). */
  today: string;
  loading: boolean;
  error: unknown;
  onRetry: () => void;
}

/**
 * Tab "Mức sử dụng credit": chọn 7, 14 hoặc 30 ngày (GET /admin/stats?range=), ba ô tóm tắt (số đếm lên) và biểu
 * đồ cột credit mỗi ngày (cột mọc dần từ trái sang). Bấm hoặc rê vào một cột để đọc số của ngày đó; có bảng số cho
 * người dùng trình đọc màn hình.
 */
export function CreditUsagePanel({ range, onRangeChange, stats, today, loading, error, onRetry }: CreditUsagePanelProps) {
  const meta = RANGES.find((r) => r.value === range) ?? DEFAULT_RANGE;
  const [picked, setPicked] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const fresh = stats;
  const days = fresh?.credits_used_daily ?? [];
  const summary = usageSummary(days, today);
  const scale = chartScale(summary.peak?.credits ?? 0);
  const has = (date: string | null) => date !== null && days.some((d) => d.date === date);
  // Mặc định đọc hôm qua (ngày trọn vẹn gần nhất), không có thì ngày cuối.
  const fallback = days.length > 1 ? days[days.length - 2] : days[days.length - 1];
  const selected = has(picked) ? picked : (fallback?.date ?? null);
  const active = has(hover) ? hover : selected;
  const activeDay = days.find((d) => d.date === active);
  const asOf = fresh ? formatTime(fresh.generated_at) : '';
  const dense = days.length > 14;
  const monthNow = monthOf(today);
  const thisMonth = days.filter((d) => monthOf(d.date) === monthNow && d.date.slice(0, 4) === today.slice(0, 4));
  const n = Math.max(1, days.length);

  const dayLabel = (date: string, credits: number) =>
    `${weekdayOf(date)}, ${dayMonth(date)}: ${formatNumber(credits)} credit${date === today ? ` (hôm nay, tính đến ${asOf})` : ''}`;

  return (
    <section aria-labelledby="usage-title" className={classes.usage}>
      <div className={kit.headRow}>
        <h2 id="usage-title" className={`${kit.title} ${classes.usageTitle} vd-fade-up`}>
          Mức sử dụng credit
        </h2>
        <SegmentedControl
          aria-label="Khoảng thời gian"
          value={range}
          onChange={(value) => {
            setPicked(null);
            setHover(null);
            onRangeChange(value as AdminStatsRange);
          }}
          data={RANGES.map((r) => ({ value: r.value, label: r.label }))}
        />
      </div>

      {error && !fresh && !loading ? <ErrorState variant="inline" error={error} onRetry={onRetry} /> : null}
      {!fresh && (loading || !error) ? (
        <SkeletonBlocks
          rows={
            <>
              <div className={kit.tiles}>
                <Bone height={140} />
                <Bone height={140} />
                <Bone height={140} />
              </div>
              <Bone height={420} />
            </>
          }
        />
      ) : null}

      {fresh ? (
        <div key={range} className={classes.usage}>
          <div className={kit.tiles}>
            <StatTile
              label={`Credit đã dùng ${meta.days} ngày qua`}
              value={
                <>
                  <CountUp value={summary.total} format={formatNumber} />
                  <small className={kit.tileUnit}>credit</small>
                </>
              }
              note={`Tương đương khoảng ${formatNumber(Math.round(summary.total / 60))} giờ video`}
            />
            <StatTile
              label="Trung bình mỗi ngày"
              wait={70}
              value={
                <>
                  {summary.average === null ? '—' : <CountUp value={summary.average} format={formatNumber} />}
                  <small className={kit.tileUnit}>credit</small>
                </>
              }
              note="Không tính hôm nay vì chưa hết ngày"
            />
            <StatTile
              label="Ngày dùng nhiều nhất"
              wait={140}
              value={
                <>
                  {summary.peak ? <CountUp value={summary.peak.credits} format={formatNumber} /> : '—'}
                  <small className={kit.tileUnit}>credit</small>
                </>
              }
              note={summary.peak ? `${weekdayOf(summary.peak.date)}, ${dayMonth(summary.peak.date)}` : 'Chưa có dữ liệu'}
            />
          </div>

          <section aria-labelledby="chart-title" className={`${kit.card} ${kit.pad} vd-fade-up`} style={delay(240)}>
            <h3 id="chart-title" className={kit.title}>
              Credit sử dụng {meta.days} ngày qua
            </h3>
            {activeDay ? (
              <p aria-live="polite" className={classes.readout}>
                <b className={classes.readoutDate}>
                  {weekdayOf(activeDay.date)}, {dayMonth(activeDay.date)}
                </b>{' '}
                · {formatNumber(activeDay.credits)} credit
                {activeDay.date === today ? `, tính đến ${asOf}` : ''}
              </p>
            ) : null}
            <div className={classes.chartScroll}>
              <div className={classes.chartInner} style={{ minWidth: meta.minWidth }}>
                <div className={classes.plot}>
                  {scale.ticks.map((tick, i) => {
                    const bottom = (i * PLOT_HEIGHT) / 3;
                    return (
                      <span key={tick} aria-hidden="true">
                        <span className={classes.gridLine} data-base={i === 0 || undefined} style={{ bottom }} />
                        <span className={classes.tick} style={{ bottom }}>
                          {formatNumber(tick)}
                        </span>
                      </span>
                    );
                  })}
                  <div className={classes.bars}>
                    {days.map((d, i) => {
                      const isActive = d.date === active;
                      const showValue = isActive || (!dense && d.date === summary.peak?.date);
                      const label = dayLabel(d.date, d.credits);
                      const height = Math.round((d.credits / scale.top) * PLOT_HEIGHT);
                      const wait = Math.round((i / n) * BAR_STAGGER);
                      return (
                        <button
                          key={d.date}
                          type="button"
                          className={classes.barButton}
                          aria-label={label}
                          aria-pressed={d.date === selected}
                          title={label}
                          onClick={() => setPicked(d.date)}
                          onFocus={() => setPicked(d.date)}
                          onMouseEnter={() => setHover(d.date)}
                          onMouseLeave={() => setHover(null)}
                        >
                          <span
                            className={classes.bar}
                            data-today={d.date === today || undefined}
                            data-active={isActive || undefined}
                            style={{ height, ...delay(wait) }}
                          />
                          {showValue ? (
                            <span
                              aria-hidden="true"
                              className={classes.barValue}
                              style={{ bottom: height, ...delay(picked || hover ? 0 : wait + BAR_GROW) }}
                            >
                              {formatNumber(d.credits)}
                            </span>
                          ) : null}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div aria-hidden="true" className={classes.axis}>
                  {days.map((d, i) => {
                    const isActive = d.date === active;
                    const showTick = !dense || i % 2 === (days.length - 1) % 2 || isActive;
                    return (
                      <span key={d.date} data-active={isActive || undefined}>
                        {showTick ? dayMonth(d.date).slice(0, 2) : ''}
                      </span>
                    );
                  })}
                </div>
                <div
                  aria-hidden="true"
                  className={classes.months}
                  style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }}
                >
                  {monthSpans(days).map((m, i) => (
                    <span key={`${m.month}-${i}`} className={classes.month} style={{ gridColumn: `span ${m.span}` }}>
                      Tháng {m.month}
                    </span>
                  ))}
                </div>
              </div>
            </div>
            <p className={kit.text}>
              {thisMonth.length > 0
                ? `Riêng tháng ${monthNow}, từ 01/${String(monthNow).padStart(2, '0')} đến hôm nay: ${formatNumber(fresh.tiles.credits_used_this_month)} credit. `
                : ''}
              Mỗi credit là một phút video được lồng tiếng.
            </p>
            <details className={classes.tableDetails}>
              <summary>Xem dạng bảng</summary>
              <div role="table" aria-label="Credit sử dụng mỗi ngày" className={classes.dataTable}>
                {days.map((d) => (
                  <div role="row" key={d.date} className={classes.dataRow}>
                    <span role="cell">{dayMonth(d.date)}</span>
                    <strong role="cell" className={classes.dataValue}>
                      {formatNumber(d.credits)} credit{d.date === today ? ` (đến ${asOf})` : ''}
                    </strong>
                  </div>
                ))}
              </div>
            </details>
          </section>
        </div>
      ) : null}
    </section>
  );
}

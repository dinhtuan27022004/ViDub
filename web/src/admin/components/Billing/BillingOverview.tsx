import { Button } from '@mantine/core';
import { Link } from 'react-router-dom';

import type { AdminPack, BankTransfersSummary, TransactionsSummary } from '@/api/adminBilling';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconChevronRight } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { formatMoney, formatNumber, formatPercent } from '@/shared/format';
import { paths } from '@/shared/routes';

import { Bone, CountUp, SkeletonBlocks, StatTile } from '../Dashboard/AdminKit';
import { delay, kit } from '../Dashboard/kitStyle';

import classes from './Billing.module.css';
import type { MonthRange } from './billingModel';
import { SimulatedNotice } from './SimulatedNotice';

/** Số đơn thành công và doanh thu của một gói trong tháng (từ summary lọc theo pack_id). */
export interface PackMonthStat {
  pack: AdminPack;
  succeeded: number;
  revenue: number;
}

export interface BillingOverviewProps {
  month: MonthRange;
  simulated: boolean;
  summary: TransactionsSummary | null;
  summaryError: unknown;
  onRetry: () => void;
  packStats: PackMonthStat[] | null;
  packStatsError: unknown;
  /** tiles.credits_used_this_month của GET /admin/stats; null khi chưa tải được. */
  creditsUsed: number | null;
  /** Tóm tắt tiền vào SePay tháng này (null khi không dùng SePay hoặc chưa tải được). */
  unmatched?: BankTransfersSummary | null;
  onOpenBank?: () => void;
}

/** Tab Tổng quan: bốn ô số liệu tháng này (số đếm lên), doanh thu theo gói (thanh chạy dần) và credit của tháng. */
export function BillingOverview({
  month,
  simulated,
  summary,
  summaryError,
  onRetry,
  packStats,
  packStatsError,
  creditsUsed,
  unmatched = null,
  onOpenBank,
}: BillingOverviewProps) {
  if (!summary) {
    return summaryError ? (
      <div className={kit.card}>
        <ErrorState error={summaryError} onRetry={onRetry} />
      </div>
    ) : (
      <SkeletonBlocks
        label="Đang tải số liệu tháng này…"
        rows={
          <>
            <div className={classes.tiles}>
              {[0, 1, 2, 3].map((i) => (
                <Bone key={i} height={140} />
              ))}
            </div>
            <Bone height={380} />
          </>
        }
      />
    );
  }
  const m = month.month;
  const creditsSold = packStats?.reduce((sum, s) => sum + s.succeeded * s.pack.credits, 0) ?? null;
  const count = (n: number, format: (x: number) => string = formatNumber) => <CountUp value={n} format={format} />;
  const tiles = [
    {
      label: `Doanh thu tháng ${m}`,
      value: count(summary.revenue_vnd, formatMoney),
      note: simulated
        ? `${formatNumber(summary.succeeded)} giao dịch thành công`
        : `${formatNumber(summary.succeeded)} giao dịch thành công · chỉ tính tiền thật`,
    },
    {
      label: `Giao dịch tháng ${m}`,
      value: count(summary.total),
      note: `${summary.succeeded} thành công · ${summary.failed} thất bại · ${summary.pending} đang chờ · ${summary.refunded} đã hoàn tiền${summary.expired ? ` · ${summary.expired} hết hạn` : ''}`,
    },
    {
      label: 'Tỷ lệ thành công',
      value: summary.total ? formatPercent(summary.success_rate) : '—',
      note: summary.total
        ? `${summary.succeeded} trên ${summary.total} giao dịch`
        : `Chưa có giao dịch nào trong tháng ${m}`,
    },
    {
      label: `Credit đã bán tháng ${m}`,
      value: creditsSold === null ? '—' : count(creditsSold),
      note: 'Tính theo số credit của gói ở các giao dịch thành công',
    },
  ];

  return (
    <div className={classes.stack}>
      {simulated ? <SimulatedNotice /> : null}
      {unmatched && unmatched.unmatched_count > 0 ? (
        <Notice
          tone="warning"
          title={`${formatNumber(unmatched.unmatched_count)} khoản tiền đã về nhưng chưa cộng credit`}
          actions={
            onOpenBank ? (
              <Button size="sm" variant="default" onClick={onOpenBank}>
                Xem và xử lý
              </Button>
            ) : undefined
          }
        >
          Tổng {formatMoney(unmatched.unmatched_vnd)} chuyển thiếu, sai nội dung hoặc chuyển trùng. Bạn cộng credit tay
          hoặc chuyển trả tiền cho người dùng.
        </Notice>
      ) : null}
      <div className={classes.tiles}>
        {tiles.map((t, i) => (
          <StatTile key={t.label} label={t.label} value={t.value} note={t.note} wait={i * 70} />
        ))}
      </div>
      <section aria-labelledby="rev-title" className={`${classes.card} vd-fade-up`} style={delay(320)}>
        <div className={classes.revenue}>
          <div className={classes.revenueMain}>
            <h2 id="rev-title" className={classes.h2}>
              Doanh thu tháng {m} theo gói
            </h2>
            <div className={classes.revenueTotal}>{count(summary.revenue_vnd, formatMoney)}</div>
            <RevenueByPack month={m} total={summary.revenue_vnd} stats={packStats} error={packStatsError} />
          </div>
          <div className={classes.revenueSide}>
            <h3 className={classes.h3}>Credit tháng {m}</h3>
            <div className={classes.creditStats}>
              <div className={classes.creditStat}>
                <div className={classes.creditStatLabel}>Đã bán</div>
                <div className={classes.creditStatValue}>{creditsSold === null ? '—' : formatNumber(creditsSold)}</div>
                <div className={classes.creditStatLabel}>credit</div>
              </div>
              <div className={classes.creditStat}>
                <div className={classes.creditStatLabel}>Đã dùng</div>
                <div className={classes.creditStatValue}>{creditsUsed === null ? '—' : formatNumber(creditsUsed)}</div>
                <div className={classes.creditStatLabel}>credit</div>
              </div>
            </div>
            <Link to={paths.admin.dashboard} className={classes.darkLink}>
              Xem mức dùng từng ngày ở Tổng quan
              <IconChevronRight size={16} strokeWidth={2} />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}

function RevenueByPack({
  month,
  total,
  stats,
  error,
}: {
  month: number;
  total: number;
  stats: PackMonthStat[] | null;
  error: unknown;
}) {
  if (!stats) {
    return error ? (
      <p className={classes.sub}>Chưa tải được doanh thu từng gói. Bạn tải lại trang sau ít phút nhé.</p>
    ) : (
      <LoadingState variant="inline" label="Đang tính doanh thu từng gói…" />
    );
  }
  const shown = stats.filter((s) => s.pack.is_active || s.succeeded > 0);
  const unsold = shown.filter((s) => s.succeeded === 0).map((s) => s.pack.name);
  return (
    <>
      <ul aria-label="Doanh thu từng gói" className={classes.revenueList}>
        {shown.map((s, i) => {
          const share = total ? Math.round((s.revenue / total) * 100) : 0;
          return (
            <li key={s.pack.id}>
              <div className={classes.revenueHead}>
                <span>{s.pack.name}</span>
                <span className="vd-num">{formatMoney(s.revenue)}</span>
              </div>
              <div aria-hidden="true" className={classes.bar}>
                <div className={classes.barFill} style={{ width: `${share}%`, ...delay(400 + i * 120) }} />
              </div>
              <div className={classes.hint}>
                {s.succeeded} lượt mua · {share}% doanh thu
              </div>
            </li>
          );
        })}
      </ul>
      <p className={classes.sub}>
        {unsold.length
          ? `${unsold.join(', ')} chưa có lượt mua nào trong tháng ${month}.`
          : `Gói nào cũng có người mua trong tháng ${month}.`}
      </p>
    </>
  );
}

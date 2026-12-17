import { Tabs } from '@mantine/core';
import { useQueries, useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';

import { adminPacksQuery, bankTransfersQuery, publicPacksQuery, transactionsQuery } from '@/api/adminBilling';
import { adminStatsQuery } from '@/api/adminSystem';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';
import { BankTransfersPanel } from '../components/Billing/BankTransfersPanel';
import classes from '../components/Billing/Billing.module.css';
import { KitBadge, KitTabsList } from '../components/Dashboard/AdminKit';
import { currentMonth } from '../components/Billing/billingModel';
import { BillingOverview, type PackMonthStat } from '../components/Billing/BillingOverview';
import { PacksPanel } from '../components/Billing/PacksPanel';
import { PricingPanel } from '../components/Billing/PricingPanel';
import { SimulatedNotice } from '../components/Billing/SimulatedNotice';
import { TransactionsPanel } from '../components/Billing/TransactionsPanel';

const TABS = [
  { key: 'overview', label: 'Tổng quan' },
  { key: 'transactions', label: 'Giao dịch' },
  // Chỉ hiện khi thanh toán thật qua SePay đang bật (docs/adr/1029).
  { key: 'bank', label: 'Tiền vào ngân hàng' },
  { key: 'pricing', label: 'Bảng giá' },
  { key: 'packs', label: 'Gói credit' },
] as const;
type TabKey = (typeof TABS)[number]['key'];

function isTab(value: string | null): value is TabKey {
  return TABS.some((t) => t.key === value);
}

/**
 * /admin/billing — Credit và giao dịch (F66, F67): Tổng quan doanh thu, Giao dịch (lọc, xuất CSV, hoàn tiền), Bảng giá, Gói credit; thanh toán thử (prototype AdminBillingGold.dc.html).
 */
export function AdminBillingPage() {
  usePageTitle('Credit và giao dịch');
  const [params, setParams] = useSearchParams();
  const rawTab = params.get('tab');
  const tabParam: TabKey = isTab(rawTab) ? rawTab : 'overview';
  // Tháng tính một lần khi mở trang (giờ Việt Nam) để khoá cache không đổi mỗi lần vẽ lại.
  const month = useMemo(() => currentMonth(), []);

  const packs = useQuery(adminPacksQuery());
  const publicPacks = useQuery(publicPacksQuery());
  const stats = useQuery(adminStatsQuery());
  const monthSummary = useQuery(transactionsQuery({ from: month.from, to: month.to, page: 1, page_size: 1 }));
  const packList = packs.data?.packs;
  const perPack = useQueries({
    queries: (packList ?? []).map((p) =>
      transactionsQuery({ pack_id: p.id, from: month.from, to: month.to, page: 1, page_size: 1 }),
    ),
  });

  const packStats: PackMonthStat[] | null =
    packList && perPack.every((q) => q.data)
      ? packList.map((pack, i) => {
          const summary = perPack[i]?.data?.summary;
          return { pack, succeeded: summary?.succeeded ?? 0, revenue: summary?.revenue_vnd ?? 0 };
        })
      : null;
  const packStatsError = perPack.find((q) => q.error)?.error ?? null;
  const simulated = publicPacks.data?.simulated ?? false;
  const sepay = publicPacks.data?.provider === 'sepay';
  const pending = monthSummary.data?.summary.pending ?? 0;
  const bankSummary = useQuery({
    ...bankTransfersQuery({ from: month.from, to: month.to, page: 1, page_size: 1 }),
    enabled: sepay,
  });
  const unmatched = sepay ? (bankSummary.data?.summary.unmatched_count ?? 0) : 0;
  const tabs = TABS.filter((t) => t.key !== 'bank' || sepay);

  const tab: TabKey = tabParam === 'bank' && !sepay ? 'overview' : tabParam;
  const pick = (value: string | null) => {
    if (!isTab(value)) return;
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value === 'overview') next.delete('tab');
        else next.set('tab', value);
        return next;
      },
      { replace: true },
    );
  };

  return (
    <>
      <AdminPageHeader title="Credit và giao dịch" />
      <Tabs value={tab} onChange={pick} keepMounted={false}>
        <KitTabsList
          label="Phần của trang Credit và giao dịch"
          className="vd-fade-up"
          items={tabs.map((t) => ({
            value: t.key,
            label: t.label,
            extra:
              t.key === 'transactions' && pending > 0 ? (
                <KitBadge tone="warning" size="sm" className={`${classes.tabCount} vd-pop`}>
                  {pending} đang chờ
                </KitBadge>
              ) : t.key === 'bank' && unmatched > 0 ? (
                <KitBadge tone="danger" size="sm" className={`${classes.tabCount} vd-pop`}>
                  {unmatched} cần xử lý
                </KitBadge>
              ) : undefined,
          }))}
        />

        <Tabs.Panel value="overview" className={classes.panel}>
          <BillingOverview
            month={month}
            simulated={simulated}
            summary={monthSummary.data?.summary ?? null}
            summaryError={monthSummary.error}
            onRetry={() => void monthSummary.refetch()}
            packStats={packStats}
            packStatsError={packStatsError ?? packs.error}
            creditsUsed={stats.data?.tiles.credits_used_this_month ?? null}
            unmatched={bankSummary.data?.summary ?? null}
            onOpenBank={() => pick('bank')}
          />
        </Tabs.Panel>
        {sepay ? (
          <Tabs.Panel value="bank" className={classes.panel}>
            <BankTransfersPanel month={month} />
          </Tabs.Panel>
        ) : null}
        <Tabs.Panel value="transactions" className={classes.panel}>
          <div className={classes.stack}>
            {simulated ? <SimulatedNotice /> : null}
            <TransactionsPanel month={month} packs={packList ?? []} simulated={simulated} />
          </div>
        </Tabs.Panel>
        <Tabs.Panel value="pricing" className={classes.panel}>
          <PricingPanel packs={packList ?? []} />
        </Tabs.Panel>
        <Tabs.Panel value="packs" className={classes.panel}>
          <PacksPanel
            month={month}
            packsQuery={packs}
            soldThisMonth={packStats ? new Map(packStats.map((s) => [s.pack.id, s.succeeded])) : null}
          />
        </Tabs.Panel>
      </Tabs>
    </>
  );
}

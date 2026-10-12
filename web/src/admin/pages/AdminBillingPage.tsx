import { Tabs } from '@mantine/core';
import { useQueries, useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';

import { adminPacksQuery, publicPacksQuery, transactionsQuery } from '@/api/adminBilling';
import { adminStatsQuery } from '@/api/adminSystem';
import { ToneBadge } from '@/shared/components/ToneBadge';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';
import classes from '../components/Billing/Billing.module.css';
import { currentMonth } from '../components/Billing/billingModel';
import { BillingOverview, type PackMonthStat } from '../components/Billing/BillingOverview';
import { PacksPanel } from '../components/Billing/PacksPanel';
import { PricingPanel } from '../components/Billing/PricingPanel';
import { SimulatedNotice } from '../components/Billing/SimulatedNotice';
import { TransactionsPanel } from '../components/Billing/TransactionsPanel';

const TABS = [
  { key: 'overview', label: 'Tổng quan' },
  { key: 'transactions', label: 'Giao dịch' },
  { key: 'pricing', label: 'Bảng giá' },
  { key: 'packs', label: 'Gói credit' },
] as const;
type TabKey = (typeof TABS)[number]['key'];

function isTab(value: string | null): value is TabKey {
  return TABS.some((t) => t.key === value);
}

/**
 * /admin/billing — Credit và giao dịch (F66, F67): Tổng quan doanh thu, Giao dịch (lọc, xuất CSV, hoàn tiền), Bảng giá, Gói credit; thanh toán thử (prototype AdminBilling.dc.html).
 */
export function AdminBillingPage() {
  usePageTitle('Credit và giao dịch');
  const [params, setParams] = useSearchParams();
  const rawTab = params.get('tab');
  const tab: TabKey = isTab(rawTab) ? rawTab : 'overview';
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
  const pending = monthSummary.data?.summary.pending ?? 0;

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
        <Tabs.List aria-label="Phần của trang Credit và giao dịch">
          {TABS.map((t) => (
            <Tabs.Tab key={t.key} value={t.key}>
              {t.label}
              {t.key === 'transactions' && pending > 0 ? (
                <ToneBadge tone="warning" className={classes.tabCount}>
                  {pending} đang chờ
                </ToneBadge>
              ) : null}
            </Tabs.Tab>
          ))}
        </Tabs.List>

        <Tabs.Panel value="overview" pt={16}>
          <BillingOverview
            month={month}
            simulated={simulated}
            summary={monthSummary.data?.summary ?? null}
            summaryError={monthSummary.error}
            onRetry={() => void monthSummary.refetch()}
            packStats={packStats}
            packStatsError={packStatsError ?? packs.error}
            creditsUsed={stats.data?.tiles.credits_used_this_month ?? null}
          />
        </Tabs.Panel>
        <Tabs.Panel value="transactions" pt={16}>
          <div className={classes.stack}>
            {simulated ? <SimulatedNotice /> : null}
            <TransactionsPanel month={month} packs={packList ?? []} simulated={simulated} />
          </div>
        </Tabs.Panel>
        <Tabs.Panel value="pricing" pt={16}>
          <PricingPanel packs={packList ?? []} />
        </Tabs.Panel>
        <Tabs.Panel value="packs" pt={16}>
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

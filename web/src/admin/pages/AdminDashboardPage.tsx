import { Tabs } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { adminStatsQuery, adminSystemStatusQuery, type AdminStatsRange } from '@/api/admin';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconChevronRight } from '@/shared/components/icons';
import { toZonedIsoDate } from '@/shared/format';
import { useHealth } from '@/shared/hooks/useHealth';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import { IncidentsPanel, OrdersPanel } from '../components/Dashboard/ActivityPanels';
import { Bone, KitTabsList, SkeletonBlocks } from '../components/Dashboard/AdminKit';
import { CreditUsagePanel } from '../components/Dashboard/CreditUsagePanel';
import classes from '../components/Dashboard/Dashboard.module.css';
import { browserStorage, readSeen, writeSeen } from '../components/Dashboard/dashboardModel';
import { kit } from '../components/Dashboard/kitStyle';
import { QueueCard, Shortcuts, StatTiles } from '../components/Dashboard/OverviewPanel';
import { AdminPageHeader } from '../components/AdminPageHeader';

const TABS = [
  { value: 'chung', label: 'Tình hình chung' },
  { value: 'credit', label: 'Mức sử dụng credit' },
  { value: 'giao_dich', label: 'Giao dịch mới' },
  { value: 'su_co', label: 'Sự cố cần xem' },
] as const;
type TabKey = (typeof TABS)[number]['value'];

const HEALTH_TEXT = {
  ok: 'Mọi thứ hoạt động bình thường',
  degraded: 'Hệ thống đang chậm',
  down: 'Hệ thống đang gặp sự cố',
  unknown: 'Đang kiểm tra hệ thống',
} as const;

function isTab(value: string | null): value is TabKey {
  return TABS.some((t) => t.value === value);
}

/**
 * /admin — Tổng quan (F65; prototype AdminDashboardGold.dc.html): bốn tab có nền trượt theo tab đang mở, gồm
 * Tình hình chung (5 ô số liệu đếm lên, hàng chờ, lối tắt), Mức sử dụng credit (biểu đồ 7/14/30 ngày vẽ dần),
 * Giao dịch mới và Sự cố cần xem. Dữ liệu từ
 * GET /api/v1/admin/stats (tự làm mới mỗi phút), máy xử lý chính từ GET /api/v1/system/status. Tab đang mở nằm
 * trên URL (?tab=su_co) để mở thẳng từ chỗ khác.
 */
export function AdminDashboardPage() {
  usePageTitle('Tổng quan');
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get('tab');
  const tab: TabKey = isTab(tabParam) ? tabParam : 'chung';
  const [range, setRange] = useState<AdminStatsRange>('14d');
  const [seen, setSeen] = useState<Set<string>>(() => readSeen(browserStorage()));

  const stats = useQuery(adminStatsQuery('14d'));
  const rangeStats = useQuery({ ...adminStatsQuery(range), enabled: tab === 'credit' });
  const system = useQuery(adminSystemStatusQuery());
  const health = useHealth();

  const setTab = (value: string | null) => {
    if (!isTab(value)) return;
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value === 'chung') next.delete('tab');
        else next.set('tab', value);
        return next;
      },
      { replace: true },
    );
  };

  const toggleSeen = (jobId: string) => {
    setSeen((prev) => {
      const next = new Set(prev);
      if (next.has(jobId)) next.delete(jobId);
      else next.add(jobId);
      writeSeen(browserStorage(), next);
      return next;
    });
  };

  const data = stats.data;
  const today = toZonedIsoDate(data?.generated_at ?? new Date());
  const unseen = data ? data.incidents.filter((i) => !seen.has(i.job_id)).length : 0;

  return (
    <>
      <AdminPageHeader
        title="Tổng quan"
        actions={
          <Link to={paths.admin.system} className={`${classes.healthChip} vd-fade-up`}>
            <span aria-hidden="true" className={classes.healthDot} data-status={health.status} />
            {HEALTH_TEXT[health.status]}
            <span className="vd-sr-only">. Mở trang Hệ thống</span>
            <IconChevronRight size={16} strokeWidth={2} />
          </Link>
        }
      />
      {stats.isError && !data ? (
        <div className={`${kit.card} vd-fade-up`}>
          <ErrorState error={stats.error} onRetry={() => void stats.refetch()} />
        </div>
      ) : !data ? (
        <SkeletonBlocks
          rows={
            <>
              <Bone height={56} width="min(620px, 100%)" radius={14} />
              <div className={classes.tiles}>
                {[0, 1, 2, 3, 4].map((i) => (
                  <Bone key={i} height={150} />
                ))}
              </div>
              <div className={classes.columns}>
                <Bone height={420} />
                <Bone height={420} />
              </div>
            </>
          }
        />
      ) : (
        <Tabs value={tab} onChange={setTab} keepMounted={false}>
          <KitTabsList
            label="Phần của trang Tổng quan"
            className="vd-fade-up"
            items={TABS.map((t) => ({
              value: t.value,
              label: t.label,
              extra:
                t.value === 'su_co' && unseen > 0 ? (
                  <span key={unseen} className={`${kit.count} vd-pop`}>
                    {unseen}
                    <span className="vd-sr-only"> chưa xem</span>
                  </span>
                ) : undefined,
            }))}
          />

          <Tabs.Panel value="chung" className={classes.panel}>
            <StatTiles stats={data} today={today} onIncidents={() => setTab('su_co')} />
            <div className={classes.columns}>
              <QueueCard stats={data} system={system.data} />
              <Shortcuts />
            </div>
          </Tabs.Panel>

          <Tabs.Panel value="credit" className={classes.panel}>
            <CreditUsagePanel
              range={range}
              onRangeChange={setRange}
              stats={rangeStats.data}
              today={today}
              loading={rangeStats.isFetching}
              error={rangeStats.error}
              onRetry={() => void rangeStats.refetch()}
            />
          </Tabs.Panel>

          <Tabs.Panel value="giao_dich" className={classes.panel}>
            <OrdersPanel orders={data.recent_orders} />
          </Tabs.Panel>

          <Tabs.Panel value="su_co" className={classes.panel}>
            <IncidentsPanel incidents={data.incidents} seen={seen} onToggleSeen={toggleSeen} />
          </Tabs.Panel>
        </Tabs>
      )}
    </>
  );
}

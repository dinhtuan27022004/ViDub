import { Button } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import { liveDashboardQuery } from '@/api/dashboard';
import { balanceQuery } from '@/api/queries';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconPlus } from '@/shared/components/icons';
import { formatCredits, formatNumber } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import { useMe } from '../auth/useMe';
import {
  BalanceCard,
  DashboardSkeleton,
  RecentProjects,
  StatCard,
  StatusMixCard,
  TodoCard,
  UsageCard,
  WelcomeCard,
} from '../components/Dashboard/DashboardCards';
import classes from '../components/Dashboard/Dashboard.module.css';
import { PageContainer, PageHeader } from '../components/PageContainer';

/**
 * /home — Trang chủ (F72, F77; prototype DashboardGold.dc.html): lời chào, nút Lồng tiếng video mới, thẻ số dư, số
 * video đang xử lý và đã xong, "Cần bạn xem", biểu đồ credit 10 ngày, dự án theo trạng thái, 4 dự án gần đây
 * (GET /api/v1/me/dashboard). Tài khoản chưa có video thấy lời mời lồng video đầu tiên cạnh thẻ số dư.
 */
export function DashboardPage() {
  usePageTitle('Trang chủ');
  const me = useMe();
  const dashboard = useQuery(liveDashboardQuery());
  const balance = useQuery(balanceQuery());
  const data = dashboard.data;
  const balanceValue = data?.balance ?? balance.data?.balance ?? me.data?.credits.balance ?? null;
  const creditsPerMinute = balance.data?.credits_per_minute ?? 1;

  let body: ReactNode;
  if (dashboard.isPending) {
    body = <DashboardSkeleton />;
  } else {
    const isNew = data ? data.total_jobs === 0 : false;
    const hasRecent = data ? data.recent_jobs.length > 0 : false;
    const minutes =
      balance.data?.minutes_available ?? Math.floor((balanceValue ?? 0) / Math.max(1, creditsPerMinute));
    const welcome = data
      ? data.balance > 0
        ? `Bạn có ${formatCredits(data.balance)} tặng, đủ lồng khoảng ${formatNumber(minutes)} phút video tiếng Anh hoặc tiếng Trung.`
        : 'Bạn nạp credit để lồng video tiếng Anh hoặc tiếng Trung đầu tiên nhé.'
      : '';
    const layout = isNew ? 'solo' : data && data.total_jobs > 0 ? 'full' : 'one';
    body = (
      <>
        <ul className={classes.glance} data-layout={layout}>
          <BalanceCard balance={balanceValue} name={me.data?.display_name ?? null} gift={isNew} />
          {data && data.total_jobs > 0 ? (
            <>
              <StatCard
                index={0}
                kind="running"
                label="Đang xử lý"
                value={data.status_counts.queued + data.status_counts.running}
              />
              <StatCard index={1} kind="done" label="Đã xong" value={data.status_counts.completed} />
            </>
          ) : null}
          {isNew ? <WelcomeCard text={welcome} /> : null}
        </ul>
        {dashboard.isError && !data ? (
          <ErrorState error={dashboard.error} onRetry={() => void dashboard.refetch()} />
        ) : null}
        {data && !isNew ? (
          <>
            <TodoCard data={data} />
            {hasRecent ? (
              <>
                <div className={classes.activity}>
                  <UsageCard data={data} creditsPerMinute={creditsPerMinute} />
                  <StatusMixCard data={data} />
                </div>
                <RecentProjects data={data} />
              </>
            ) : null}
          </>
        ) : null}
      </>
    );
  }

  return (
    <PageContainer layout="stack">
      <PageHeader
        title={me.data ? `Chào ${me.data.display_name}` : 'Trang chủ'}
        actions={
          <Button component={Link} to={paths.jobNew} size="lg" leftSection={<IconPlus size={20} strokeWidth={2.8} />}>
            Lồng tiếng video mới
          </Button>
        }
      />
      <div className={classes.sections}>{body}</div>
    </PageContainer>
  );
}

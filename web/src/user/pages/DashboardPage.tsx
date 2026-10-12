import { Button } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import { liveDashboardQuery } from '@/api/dashboard';
import { balanceQuery } from '@/api/queries';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconPlus } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { formatCredits, formatNumber } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import { useMe } from '../auth/useMe';
import { RecentProjects, StatusMixCard, TodoCard, UsageCard } from '../components/Dashboard/DashboardCards';
import classes from '../components/Dashboard/Dashboard.module.css';
import { PageContainer, PageHeader } from '../components/PageContainer';

function NewVideoButton() {
  return (
    <Button component={Link} to={paths.jobNew} leftSection={<IconPlus />}>
      Lồng tiếng video mới
    </Button>
  );
}

/**
 * /home — Trang chủ (F72, F77; prototype Dashboard.dc.html): lời chào, nút Lồng tiếng video mới, số dư, số video
 * đang xử lý và đã xong, "Cần bạn xem", biểu đồ credit 10 ngày, dự án theo trạng thái, 4 dự án gần đây
 * (GET /api/v1/me/dashboard). Tài khoản chưa có video thấy lời mời lồng video đầu tiên.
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
    body = <LoadingState />;
  } else if (dashboard.isError) {
    body = <ErrorState error={dashboard.error} onRetry={() => void dashboard.refetch()} />;
  } else {
    const isNew = data ? data.total_jobs === 0 : false;
    const hasRecent = data ? data.recent_jobs.length > 0 : false;
    const minutes =
      balance.data?.minutes_available ?? Math.floor((balanceValue ?? 0) / Math.max(1, creditsPerMinute));
    body = data ? (
      <>
        {isNew ? null : (
          <>
            <TodoCard data={data} />
            {hasRecent ? (
              <div className={classes.activity}>
                <UsageCard data={data} creditsPerMinute={creditsPerMinute} />
                <StatusMixCard data={data} />
              </div>
            ) : null}
          </>
        )}
        {isNew ? (
          <section aria-labelledby="welcome-title" className={classes.welcome}>
            <h2 id="welcome-title" className={classes.panelTitle}>
              Lồng tiếng video đầu tiên của bạn
            </h2>
            <p className={classes.welcomeText}>
              {data.balance > 0
                ? `Bạn có ${formatCredits(data.balance)} tặng, đủ lồng khoảng ${formatNumber(minutes)} phút video tiếng Anh hoặc tiếng Trung.`
                : 'Bạn nạp credit để lồng video tiếng Anh hoặc tiếng Trung đầu tiên nhé.'}
            </p>
            <NewVideoButton />
          </section>
        ) : null}
        {hasRecent ? <RecentProjects data={data} /> : null}
      </>
    ) : null;
  }

  const stats = data && data.total_jobs > 0
    ? [
        { label: 'Đang xử lý', value: data.status_counts.queued + data.status_counts.running },
        { label: 'Đã xong', value: data.status_counts.completed },
      ]
    : [];

  return (
    <PageContainer layout="stack">
      <PageHeader title={me.data ? `Chào ${me.data.display_name}` : 'Trang chủ'} actions={<NewVideoButton />} />
      <ul className={classes.glance}>
        <li className={classes.stat}>
          <span className={classes.statLabel}>Số dư</span>
          <span className={`${classes.statValue} vd-num`}>
            {balanceValue === null ? '…' : formatNumber(balanceValue)} <span className={classes.statUnit}>credit</span>
          </span>
          <Link to={paths.credits} className={classes.statLink}>
            Nạp credit
          </Link>
        </li>
        {stats.map((stat) => (
          <li key={stat.label} className={classes.stat}>
            <span className={classes.statLabel}>{stat.label}</span>
            <span className={`${classes.statValue} vd-num`}>
              {formatNumber(stat.value)} <span className={classes.statUnit}>video</span>
            </span>
          </li>
        ))}
      </ul>
      {body}
    </PageContainer>
  );
}

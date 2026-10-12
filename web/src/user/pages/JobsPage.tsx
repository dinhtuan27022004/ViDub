import { ActionIcon, Button } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useState, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { balanceQuery, jobsListQuery } from '@/api/queries';
import type { JobListItem, JobStatusCounts } from '@/api/types';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { HealthBanner } from '@/shared/components/HealthBanner';
import { IconClose, IconFilm, IconPlus, IconSearch } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { Pager } from '@/shared/components/Pager';
import { formatCredits } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { isJobActive } from '@/shared/jobStatus';
import { paths } from '@/shared/routes';

import { JobCard } from '../components/Jobs/JobCard';
import type { JobActionKind } from '../components/Jobs/JobActionDialog';
import { transitionMessage, type JobMessage } from '../components/Jobs/jobMessages';
import classes from '../components/Jobs/Jobs.module.css';
import {
  JOBS_REFRESH_MS,
  emptyFilteredText,
  jobsListParams,
  readJobsView,
  writeJobsView,
  type JobsViewState,
} from '../components/Jobs/jobsList';
import { JobsToolbar } from '../components/Jobs/JobsToolbar';
import { JobTable } from '../components/Jobs/JobTable';
import { PageContainer, PageHeader } from '../components/PageContainer';

const STEPS = [
  { title: 'Tải video lên', text: 'MP4, MKV, MOV hoặc WEBM, tối đa 10 phút.' },
  { title: 'Xem lại phụ đề', text: 'Sửa vài câu nếu cần, hệ thống gợi ý giúp bạn.' },
  { title: 'Tải video lồng tiếng', text: 'Video MP4 tiếng Việt và phụ đề đi kèm.' },
] as const;

function hasAnyVideo(counts: JobStatusCounts | undefined): boolean {
  return counts ? Object.values(counts).some((n) => n > 0) : false;
}

/**
 * /jobs — Dự án của tôi (F30–F33, F39; prototype Jobs.dc.html): lưới hoặc bảng video, tìm, lọc theo trạng thái
 * (kèm số video), sắp xếp, phân trang; mỗi video có tải về, mở trang phù hợp, lồng lại, huỷ, xoá với hộp xác nhận;
 * banner báo kết quả và khi video đổi trạng thái (xong, chờ bạn duyệt, gặp sự cố kèm credit được hoàn).
 */
export function JobsPage() {
  usePageTitle('Dự án của tôi');
  const [searchParams, setSearchParams] = useSearchParams();
  const view = readJobsView(searchParams);
  const [q, setQ] = useState(view.q);
  const [debouncedQ] = useDebouncedValue(q, 300);
  const [open, setOpen] = useState<{ jobId: string; kind: JobActionKind } | null>(null);
  const [message, setMessage] = useState<JobMessage | null>(null);

  const update = (patch: Partial<JobsViewState>) => {
    setOpen(null);
    setSearchParams(writeJobsView({ ...view, ...patch }), { replace: true });
  };

  // Ô tìm gõ tới đâu, URL theo tới đó (trễ 300 ms), về trang 1.
  useEffect(() => {
    if (debouncedQ !== view.q) {
      setSearchParams(writeJobsView({ ...view, q: debouncedQ, page: 1 }), { replace: true });
    }
    // Chỉ chạy khi từ khoá đã trễ đổi.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedQ]);

  const params = jobsListParams(view, view.q);
  const list = useQuery({
    ...jobsListQuery(params),
    refetchInterval: (query) =>
      query.state.data?.items.some((item) => isJobActive(item.status)) ? JOBS_REFRESH_MS : false,
  });
  const balance = useQuery(balanceQuery());

  // Video đổi trạng thái giữa hai lần tải danh sách: báo bằng banner (xong, chờ bạn duyệt, gặp sự cố...).
  // So sánh ngay khi vẽ (không qua effect) theo cách "điều chỉnh state khi dữ liệu đổi" của React.
  const [lastData, setLastData] = useState(list.data);
  const [known, setKnown] = useState<ReadonlyMap<string, JobListItem>>(() => new Map());
  if (list.data !== lastData) {
    setLastData(list.data);
    if (list.data) {
      const next = new Map(known);
      let latest: JobMessage | null = null;
      for (const item of list.data.items) {
        const prev = known.get(item.id);
        // Video vừa được thao tác đã có banner kết quả riêng; chỉ banner "đang làm" (info) mới được thay tiếp.
        const handled = message?.jobId === item.id && message.tone !== 'info';
        if (prev && !handled) latest = transitionMessage(prev, item) ?? latest;
        next.set(item.id, item);
      }
      setKnown(next);
      if (latest) setMessage(latest);
    }
  }

  const counts = list.data?.status_counts ?? null;
  const hasVideos = hasAnyVideo(list.data?.status_counts);
  const items = list.data?.items ?? [];
  const pageCount = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;
  const activeExists = counts ? counts.queued + counts.running > 0 : false;

  // Trang hiện tại vượt quá số trang (ví dụ vừa xoá video cuối của trang cuối): lùi về trang cuối.
  useEffect(() => {
    if (list.data?.items.length === 0 && view.page > pageCount) {
      setSearchParams(writeJobsView({ ...view, page: pageCount }), { replace: true });
    }
  }, [list.data, view, pageCount, setSearchParams]);

  const onAction = (jobId: string, kind: JobActionKind | null) => setOpen(kind ? { jobId, kind } : null);
  const onDone = (msg: JobMessage) => setMessage(msg);

  let content: ReactNode;
  if (list.isPending) {
    content = <LoadingState />;
  } else if (list.isError && !list.data) {
    content = <ErrorState error={list.error} onRetry={() => void list.refetch()} />;
  } else if (!hasVideos) {
    const credit = balance.data;
    content = (
      <EmptyState
        icon={<IconFilm size={26} />}
        title="3 bước để có video lồng tiếng Việt"
        description="Bạn chưa có video nào. Tải lên một đoạn phim tiếng Anh hoặc tiếng Trung, hệ thống sẽ lồng tiếng Việt cho bạn."
        actions={
          <Button component={Link} to={paths.jobNew}>
            Lồng tiếng video đầu tiên
          </Button>
        }
        footnote={
          credit
            ? `Bạn đang có ${formatCredits(credit.balance)}, đủ lồng khoảng ${credit.minutes_available} phút video.`
            : undefined
        }
      >
        <ol className={classes.steps}>
          {STEPS.map((step, i) => (
            <li key={step.title} className={classes.step}>
              <span aria-hidden="true" className={classes.stepNum}>
                {i + 1}
              </span>
              <span className={classes.stepText}>
                <span className={classes.stepTitle}>{step.title}</span>
                {step.text}
              </span>
            </li>
          ))}
        </ol>
      </EmptyState>
    );
  } else if (items.length === 0) {
    const empty = emptyFilteredText(view);
    content = (
      <EmptyState
        iconTone="neutral"
        icon={<IconSearch size={24} />}
        title={empty.title}
        description={empty.text || undefined}
        actions={
          <Button
            variant="default"
            onClick={() => {
              if (view.q.trim()) {
                setQ('');
                update({ q: '', page: 1 });
              } else {
                update({ filter: 'all', page: 1 });
              }
            }}
          >
            {empty.button}
          </Button>
        }
      />
    );
  } else {
    content = (
      <>
        <h2 className="vd-sr-only">Danh sách dự án</h2>
        {view.layout === 'rows' ? (
          <JobTable
            jobs={items}
            sort={view.sort}
            statusCounts={counts}
            open={open}
            onAction={onAction}
            onDone={onDone}
          />
        ) : (
          <div className={classes.grid}>
            {items.map((job) => (
              <JobCard
                key={job.id}
                job={job}
                statusCounts={counts}
                openAction={open?.jobId === job.id ? open.kind : null}
                onAction={(kind) => onAction(job.id, kind)}
                onDone={onDone}
              />
            ))}
          </div>
        )}
        <div className={classes.pager}>
          <Pager
            page={view.page}
            pageCount={pageCount}
            disabled={list.isFetching && list.isPlaceholderData}
            onChange={(page) => update({ page })}
          />
        </div>
      </>
    );
  }

  return (
    <PageContainer>
      <PageHeader
        title="Dự án của tôi"
        actions={
          hasVideos ? (
            <ActionIcon
              component={Link}
              to={paths.jobNew}
              size={44}
              variant="filled"
              aria-label="Lồng tiếng video mới"
              title="Lồng tiếng video mới"
            >
              <IconPlus />
            </ActionIcon>
          ) : undefined
        }
      />
      <div className={classes.banners}>
        <HealthBanner hasActiveJobs={activeExists} />
      </div>
      {hasVideos ? (
        <JobsToolbar
          q={q}
          filter={view.filter}
          sort={view.sort}
          layout={view.layout}
          counts={counts}
          onQueryChange={setQ}
          onFilterChange={(filter) => update({ filter, page: 1 })}
          onSortChange={(sort) => update({ sort, page: 1 })}
          onLayoutChange={(layout) => update({ layout })}
        />
      ) : null}
      <div role="status" aria-live="polite" className={classes.messageSlot}>
        {message ? (
          <Notice
            tone={message.tone}
            role="none"
            title={message.title}
            actions={
              <>
                {message.link ? (
                  <Button component={Link} to={message.link.to} variant="default" size="sm">
                    {message.link.label}
                  </Button>
                ) : null}
                <ActionIcon variant="subtle" color="gray" aria-label="Đóng thông báo" onClick={() => setMessage(null)}>
                  <IconClose size={16} />
                </ActionIcon>
              </>
            }
          >
            {message.text}
          </Notice>
        ) : null}
      </div>
      {list.isError && list.data ? (
        <ErrorState variant="inline" error={list.error} onRetry={() => void list.refetch()} />
      ) : null}
      {content}
    </PageContainer>
  );
}

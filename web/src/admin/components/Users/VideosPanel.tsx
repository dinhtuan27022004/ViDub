import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';

import { adminJobsQuery, type AdminUserDetail } from '@/api/admin';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconFilm } from '@/shared/components/icons';
import { Pager } from '@/shared/components/Pager';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { formatDateTime, formatDuration, formatNumber } from '@/shared/format';

import { Bone, SkeletonBlocks } from '../Dashboard/AdminKit';
import { incidentProblem } from '../Dashboard/dashboardModel';
import { delay, kit } from '../Dashboard/kitStyle';
import { TechDetails } from '../TechDetails';

import classes from './Users.module.css';
import { jobCreditText } from './usersModel';

const VIDEO_PAGE_SIZE = 5;

/**
 * Tab "Video": video của người dùng, chỉ để xem (GET /admin/jobs?user_id=), không mở hay sửa được từ đây.
 */
export function VideosPanel({ detail }: { detail: AdminUserDetail }) {
  const [page, setPage] = useState(1);
  const userId = detail.user.id;
  const jobs = useQuery(adminJobsQuery({ user_id: userId, page, page_size: VIDEO_PAGE_SIZE }));
  const data = jobs.data;
  const pageCount = data ? Math.max(1, Math.ceil(data.total / VIDEO_PAGE_SIZE)) : 1;
  const from = data ? (data.page - 1) * VIDEO_PAGE_SIZE + 1 : 0;
  const shown = data?.items.length ?? 0;
  const foot = data
    ? pageCount > 1
      ? `Đang hiện video ${formatNumber(from)} đến ${formatNumber(from + shown - 1)} trong ${formatNumber(data.total)} video.`
      : `Đang hiện ${formatNumber(shown)} trong ${formatNumber(data.total)} video.`
    : '';
  const name = detail.user.display_name;

  return (
    <section aria-labelledby="videos-title" className={`${kit.card} ${kit.pad} vd-fade-up`}>
      <div className={kit.headRow}>
        <h3 id="videos-title" className={kit.title}>
          Video gần đây
        </h3>
        <span className={classes.hint}>{formatNumber(data?.total ?? detail.jobs.total)} video</span>
      </div>
      <p className={classes.muted}>Danh sách chỉ để xem. Video là của người dùng nên bạn không mở hay sửa được từ đây.</p>
      {jobs.isError && !data ? (
        <ErrorState variant="inline" error={jobs.error} onRetry={() => void jobs.refetch()} />
      ) : !data ? (
        <SkeletonBlocks
          rows={[0, 1, 2].map((i) => (
            <Bone key={i} height={110} radius={16} />
          ))}
        />
      ) : data.items.length === 0 ? (
        <p className={classes.foot}>{name} chưa có video nào.</p>
      ) : (
        <ul aria-label={`Video của ${name}`} className={classes.videos} aria-busy={jobs.isFetching || undefined}>
          {data.items.map((job, i) => (
            <li key={job.id} className={`${classes.video} vd-fade-up`} style={delay(i * 60)}>
              <span className={classes.videoMain}>
                <span aria-hidden="true" className={classes.thumb}>
                  <IconFilm size={28} />
                  <span className={classes.thumbDuration}>{formatDuration(job.duration)}</span>
                </span>
                <span className={classes.videoText}>
                  <span className={classes.videoTitle}>{job.title}</span>
                  <span className={classes.videoMeta}>
                    {formatDuration(job.duration)} · Tạo lúc {formatDateTime(job.created_at)}
                  </span>
                  {job.status === 'failed' && job.error_code ? (
                    <span className={classes.videoProblem}>{incidentProblem(job.error_code)}</span>
                  ) : null}
                </span>
              </span>
              <span className={classes.videoSide}>
                <span className={classes.videoCredit}>{jobCreditText(job)}</span>
                <StatusBadge status={job.status} audience="admin" />
              </span>
            </li>
          ))}
        </ul>
      )}
      {data && data.total > 0 ? (
        <div className={classes.pagerWrap} data-align="split">
          <Pager
            page={page}
            pageCount={pageCount}
            onChange={setPage}
            label="Trang danh sách video"
            summary={foot}
            hideWhenSingle={false}
            disabled={jobs.isFetching}
          />
        </div>
      ) : null}
      {data && data.items.length > 0 ? (
        <TechDetails
          lines={data.items.map((j) => `${j.title}: ${j.id}${j.error_code ? ` · ${j.error_code}` : ''}`)}
        />
      ) : null}
    </section>
  );
}

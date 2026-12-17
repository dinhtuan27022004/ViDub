import { Fragment } from 'react';
import { Link } from 'react-router-dom';

import type { JobListItem, JobSort, JobStatusCounts } from '@/api/types';
import { formatDate, formatDuration, formatTime } from '@/shared/format';
import { isJobActive } from '@/shared/jobStatus';
import { jobEntryPath } from '@/shared/routes';

import { JobActionDialog, type JobActionKind } from './JobActionDialog';
import { DeleteButton, DownloadButton, JobActionsMenu, JobStatusPill, JobThumbnail } from './JobParts';
import classes from './Jobs.module.css';
import type { JobMessage } from './jobMessages';
import { creditLabel, languageLabel } from './jobPresentation';

export interface JobTableProps {
  jobs: readonly JobListItem[];
  sort: JobSort;
  statusCounts: JobStatusCounts | null;
  open: { jobId: string; kind: JobActionKind } | null;
  onAction: (jobId: string, kind: JobActionKind | null) => void;
  onDone: (message: JobMessage) => void;
}

type AriaSort = 'ascending' | 'descending' | 'none';

const COLUMNS = 8;

/**
 * Dạng Danh sách (mục 5.26 của prototype, JobsGold.dc.html): bảng trong khung cuộn ngang riêng, cột sắp xếp có
 * aria-sort; hộp xác nhận mở thành một hàng ngay dưới video.
 */
export function JobTable({ jobs, sort, statusCounts, open, onAction, onDone }: JobTableProps) {
  const sortName: AriaSort = sort === 'title' ? 'ascending' : 'none';
  const sortDuration: AriaSort = sort === 'longest' ? 'descending' : 'none';
  const sortCreated: AriaSort = sort === 'newest' ? 'descending' : sort === 'oldest' ? 'ascending' : 'none';
  return (
    <div className={classes.tableBox}>
      <table className={classes.table} aria-label="Dự án của tôi">
        <thead>
          <tr>
            <th scope="col" className={classes.thumbCol}>
              Video
            </th>
            <th scope="col" aria-sort={sortName}>
              Tên video
            </th>
            <th scope="col">Trạng thái</th>
            <th scope="col">Ngôn ngữ</th>
            <th scope="col" aria-sort={sortDuration}>
              Độ dài
            </th>
            <th scope="col">Credit</th>
            <th scope="col" aria-sort={sortCreated}>
              Ngày tạo
            </th>
            <th scope="col">
              <span className="vd-sr-only">Thao tác</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {jobs.map((job) => {
            const kind = open?.jobId === job.id ? open.kind : null;
            return (
              <Fragment key={job.id}>
                <tr data-open={kind !== null} className={classes.row}>
                  <td className={classes.thumbCol}>
                    <span className={classes.rowThumb} aria-hidden="true">
                      <JobThumbnail job={job} />
                    </span>
                  </td>
                  <td>
                    <Link className={classes.rowTitle} to={jobEntryPath(job.id, job.status)}>
                      {job.title}
                    </Link>
                    {job.is_sample ? <span className={classes.rowExample}>Ví dụ có sẵn</span> : null}
                  </td>
                  <td>
                    <span className={classes.rowStatus}>
                      <JobStatusPill status={job.status} />
                      {isJobActive(job.status) ? (
                        <span className={`${classes.rowPercent} vd-num`}>
                          {Math.max(0, Math.min(100, Math.floor(job.progress * 100)))}%
                        </span>
                      ) : null}
                    </span>
                  </td>
                  <td className={classes.muted}>{languageLabel(job.source_lang, job.detected_lang)}</td>
                  <td className={`${classes.rowDuration} vd-mono vd-num`}>{formatDuration(job.duration)}</td>
                  <td className={classes.nowrap}>{creditLabel(job)}</td>
                  <td className={`${classes.nowrap} vd-num`}>
                    <span className={classes.rowDate}>{formatDate(job.created_at)}</span>
                    <span className={classes.muted}>{formatTime(job.created_at)}</span>
                  </td>
                  <td className={classes.actionsCol}>
                    <span className={classes.rowActions}>
                      <DownloadButton job={job} />
                      <JobActionsMenu job={job} onAction={(k) => onAction(job.id, k)} />
                      <DeleteButton
                        job={job}
                        expanded={kind === 'delete'}
                        onOpen={() => onAction(job.id, 'delete')}
                      />
                    </span>
                  </td>
                </tr>
                {kind ? (
                  <tr className={classes.dialogRow}>
                    <td colSpan={COLUMNS}>
                      <div className={classes.rowDialog}>
                        <JobActionDialog
                          item={job}
                          kind={kind}
                          statusCounts={statusCounts}
                          headingLevel={3}
                          onClose={() => onAction(job.id, null)}
                          onDone={(message) => {
                            onAction(job.id, null);
                            onDone({ ...message, jobId: job.id });
                          }}
                        />
                      </div>
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

import { useId } from 'react';
import { Link } from 'react-router-dom';

import type { JobListItem, JobStatusCounts } from '@/api/types';
import { IconClock, IconCredit } from '@/shared/components/icons';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { formatDayAtTime, formatDuration } from '@/shared/format';
import { isJobActive } from '@/shared/jobStatus';
import { jobEntryPath } from '@/shared/routes';

import { JobActionDialog, type JobActionKind } from './JobActionDialog';
import { DeleteButton, DownloadButton, JobActionsMenu, JobThumbnail, ProgressRing } from './JobParts';
import classes from './Jobs.module.css';
import type { JobMessage } from './jobMessages';
import { creditLabel, creditNumber, languageLabel, progressCaption } from './jobPresentation';

export interface JobCardProps {
  job: JobListItem;
  statusCounts: JobStatusCounts | null;
  /** Hộp xác nhận đang mở trên thẻ này. */
  openAction: JobActionKind | null;
  onAction: (kind: JobActionKind | null) => void;
  onDone: (message: JobMessage) => void;
}

/**
 * Thẻ một video ở dạng Lưới (prototype Jobs.dc.html): ảnh thu nhỏ có độ dài, tên (bấm cả thẻ để mở), vòng tiến độ
 * khi đang chạy hoặc chấm trạng thái, ngôn ngữ, credit và ngày tạo, rồi các nút tải về, thao tác khác, xoá.
 */
export function JobCard({ job, statusCounts, openAction, onAction, onDone }: JobCardProps) {
  const titleId = useId();
  const active = isJobActive(job.status);
  const credits = creditLabel(job);
  return (
    <article className={classes.card} aria-labelledby={titleId} data-open={openAction !== null}>
      <div className={classes.thumb}>
        <JobThumbnail job={job} />
        {job.is_sample ? (
          <span className={classes.example}>Ví dụ có sẵn</span>
        ) : null}
        <span className={`${classes.duration} vd-mono`}>
          <span className="vd-sr-only">Dài </span>
          {formatDuration(job.duration)}
        </span>
      </div>
      <div className={classes.body}>
        <div className={classes.titleRow}>
          <h3 id={titleId} className={classes.title}>
            <Link className={classes.cardLink} to={jobEntryPath(job.id, job.status)}>
              {job.title}
            </Link>
          </h3>
          {active ? (
            <ProgressRing title={job.title} percent={job.progress * 100} caption={progressCaption(job)} />
          ) : (
            <StatusBadge status={job.status} variant="dot" className={classes.dot} />
          )}
        </div>
        <div className={classes.lang}>{languageLabel(job.source_lang, job.detected_lang)}</div>
        {openAction ? (
          <JobActionDialog
            item={job}
            kind={openAction}
            statusCounts={statusCounts}
            headingLevel={4}
            onClose={() => onAction(null)}
            onDone={(message) => {
              onAction(null);
              onDone({ ...message, jobId: job.id });
            }}
          />
        ) : null}
        <div className={`${classes.footer} ${classes.above}`}>
          <span className={classes.footMeta}>
            <span title={credits} aria-label={credits} className={`${classes.credit} vd-num`}>
              <IconCredit size={14} />
              {creditNumber(job)}
            </span>
            <span className={`${classes.created} vd-num`}>
              <IconClock size={14} />
              {formatDayAtTime(job.created_at)}
            </span>
          </span>
          <span className={classes.footActions}>
            <DownloadButton job={job} />
            <JobActionsMenu job={job} onAction={onAction} />
            <DeleteButton job={job} expanded={openAction === 'delete'} onOpen={() => onAction('delete')} />
          </span>
        </div>
      </div>
    </article>
  );
}

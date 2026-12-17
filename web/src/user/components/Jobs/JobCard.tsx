import { useId, type CSSProperties } from 'react';
import { Link } from 'react-router-dom';

import type { JobListItem, JobStatusCounts } from '@/api/types';
import { IconClock } from '@/shared/components/icons';
import { formatDayAtTime, formatDuration } from '@/shared/format';
import { isJobActive } from '@/shared/jobStatus';
import { jobEntryPath } from '@/shared/routes';

import { JobActionDialog, type JobActionKind } from './JobActionDialog';
import { DeleteButton, DownloadButton, JobActionsMenu, JobStatusPill, JobThumbnail, ProgressRing } from './JobParts';
import classes from './Jobs.module.css';
import type { JobMessage } from './jobMessages';
import { creditLabel, creditNumber, languageLabel, progressCaption } from './jobPresentation';
import { IconCoinMark } from './localIcons';

export interface JobCardProps {
  job: JobListItem;
  statusCounts: JobStatusCounts | null;
  /** Hộp xác nhận đang mở trên thẻ này. */
  openAction: JobActionKind | null;
  onAction: (kind: JobActionKind | null) => void;
  onDone: (message: JobMessage) => void;
  /** Vị trí trong trang, để các thẻ hiện lần lượt. */
  index?: number;
}

/**
 * Thẻ một video ở dạng Lưới (prototype JobsGold.dc.html): ảnh thu nhỏ có độ dài, tên tối đa 2 dòng (bấm cả thẻ để
 * mở), vòng tiến độ và bước hiện tại khi đang chạy hoặc nhãn trạng thái, ngôn ngữ, rồi hàng credit, ngày tạo và các
 * nút tải về, thao tác khác, xoá luôn nằm ở đáy thẻ.
 */
export function JobCard({ job, statusCounts, openAction, onAction, onDone, index = 0 }: JobCardProps) {
  const titleId = useId();
  const active = isJobActive(job.status);
  const credits = creditLabel(job);
  const caption = active ? progressCaption(job) : '';
  return (
    <article
      className={classes.card}
      aria-labelledby={titleId}
      data-open={openAction !== null}
      style={{ '--i': Math.min(index, 11) } as CSSProperties}
    >
      <div className={classes.thumb}>
        <JobThumbnail job={job} />
        {job.is_sample ? <span className={classes.example}>Ví dụ có sẵn</span> : null}
        <span className={`${classes.duration} vd-mono vd-num`}>
          <span className="vd-sr-only">Dài </span>
          {formatDuration(job.duration)}
        </span>
      </div>
      <div className={classes.body}>
        <div className={classes.titleRow}>
          <h3 id={titleId} className={classes.title}>
            <Link className={classes.cardLink} to={jobEntryPath(job.id, job.status)} title={job.title}>
              {job.title}
            </Link>
          </h3>
          {active ? (
            <ProgressRing title={job.title} percent={job.progress * 100} caption={caption} />
          ) : (
            <JobStatusPill status={job.status} className={classes.cardPill} />
          )}
        </div>
        <div className={classes.langBlock}>
          <span className={classes.lang}>{languageLabel(job.source_lang, job.detected_lang)}</span>
          {active ? (
            // Vòng tiến độ đã đọc đủ câu này cho trình đọc màn hình.
            <span aria-hidden="true" className={classes.caption}>
              <span className={classes.liveDot} />
              {caption.replace(/^\d+% · /, '')}
            </span>
          ) : null}
        </div>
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
        <div className={classes.footWrap}>
          <div className={`${classes.footer} ${classes.above}`}>
            <span className={classes.footMeta}>
              <span title={credits} aria-label={credits} className={`${classes.credit} vd-num`}>
                <span aria-hidden="true" className={classes.coin}>
                  <IconCoinMark size={11} />
                </span>
                {creditNumber(job)}
              </span>
              <span className={`${classes.created} vd-num`}>
                <IconClock size={15} />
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
      </div>
    </article>
  );
}

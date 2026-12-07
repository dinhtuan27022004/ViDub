/**
 * Mảnh nhỏ của thẻ và hàng dự án (prototype JobsGold.dc.html): ảnh thu nhỏ, nhãn trạng thái, vòng tiến độ, nút tải
 * về, nút xoá và menu "Thao tác khác" theo trạng thái của video.
 */
import { Menu } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { outputUrl } from '@/api/jobs';
import type { JobListItem, JobStatus } from '@/api/types';
import { IconClose, IconDownload, IconRefresh, IconTrash } from '@/shared/components/icons';
import { formatCredits } from '@/shared/format';
import { isJobActive, jobStatusLabel } from '@/shared/jobStatus';
import { paths } from '@/shared/routes';

import type { JobActionKind } from './JobActionDialog';
import classes from './Jobs.module.css';
import { deleteBlockedReason, heldCredits, isCancellable, isRerunnable, minutesOf } from './jobPresentation';
import { IconMore } from './localIcons';

/** Số bộ màu nền của ảnh minh hoạ (định nghĩa trong Jobs.module.css, data-tint 0–8). */
const TINT_COUNT = 9;

/** Ảnh phim mở (web/public/films, nguồn ở CREDITS.md) cho video ví dụ có sẵn chưa có ảnh thu nhỏ. */
const SAMPLE_STILLS = [
  'still-sintel-1',
  'still-charge',
  'still-sintel-4',
  'still-tos-1',
  'still-spring',
  'still-elephants-dream',
  'still-tos-5',
  'still-caminandes',
  'still-sprite-fright',
  'still-tos-9',
] as const;

function hashOf(id: string): number {
  let hash = 0;
  for (const ch of id) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return hash;
}

type ThumbJob = Pick<JobListItem, 'id' | 'thumbnail_url'> & { is_sample?: boolean };

/**
 * Ảnh thu nhỏ của video: ảnh từ API nếu có; video ví dụ có sẵn chưa có ảnh thì lấy một khung phim mở; video của
 * bạn chưa có ảnh (hoặc ảnh lỗi) thì vẽ khung minh hoạ.
 */
export function JobThumbnail({ job }: { job: ThumbJob }) {
  const [broken, setBroken] = useState<string | null>(null);
  const still = job.is_sample ? `/films/${SAMPLE_STILLS[hashOf(job.id) % SAMPLE_STILLS.length] ?? 'still-spring'}.jpg` : null;
  const src = job.thumbnail_url ?? still;
  if (src && broken !== src) {
    return <img src={src} alt="" loading="lazy" className={classes.thumbImg} onError={() => setBroken(src)} />;
  }
  return (
    <svg
      viewBox="0 0 160 90"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
      className={classes.thumbSvg}
      data-tint={hashOf(job.id) % TINT_COUNT}
    >
      <rect width="160" height="90" className={classes.tintBg} />
      <rect x="96" y="12" width="44" height="30" rx="2" className={classes.tintFrame} />
      <rect y="70" width="160" height="20" className={classes.tintFloor} />
      <circle cx="52" cy="38" r="8" className={classes.tintPerson} />
      <path d="M38 70c0-15 6-24 14-24s14 9 14 24z" className={classes.tintPerson} />
      <circle cx="108" cy="42" r="7" className={classes.tintPerson2} />
      <path d="M96 70c0-13 5-21 12-21s12 8 12 21z" className={classes.tintPerson2} />
    </svg>
  );
}

/** Sắc thái của nhãn trạng thái: "đang xử lý" xanh dương (không lẫn với đỏ thương hiệu và màu lỗi). */
const STATUS_TONE: Record<JobStatus, 'neutral' | 'info' | 'warning' | 'success' | 'danger'> = {
  queued: 'neutral',
  running: 'info',
  awaiting_speakers: 'warning',
  awaiting_review: 'warning',
  completed: 'success',
  failed: 'danger',
  cancelled: 'neutral',
};

/** Nhãn trạng thái bo tròn 30px có chấm (prototype .badge); đang xử lý thì chấm nhấp nháy. */
export function JobStatusPill({ status, className }: { status: JobStatus; className?: string }) {
  return (
    <span
      className={className ? `${classes.pill} ${className}` : classes.pill}
      data-tone={STATUS_TONE[status]}
      data-status={status}
    >
      <span aria-hidden="true" className={classes.pillDot} />
      {jobStatusLabel(status)}
    </span>
  );
}

const RING = 2 * Math.PI * 18;

/** Vòng tiến độ 52px khi video đang xếp hàng hoặc đang xử lý. */
export function ProgressRing({ title, percent, caption }: { title: string; percent: number; caption: string }) {
  const p = Math.max(0, Math.min(100, Math.floor(percent)));
  return (
    <div
      role="progressbar"
      aria-label={`Tiến độ ${title}`}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={p}
      aria-valuetext={caption}
      title={caption}
      className={classes.ring}
    >
      <svg width="52" height="52" viewBox="0 0 44 44" aria-hidden="true" className={classes.ringSvg}>
        <circle cx="22" cy="22" r="18" fill="none" className={classes.ringTrack} strokeWidth="4" />
        <circle
          cx="22"
          cy="22"
          r="18"
          fill="none"
          className={classes.ringBar}
          strokeWidth="4"
          strokeLinecap="round"
          strokeDasharray={`${((p / 100) * RING).toFixed(1)} ${RING.toFixed(1)}`}
        />
      </svg>
      <span aria-hidden="true" className={`${classes.ringText} vd-num`}>
        {p}%
      </span>
    </div>
  );
}

/** Nút tải video MP4 (chỉ khi đã lồng xong); chưa có thì nút mờ kèm lý do. */
export function DownloadButton({ job }: { job: JobListItem }) {
  if (job.status === 'completed' && job.has_video) {
    return (
      <a
        href={outputUrl(job.id, 'video')}
        download
        title="Tải video về"
        aria-label={`Tải video ${job.title} về`}
        className={classes.iconBtn}
        data-tone="primary"
      >
        <IconDownload size={20} />
      </a>
    );
  }
  return (
    <button
      type="button"
      disabled
      title="Chưa có video để tải, chờ lồng tiếng xong"
      aria-label={`Tải video ${job.title} về: chưa có video`}
      className={classes.iconBtn}
      data-tone="off"
    >
      <IconDownload size={20} />
    </button>
  );
}

export function DeleteButton({ job, onOpen, expanded }: { job: JobListItem; onOpen: () => void; expanded: boolean }) {
  const reason = deleteBlockedReason(job);
  if (reason) {
    return (
      <button
        type="button"
        disabled
        title={reason}
        aria-label={`Xoá video ${job.title}: ${reason}`}
        className={classes.iconBtn}
        data-tone="off"
      >
        <IconTrash size={20} />
      </button>
    );
  }
  return (
    <button
      type="button"
      title="Xoá video"
      aria-label={`Xoá video ${job.title}`}
      aria-expanded={expanded}
      onClick={onOpen}
      className={classes.iconBtn}
      data-tone="danger"
    >
      <IconTrash size={20} />
    </button>
  );
}

/** Menu "Thao tác khác": mở trang phù hợp, lồng lại, huỷ lồng tiếng (prototype r.m). */
export function JobActionsMenu({ job, onAction }: { job: JobListItem; onAction: (kind: JobActionKind) => void }) {
  const cost = minutesOf(job.duration);
  const held = heldCredits(job.billing);
  return (
    <Menu
      position="bottom-end"
      withinPortal
      offset={8}
      transitionProps={{ transition: 'pop-top-right', duration: 220 }}
      classNames={{ dropdown: classes.menu, item: classes.menuItem }}
    >
      <Menu.Target>
        <button
          type="button"
          className={classes.iconBtn}
          data-tone="menu"
          aria-label={`Thao tác khác cho video ${job.title}`}
          title="Thao tác khác"
        >
          <IconMore size={20} />
        </button>
      </Menu.Target>
      <Menu.Dropdown>
        {job.status === 'completed' ? (
          <Menu.Item component={Link} to={paths.jobResult(job.id)}>
            Xem video
          </Menu.Item>
        ) : null}
        {job.status === 'awaiting_speakers' ? (
          <Menu.Item component={Link} to={paths.job(job.id)}>
            Lồng tiếng tiếp
          </Menu.Item>
        ) : null}
        {job.status === 'awaiting_review' ? (
          <Menu.Item component={Link} to={paths.jobEditor(job.id)}>
            Sửa rồi lồng tiếp
          </Menu.Item>
        ) : null}
        {job.status === 'completed' && !job.is_sample ? (
          <>
            <Menu.Item component={Link} to={paths.jobSpeakers(job.id)}>
              Sửa nhân vật và giọng <span className={classes.menuNote}>· Miễn phí</span>
            </Menu.Item>
            <Menu.Item component={Link} to={paths.jobEditor(job.id)}>
              Sửa phụ đề rồi tạo lại video <span className={classes.menuNote}>· Miễn phí</span>
            </Menu.Item>
          </>
        ) : null}
        {isJobActive(job.status) || job.status === 'failed' ? (
          <Menu.Item component={Link} to={paths.job(job.id)}>
            {job.status === 'failed' ? 'Xem chuyện gì đã xảy ra' : 'Xem tiến độ'}
          </Menu.Item>
        ) : null}
        {isRerunnable(job.status) && !job.is_sample ? (
          <Menu.Item leftSection={<IconRefresh size={18} />} onClick={() => onAction('rerun')}>
            Lồng lại{cost > 0 ? <span className={classes.menuNote}> · {formatCredits(cost)}</span> : null}
          </Menu.Item>
        ) : null}
        {isCancellable(job.status) ? (
          <Menu.Item color="red" leftSection={<IconClose size={18} />} onClick={() => onAction('cancel')}>
            Huỷ lồng tiếng
            {held > 0 ? <span className={classes.menuNote}> · Hoàn {formatCredits(held)}</span> : null}
          </Menu.Item>
        ) : null}
        {deleteBlockedReason(job) === null ? (
          <Menu.Item color="red" leftSection={<IconTrash size={18} />} onClick={() => onAction('delete')}>
            Xoá video
          </Menu.Item>
        ) : null}
      </Menu.Dropdown>
    </Menu>
  );
}

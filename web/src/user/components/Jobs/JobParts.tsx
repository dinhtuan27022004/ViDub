/**
 * Mảnh nhỏ của thẻ và hàng dự án (prototype Jobs.dc.html): ảnh thu nhỏ, vòng tiến độ, nút tải về, nút xoá và
 * menu "Thao tác khác" theo trạng thái của video.
 */
import { ActionIcon, Menu } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { outputUrl } from '@/api/jobs';
import type { JobListItem } from '@/api/types';
import { IconClose, IconDownload, IconRefresh, IconTrash } from '@/shared/components/icons';
import { formatCredits } from '@/shared/format';
import { isJobActive } from '@/shared/jobStatus';
import { paths } from '@/shared/routes';

import type { JobActionKind } from './JobActionDialog';
import classes from './Jobs.module.css';
import { deleteBlockedReason, heldCredits, isCancellable, isRerunnable, minutesOf } from './jobPresentation';
import { IconMore } from './localIcons';

/** Số bộ màu nền của ảnh minh hoạ (định nghĩa trong Jobs.module.css, data-tint 0–8). */
const TINT_COUNT = 9;

function tintOf(id: string): number {
  let hash = 0;
  for (const ch of id) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return hash % TINT_COUNT;
}

/** Ảnh thu nhỏ của video; chưa có ảnh hoặc ảnh lỗi thì vẽ khung minh hoạ như prototype. */
export function JobThumbnail({ job }: { job: Pick<JobListItem, 'id' | 'thumbnail_url'> }) {
  const [broken, setBroken] = useState(false);
  if (job.thumbnail_url && !broken) {
    return (
      <img
        src={job.thumbnail_url}
        alt=""
        loading="lazy"
        className={classes.thumbImg}
        onError={() => setBroken(true)}
      />
    );
  }
  return (
    <svg
      viewBox="0 0 160 90"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
      className={classes.thumbSvg} data-tint={tintOf(job.id)}>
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

const RING = 2 * Math.PI * 18;

/** Vòng tiến độ 44px khi video đang xếp hàng hoặc đang xử lý. */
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
      <svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true" className={classes.ringSvg}>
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
        <IconDownload />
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
      <IconDownload />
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
        <IconTrash />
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
      <IconTrash />
    </button>
  );
}

/** Menu "Thao tác khác": mở trang phù hợp, lồng lại, huỷ lồng tiếng (prototype r.m). */
export function JobActionsMenu({ job, onAction }: { job: JobListItem; onAction: (kind: JobActionKind) => void }) {
  const cost = minutesOf(job.duration);
  const held = heldCredits(job.billing);
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <ActionIcon
          variant="default"
          size={40}
          aria-label={`Thao tác khác cho video ${job.title}`}
          title="Thao tác khác"
        >
          <IconMore />
        </ActionIcon>
      </Menu.Target>
      <Menu.Dropdown>
        {job.status === 'completed' ? (
          <Menu.Item component={Link} to={paths.jobResult(job.id)}>
            Xem và tải về
          </Menu.Item>
        ) : null}
        {job.status === 'awaiting_speakers' ? (
          <Menu.Item component={Link} to={paths.jobSpeakers(job.id)}>
            Chọn giọng cho từng nhân vật
          </Menu.Item>
        ) : null}
        {job.status === 'awaiting_review' ? (
          <Menu.Item component={Link} to={paths.jobEditor(job.id)}>
            Duyệt phụ đề
          </Menu.Item>
        ) : null}
        {job.status === 'completed' && !job.is_sample ? (
          <Menu.Item component={Link} to={paths.jobEditor(job.id)}>
            Sửa phụ đề rồi tạo lại video <span className={classes.menuNote}>· Miễn phí</span>
          </Menu.Item>
        ) : null}
        {isJobActive(job.status) || job.status === 'failed' ? (
          <Menu.Item component={Link} to={paths.job(job.id)}>
            {job.status === 'failed' ? 'Xem chuyện gì đã xảy ra' : 'Xem tiến độ'}
          </Menu.Item>
        ) : null}
        {isRerunnable(job.status) && !job.is_sample ? (
          <Menu.Item leftSection={<IconRefresh size={16} />} onClick={() => onAction('rerun')}>
            Lồng lại{cost > 0 ? <span className={classes.menuNote}> · {formatCredits(cost)}</span> : null}
          </Menu.Item>
        ) : null}
        {isCancellable(job.status) ? (
          <Menu.Item color="red" leftSection={<IconClose size={16} />} onClick={() => onAction('cancel')}>
            Huỷ lồng tiếng
            {held > 0 ? <span className={classes.menuNote}> · Hoàn {formatCredits(held)}</span> : null}
          </Menu.Item>
        ) : null}
        {deleteBlockedReason(job) === null ? (
          <Menu.Item color="red" leftSection={<IconTrash size={16} />} onClick={() => onAction('delete')}>
            Xoá video
          </Menu.Item>
        ) : null}
      </Menu.Dropdown>
    </Menu>
  );
}

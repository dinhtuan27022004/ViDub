import { Button, Select } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useId, useRef, useState, type DragEvent } from 'react';
import { Link } from 'react-router-dom';

import { estimateQuery, type CreditEstimate } from '@/api/jobs';
import type { SourceLang } from '@/api/types';
import { IconClose, IconPlay } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatCredits, formatDuration, formatFileSize } from '@/shared/format';
import { paths } from '@/shared/routes';

import { SOURCE_LANG_OPTIONS } from '../Jobs/jobPresentation';
import { IconUpload } from '../Jobs/localIcons';

import { VIDEO_ACCEPT, checkVideoFile, readVideoDuration, type FileProblem, type UploadLimits } from './uploadLogic';
import classes from './Upload.module.css';

export interface ChosenVideo {
  file: File;
  /** Độ dài đọc trên trình duyệt; null khi trình duyệt không đọc được. */
  duration: number | null;
  sourceLang: SourceLang;
  /** Báo giá của máy chủ cho video này (expected_credits); null khi chưa biết độ dài. */
  estimate: CreditEstimate | null;
}

export interface UploadFormProps {
  limits: UploadLimits;
  sourceLangs: readonly SourceLang[];
  /** Video và ngôn ngữ đã chọn trước đó (quay lại form sau lỗi). */
  initial?: { file: File; duration: number | null; sourceLang: SourceLang } | null;
  onStart: (video: ChosenVideo) => void;
}

type Picked = { file: File; duration: number | null; reading: boolean; url: string | null };

function objectUrl(file: File): string | null {
  return typeof URL.createObjectURL === 'function' ? URL.createObjectURL(file) : null;
}

/**
 * Khung "Chọn video và cách lồng tiếng" (prototype JobProgress.dc.html, trạng thái choose): kéo thả hoặc chọn
 * video, trình duyệt kiểm tra đuôi, dung lượng và độ dài trước khi gửi; chọn ngôn ngữ trong video; "Ngôn ngữ lồng
 * tiếng" chỉ có Tiếng Việt. Không có dòng chi phí; chỉ khi thiếu credit mới báo kèm "Nạp thêm credit".
 */
export function UploadForm({ limits, sourceLangs, initial, onStart }: UploadFormProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const langId = useId();
  const targetId = useId();
  const [picked, setPickedState] = useState<Picked | null>(() =>
    initial ? { file: initial.file, duration: initial.duration, reading: false, url: objectUrl(initial.file) } : null,
  );
  // URL xem trước đang dùng, thu hồi khi đổi video hoặc rời trang.
  const urlRef = useRef<string | null>(picked?.url ?? null);
  const setPicked = (next: Picked | null) => {
    if (urlRef.current && urlRef.current !== next?.url) URL.revokeObjectURL(urlRef.current);
    urlRef.current = next?.url ?? null;
    setPickedState(next);
  };
  useEffect(
    () => () => {
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    },
    [],
  );
  const [problem, setProblem] = useState<FileProblem | null>(null);
  const [sourceLang, setSourceLang] = useState<SourceLang>(initial?.sourceLang ?? 'auto');
  const [dragging, setDragging] = useState(false);
  const duration = picked?.duration ?? null;
  const estimate = useQuery({
    ...estimateQuery({ duration: duration ?? 0 }),
    enabled: duration !== null && duration > 0 && problem === null,
  });

  const choose = async (file: File | undefined) => {
    if (!file) return;
    const early = checkVideoFile(file, null, limits);
    if (early) {
      setPicked(null);
      setProblem(early);
      return;
    }
    setProblem(null);
    const url = objectUrl(file);
    setPicked({ file, duration: null, reading: true, url });
    const seconds = await readVideoDuration(file);
    if (urlRef.current !== url) return; // Người dùng đã chọn video khác trong lúc đọc.
    const late = checkVideoFile(file, seconds, limits);
    if (late) {
      setPicked(null);
      setProblem(late);
      return;
    }
    setPicked({ file, duration: seconds, reading: false, url });
  };

  const openPicker = () => inputRef.current?.click();

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    void choose(event.dataTransfer.files[0]);
  };

  const est = estimate.data ?? null;
  const short = est !== null && !est.enough;
  const waitingEstimate = duration !== null && estimate.isPending;
  const canStart = picked !== null && !picked.reading && !short && !waitingEstimate;
  const langOptions = SOURCE_LANG_OPTIONS.filter((o) => sourceLangs.includes(o.value));

  return (
    <section aria-labelledby="chon-video" className={classes.card} data-gap="lg">
      <h2 id="chon-video" className={classes.cardTitle}>
        Chọn video và cách lồng tiếng
      </h2>
      <input
        ref={inputRef}
        type="file"
        accept={VIDEO_ACCEPT}
        className="vd-sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          void choose(event.currentTarget.files?.[0]);
          event.currentTarget.value = '';
        }}
      />
      {problem ? (
        <div role="alert" className={classes.badFile}>
          <div className={classes.badFileText}>
            <span className={classes.badFileTitle}>{problem.title}</span>
            {problem.text}
          </div>
          <Button variant="default" size="sm" onClick={openPicker}>
            Chọn file khác
          </Button>
        </div>
      ) : null}
      {picked ? (
        <div className={classes.preview}>
          {picked.url ? (
            <video className={classes.previewVideo} src={picked.url} muted playsInline preload="metadata" aria-hidden="true" />
          ) : null}
          <span aria-hidden="true" className={classes.previewPlay}>
            <IconPlay size={24} />
          </span>
          <button
            type="button"
            className={classes.previewRemove}
            aria-label={`Bỏ video ${picked.file.name}`}
            onClick={() => {
              setPicked(null);
              setProblem(null);
            }}
          >
            <IconClose size={18} strokeWidth={2} />
          </button>
          <div className={classes.previewInfo}>
            <div className={classes.previewText}>
              <div className={classes.previewName}>{picked.file.name}</div>
              <div className={classes.previewMeta}>
                {formatFileSize(picked.file.size)}
                {picked.reading ? ' · đang đọc độ dài…' : duration !== null ? ` · dài ${formatDuration(duration)}` : ''}
              </div>
            </div>
            {duration !== null ? <span className={`${classes.previewBadge} vd-mono`}>{formatDuration(duration)}</span> : null}
          </div>
        </div>
      ) : (
        <div
          className={classes.drop}
          data-dragging={dragging}
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <span aria-hidden="true" className={classes.dropIcon}>
            <IconUpload size={24} />
          </span>
          <div>Kéo thả video vào đây hoặc</div>
          <Button variant="outline" onClick={openPicker}>
            Chọn video
          </Button>
          <div className={classes.dropHint}>
            MP4, MKV, MOV hoặc WEBM · tối đa {Math.round(limits.maxDuration / 60)} phút và {limits.maxUploadMb} MB
          </div>
        </div>
      )}
      <div className={classes.langGrid}>
        <div className={classes.langField}>
          <label htmlFor={langId} className={classes.fieldLabel}>
            Ngôn ngữ trong video
          </label>
          <Select
            id={langId}
            value={sourceLang}
            allowDeselect={false}
            onChange={(value) => {
              if (value) setSourceLang(value as SourceLang);
            }}
            data={langOptions.map((o) => ({ value: o.value, label: o.label }))}
          />
        </div>
        <div className={classes.langField}>
          <label htmlFor={targetId} className={classes.fieldLabel}>
            Ngôn ngữ lồng tiếng
          </label>
          <Select id={targetId} value="vi" allowDeselect={false} data={[{ value: 'vi', label: 'Tiếng Việt' }]} />
        </div>
      </div>
      {short ? (
        <Notice
          tone="warning"
          title="Bạn chưa đủ credit"
          actions={
            <Button component={Link} to={paths.credits} variant="default" size="sm">
              Nạp thêm credit
            </Button>
          }
        >
          Video dài {formatDuration(est.duration)} cần {formatCredits(est.credits)}, bạn đang có{' '}
          {formatCredits(est.balance)}. Nạp thêm để bắt đầu lồng tiếng.
        </Notice>
      ) : null}
      {picked ? (
        <div className={classes.formFoot}>
          <Button
            disabled={!canStart}
            loading={picked.reading || waitingEstimate}
            onClick={() => {
              onStart({ file: picked.file, duration, sourceLang, estimate: est });
            }}
          >
            Bắt đầu lồng tiếng
          </Button>
        </div>
      ) : null}
    </section>
  );
}

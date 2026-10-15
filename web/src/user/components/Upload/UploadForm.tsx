import { Select } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useId, useRef, useState, type DragEvent } from 'react';
import { Link } from 'react-router-dom';

import { estimateQuery, type CreditEstimate } from '@/api/jobs';
import type { SourceLang } from '@/api/types';
import { formatCredits, formatDuration, formatFileSize } from '@/shared/format';
import { paths } from '@/shared/routes';

import { SOURCE_LANG_OPTIONS } from '../Jobs/jobPresentation';

import { PageBanner } from './PageBanner';
import { IconChevron, IconPlaySolid, IconUploadTray, IconVideoFile, IconWarnTriangle, IconX } from './uploadIcons';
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
 * Khung "Chọn video và cách lồng tiếng" (artboard UploadGold.dc.html, trạng thái form): kéo thả hoặc chọn video
 * (viền nét đứt chạy khi rê chuột và khi kéo file vào, biểu tượng nhảy), trình duyệt kiểm tra đuôi, dung lượng và độ
 * dài trước khi gửi rồi hiện khung xem trước; chọn ngôn ngữ trong video; "Ngôn ngữ lồng tiếng" chỉ có Tiếng Việt.
 * Không có dòng chi phí; chỉ khi thiếu credit mới báo kèm "Nạp thêm credit".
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
  const onDragIn = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    if (!dragging) setDragging(true);
  };
  // Chỉ thôi tô khi con trỏ ra khỏi cả vùng thả (đi qua phần tử con cũng phát dragleave).
  const onDragOut = (event: DragEvent<HTMLDivElement>) => {
    const next = event.relatedTarget;
    if (next instanceof Node && event.currentTarget.contains(next)) return;
    setDragging(false);
  };

  const est = estimate.data ?? null;
  const short = est !== null && !est.enough;
  const waitingEstimate = duration !== null && estimate.isPending;
  const canStart = picked !== null && !picked.reading && !short && !waitingEstimate;
  const langOptions = SOURCE_LANG_OPTIONS.filter((o) => sourceLangs.includes(o.value));

  const busy = picked !== null && (picked.reading || waitingEstimate);

  return (
    <section aria-labelledby="chon-video" className={`${classes.card} ${classes.formCard} ${classes.fadeUp}`}>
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
          <span aria-hidden="true" className={classes.badFileIcon}>
            <IconWarnTriangle />
          </span>
          <div className={classes.badFileText}>
            <strong className={classes.badFileTitle}>{problem.title}</strong>
            {problem.text}
          </div>
          <button type="button" className={classes.btnSecondary} data-size="xs" onClick={openPicker}>
            Chọn file khác
          </button>
        </div>
      ) : null}
      {picked ? (
        <div className={classes.preview}>
          {picked.url ? (
            <video className={classes.previewVideo} src={picked.url} muted playsInline preload="metadata" aria-hidden="true" />
          ) : null}
          <span aria-hidden="true" className={classes.previewPlay}>
            <IconPlaySolid />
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
            <IconX size={20} />
          </button>
          <div className={classes.previewInfo}>
            <div className={classes.previewText}>
              <strong className={classes.previewName}>{picked.file.name}</strong>
              <span className={`${classes.previewMeta} vd-num`}>
                {formatFileSize(picked.file.size)}
                {picked.reading ? ' · đang đọc độ dài…' : duration !== null ? ` · dài ${formatDuration(duration)}` : ''}
              </span>
            </div>
            {duration !== null ? (
              <span className={`${classes.previewBadge} vd-mono vd-num`}>{formatDuration(duration)}</span>
            ) : null}
          </div>
        </div>
      ) : (
        <div
          className={classes.drop}
          data-over={dragging}
          onDragEnter={onDragIn}
          onDragOver={onDragIn}
          onDragLeave={onDragOut}
          onDrop={onDrop}
        >
          <svg className={classes.edge} aria-hidden="true">
            <rect x="1" y="1" rx="20" ry="20" />
          </svg>
          <span aria-hidden="true" className={classes.upIcon}>
            <IconUploadTray size={34} />
          </span>
          <span className={classes.dropText} data-over={dragging}>
            {dragging ? 'Thả video vào đây' : 'Kéo thả video vào đây hoặc'}
          </span>
          <button type="button" className={classes.btnMain} data-size="sm" onClick={openPicker}>
            <IconVideoFile size={18} />
            Chọn video
          </button>
          <span className={classes.dropHint}>
            MP4, MKV, MOV hoặc WEBM · tối đa {Math.round(limits.maxDuration / 60)} phút và {limits.maxUploadMb} MB
          </span>
        </div>
      )}
      <div className={classes.langGrid}>
        <div className={classes.langField}>
          <label htmlFor={langId} className={classes.fieldLabel}>
            Ngôn ngữ trong video
          </label>
          <Select
            id={langId}
            size="lg"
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
          <Select id={targetId} size="lg" value="vi" allowDeselect={false} data={[{ value: 'vi', label: 'Tiếng Việt' }]} />
        </div>
      </div>
      {short ? (
        <PageBanner
          tone="warning"
          title="Bạn chưa đủ credit"
          actions={
            <Link to={paths.credits} className={classes.btnSecondary} data-size="xs">
              Nạp thêm credit
            </Link>
          }
        >
          Video dài {formatDuration(est.duration)} cần {formatCredits(est.credits)}, bạn đang có{' '}
          {formatCredits(est.balance)}. Nạp thêm để bắt đầu lồng tiếng.
        </PageBanner>
      ) : null}
      {picked ? (
        <div className={classes.formFoot}>
          <button
            type="button"
            className={canStart ? `${classes.btnMain} ${classes.fadeUp}` : classes.btnMain}
            disabled={!canStart}
            aria-busy={busy || undefined}
            onClick={() => {
              onStart({ file: picked.file, duration, sourceLang, estimate: est });
            }}
          >
            {busy ? <span className={classes.spin} aria-hidden="true" /> : null}
            Bắt đầu lồng tiếng
            {canStart ? <IconChevron size={18} /> : null}
          </button>
        </div>
      ) : null}
    </section>
  );
}

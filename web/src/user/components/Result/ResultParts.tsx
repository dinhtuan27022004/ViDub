/**
 * Các khối của trang video theo ResultGold.dc.html: đầu trang (huy hiệu dấu tick lớn + trạng thái video), thẻ Tải về
 * và khung chờ khi đang tải.
 */
import { Button } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';

import type { OutputItem } from '@/api/outputs';
import { IconFilm } from '@/shared/components/icons';
import { formatFileSize } from '@/shared/format';

import { clock } from '../Editor/editorModel';
import { SlideTabs } from '../Voices/SlideTabs';

import classes from './Result.module.css';

export type ResultMedal = 'done' | 'neutral' | 'failed';

const HERO_TITLE: Record<ResultMedal, string> = {
  done: 'Đã lồng tiếng xong',
  neutral: 'Video lồng tiếng',
  failed: 'Lồng tiếng dừng giữa chừng',
};

/**
 * Dòng tiêu đề hiện của trang: huy hiệu (dấu tick vẽ dần khi video đã xong; phim khi đang chuẩn bị hoặc đang tạo lại;
 * dấu chấm than khi lồng tiếng dừng giữa chừng) và trạng thái video. Tên video là h1 ẩn ở JobHeader.
 */
export function ResultHero({ medal, langLine }: { medal: ResultMedal; langLine: string | null }) {
  return (
    <div className={`${classes.hero} vd-fade-up`}>
      <span aria-hidden="true" className={classes.medal} data-kind={medal}>
        {medal === 'done' ? (
          <>
            <span className={classes.ring} />
            <span className={classes.ring} data-ring="2" />
            <span className={classes.ring} data-ring="3" />
            <span className={`${classes.disc} vd-pop`} />
            <svg className={classes.bigTick} width="44" height="44" viewBox="0 0 44 44" fill="none">
              <path d="M10 23l8.5 8.5L34 14" stroke="#FFFFFF" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </>
        ) : medal === 'failed' ? (
          <>
            <span className={classes.disc} />
            <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
              <path d="M12 6v8M12 18v.3" />
            </svg>
          </>
        ) : (
          <>
            <span className={classes.disc} />
            <IconFilm size={36} strokeWidth={2} />
          </>
        )}
      </span>
      <div className={classes.heroText}>
        <span className={classes.heroTitle}>{HERO_TITLE[medal]}</span>
        {langLine ? <span className={classes.heroMeta}>{langLine}</span> : null}
      </div>
    </div>
  );
}

type SubtitleChoice = 'plain' | 'subtitled';

const SUBTITLE_CHOICES = [
  { value: 'plain', label: 'Không phụ đề' },
  { value: 'subtitled', label: 'Kèm phụ đề' },
] as const;

/**
 * Thẻ Tải về: ảnh thu nhỏ, file MP4 của bản mới nhất, nút tải (mũi tên nhún khi bấm). Lượt mix có bản kèm phụ đề
 * Việt trong hình (video_subtitled, docs/adr/1037) thì cho chọn tải bản nào; mặc định bản không phụ đề.
 */
export function DownloadCard({
  video,
  subtitled,
  thumbnail,
  duration,
  stale,
}: {
  video: OutputItem;
  /** Bản kèm phụ đề cùng lượt với video; null khi lượt này không có. */
  subtitled: OutputItem | null;
  thumbnail: string | null;
  duration: number;
  stale: boolean;
}) {
  const [choice, setChoice] = useState<SubtitleChoice>('plain');
  const file = choice === 'subtitled' && subtitled ? subtitled : video;
  const [bounce, setBounce] = useState(0);
  const [thumbBroken, setThumbBroken] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  return (
    <section aria-labelledby="dl-title" className={`${classes.card} ${classes.downloadCard} vd-fade-up`}>
      <h2 id="dl-title" className={classes.cardTitle}>
        Tải về
      </h2>
      <div className={classes.thumb} aria-hidden="true">
        {thumbnail && !thumbBroken ? (
          <img src={thumbnail} alt="" loading="lazy" onError={() => setThumbBroken(true)} />
        ) : (
          <span className={classes.thumbEmpty}>
            <IconFilm size={40} strokeWidth={1.5} />
          </span>
        )}
        <span className={classes.thumbCap}>
          <span className={`${classes.chip} vd-mono`}>MP4</span>
          {duration > 0 ? <span className={`${classes.chip} vd-mono`}>{clock(duration)}</span> : null}
        </span>
      </div>
      <div className={classes.file}>
        <span aria-hidden="true" className={classes.fileIcon}>
          <IconFilm size={24} strokeWidth={2} />
        </span>
        <span className={classes.fileText}>
          <span className={classes.fileTitle}>
            {file === video ? 'Video lồng tiếng Việt' : 'Video lồng tiếng Việt kèm phụ đề'}
          </span>
          <span className={`${classes.fileMeta} vd-mono`}>
            {file.filename}
            {file.size !== null ? ` · ${formatFileSize(file.size)}` : ''}
          </span>
          {stale ? <span className={classes.staleChip}>Chưa có câu vừa sửa</span> : null}
        </span>
      </div>
      {subtitled ? (
        <SlideTabs
          kind="radio"
          aria-label="Phụ đề trong video tải về"
          options={SUBTITLE_CHOICES}
          value={choice}
          onChange={setChoice}
        />
      ) : null}
      <Button
        component="a"
        href={file.url}
        download={file.filename}
        size="lg"
        fullWidth
        className={classes.download}
        data-bounce={bounce % 2}
        data-active={bounce > 0}
        leftSection={
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <g className={classes.arrow}>
              <path d="M12 4v11M7 10l5 5 5-5" />
            </g>
            <path d="M5 20h14" />
          </svg>
        }
        onClick={() => {
          setBounce((n) => n + 1);
          window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => setBounce(0), 1500);
        }}
      >
        Tải video MP4
      </Button>
    </section>
  );
}

/** Khung chờ khi đang tải danh sách file kết quả (giữ chỗ hai thẻ như bố cục thật). */
export function ResultSkeleton() {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className={classes.skeleton}>
      <span className={classes.loadingLine}>
        <span aria-hidden="true" className={classes.spin} />
        Đang tải…
      </span>
      <div className={classes.layout}>
        <div className={`${classes.card} ${classes.playerCard}`}>
          <span className="vd-skeleton" style={{ width: 240, maxWidth: '100%', height: 26 }} />
          <span className="vd-skeleton" style={{ aspectRatio: '16 / 9', borderRadius: 14 }} />
        </div>
        <div className={`${classes.card} ${classes.downloadCard}`}>
          <span className="vd-skeleton" style={{ width: 120, height: 26 }} />
          <span className="vd-skeleton" style={{ aspectRatio: '16 / 9', borderRadius: 14 }} />
          <span className="vd-skeleton" style={{ height: 72 }} />
          <span className="vd-skeleton" style={{ height: 58 }} />
        </div>
      </div>
    </div>
  );
}

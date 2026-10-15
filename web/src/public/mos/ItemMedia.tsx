import { useEffect, useRef, useState, type SyntheticEvent } from 'react';

import { apiUrl } from '@/api/client';
import type { MosItem } from '@/api/mos';
import { IconCheck, IconPause, IconPlay } from '@/shared/components/icons';
import { formatDuration } from '@/shared/format';

import classes from '../MosPage.module.css';

import { IconNoVideo } from './mosIcons';

type MediaKind = 'sample' | 'ref' | 'video';

interface MediaPos {
  current: number;
  duration: number;
  heard: boolean;
}

const ZERO: MediaPos = { current: 0, duration: 0, heard: false };

/** Hình sóng trang trí của đoạn lồng tiếng (64 cột, dịch theo số câu để mỗi câu một dáng). */
const BARS = [
  10, 16, 22, 14, 28, 36, 24, 18, 30, 42, 34, 22, 14, 18, 28, 40, 46, 36, 24, 16, 12, 18, 30, 40, 34, 28, 18, 12, 10,
  16, 24, 34, 44, 52, 40, 28, 18, 16, 22, 30, 36, 28, 18, 12, 16, 22, 28, 34, 24, 16, 12, 10, 16, 22, 18, 14, 10, 16,
  20, 12, 8, 12, 16, 10,
];

function fraction(pos: MediaPos): number {
  if (pos.heard && pos.current >= pos.duration) return 1;
  return pos.duration > 0 ? Math.min(1, pos.current / pos.duration) : 0;
}

function timeLabel(pos: MediaPos): string {
  return `${formatDuration(pos.current)} / ${formatDuration(pos.duration)}`;
}

export interface ItemMediaProps {
  item: MosItem;
  /** Số thứ tự câu (1–30). */
  no: number;
  /** Trang câu hỏi đang xem: 0 tự nhiên, 1 giống giọng gốc (hiện giọng thật), 2 khớp khẩu hình (hiện đoạn phim). */
  questionIndex: number;
  /** Bài này có câu hỏi khớp khẩu hình. */
  asksSync: boolean;
  /** Dừng mọi đoạn khi đang lưu. */
  paused: boolean;
}

/**
 * Ba trình phát của một bài: đoạn lồng tiếng (luôn có), giọng thật của nhân vật (câu hỏi 2) và đoạn phim (câu hỏi 3).
 * Mỗi lúc chỉ phát một đoạn. Trang gắn `key` theo bài nên chuyển câu là trình phát về đầu.
 */
export function ItemMedia({ item, no, questionIndex, asksSync, paused }: ItemMediaProps) {
  const sampleRef = useRef<HTMLAudioElement>(null);
  const refRef = useRef<HTMLAudioElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState<MediaKind | null>(null);
  const [pos, setPos] = useState<Record<MediaKind, MediaPos>>({ sample: ZERO, ref: ZERO, video: ZERO });
  const showRef = questionIndex === 1;
  const showVideo = asksSync && questionIndex === 2;

  const elementOf = (kind: MediaKind): HTMLMediaElement | null =>
    kind === 'sample' ? sampleRef.current : kind === 'ref' ? refRef.current : videoRef.current;

  // Đổi trang câu hỏi hoặc đang lưu: dừng đoạn giọng thật / đoạn phim không còn hiện.
  useEffect(() => {
    if (paused || !showRef) refRef.current?.pause();
    if (paused || !showVideo) videoRef.current?.pause();
    if (paused) sampleRef.current?.pause();
  }, [paused, showRef, showVideo]);

  const toggle = (kind: MediaKind) => {
    const el = elementOf(kind);
    if (!el) return;
    if (!el.paused) {
      el.pause();
      return;
    }
    (['sample', 'ref', 'video'] as const).forEach((k) => {
      if (k !== kind) elementOf(k)?.pause();
    });
    if (el.ended) el.currentTime = 0;
    el.play().catch(() => setPlaying((p) => (p === kind ? null : p)));
  };

  const handlers = (kind: MediaKind) => ({
    onPlay: () => setPlaying(kind),
    onPause: () => setPlaying((p) => (p === kind ? null : p)),
    onEnded: (e: SyntheticEvent<HTMLMediaElement>) => {
      const el = e.currentTarget;
      setPlaying((p) => (p === kind ? null : p));
      setPos((old) => ({
        ...old,
        [kind]: { current: el.duration || old[kind].current, duration: el.duration || 0, heard: true },
      }));
    },
    onTimeUpdate: (e: SyntheticEvent<HTMLMediaElement>) => {
      const el = e.currentTarget;
      setPos((old) => ({ ...old, [kind]: { ...old[kind], current: el.currentTime } }));
    },
    onLoadedMetadata: (e: SyntheticEvent<HTMLMediaElement>) => {
      const el = e.currentTarget;
      const duration = Number.isFinite(el.duration) ? el.duration : 0;
      setPos((old) => ({ ...old, [kind]: { ...old[kind], duration } }));
    },
  });

  const samplePct = fraction(pos.sample) * 100;
  const off = (no * 7) % BARS.length;

  return (
    <>
      <audio ref={sampleRef} src={apiUrl(item.audio_url)} preload="auto" {...handlers('sample')} />
      <audio ref={refRef} src={apiUrl(item.reference_url)} preload="none" {...handlers('ref')} />

      <div className={classes.dark}>
        <div className={classes.darkRow}>
          <button
            type="button"
            className={classes.bigPlay}
            data-playing={playing === 'sample' || undefined}
            aria-label={playing === 'sample' ? 'Tạm dừng đoạn lồng tiếng' : 'Phát đoạn lồng tiếng'}
            onClick={() => toggle('sample')}
          >
            {playing === 'sample' ? <IconPause size={24} /> : <IconPlay size={24} />}
          </button>
          <div className={classes.grow}>
            <div className={classes.darkTitle}>Đoạn lồng tiếng của câu {no}</div>
            <div className={classes.darkTime}>{timeLabel(pos.sample)}</div>
          </div>
          {pos.sample.heard ? (
            <span className={classes.heard}>
              <IconCheck size={14} strokeWidth={2.5} />
              Đã nghe hết
            </span>
          ) : null}
        </div>
        {!showVideo ? (
          <div aria-hidden="true" className={classes.wave}>
            {BARS.map((_, i) => (
              <span
                key={i}
                className={classes.waveBar}
                style={{ height: Math.max(6, Math.round((BARS[(i + off) % BARS.length] ?? 10) * 0.8)) }}
                data-on={((i + 0.5) / BARS.length) * 100 <= samplePct || undefined}
              />
            ))}
            <span className={classes.playhead} style={{ left: `${samplePct}%` }} />
          </div>
        ) : null}
      </div>

      {showRef ? (
        <div className={classes.refRow}>
          <button
            type="button"
            className={classes.midPlay}
            aria-label={playing === 'ref' ? 'Tạm dừng giọng thật của nhân vật' : 'Phát giọng thật của nhân vật'}
            onClick={() => toggle('ref')}
          >
            {playing === 'ref' ? <IconPause size={18} /> : <IconPlay size={18} />}
          </button>
          <div className={classes.grow}>
            <div className={classes.refTop}>
              <span className={classes.strong15}>Giọng thật của nhân vật (tiếng gốc)</span>
              <span className={classes.mono12}>{timeLabel(pos.ref)}</span>
            </div>
            <div
              role="progressbar"
              aria-label="Đã nghe giọng thật"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(fraction(pos.ref) * 100)}
              className={classes.miniBar}
            >
              <div className={classes.miniFill} style={{ width: `${fraction(pos.ref) * 100}%` }} />
            </div>
          </div>
        </div>
      ) : null}

      {item.video_url !== null ? (
        <div className={classes.videoBox} hidden={!showVideo}>
          <video
            ref={videoRef}
            className={classes.video}
            src={apiUrl(item.video_url)}
            preload="none"
            playsInline
            aria-label={`Đoạn phim lồng tiếng của câu ${no}`}
            {...handlers('video')}
          />
          <div className={classes.videoBar}>
            <button
              type="button"
              className={classes.lightPlay}
              aria-label={playing === 'video' ? 'Tạm dừng đoạn phim' : 'Phát đoạn phim'}
              onClick={() => toggle('video')}
            >
              {playing === 'video' ? <IconPause size={20} /> : <IconPlay size={20} />}
            </button>
            <span className={classes.videoTime}>{timeLabel(pos.video)}</span>
            <div
              role="progressbar"
              aria-label="Đã xem đoạn phim"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(fraction(pos.video) * 100)}
              className={classes.videoTrack}
            >
              <div className={classes.videoFill} style={{ width: `${fraction(pos.video) * 100}%` }} />
            </div>
          </div>
        </div>
      ) : null}

      {!asksSync ? (
        <div className={classes.noVideo}>
          <IconNoVideo />
          <span>
            <span className={classes.strong15}>Câu thoại này không kèm đoạn phim</span>
            <br />
            <span className={classes.muted14}>Bạn bỏ qua câu hỏi 3, chỉ cần trả lời câu hỏi 1 và 2.</span>
          </span>
        </div>
      ) : null}
    </>
  );
}

import { useElementSize } from '@mantine/hooks';
import { useMemo, type MouseEvent } from 'react';

import type { Segment } from '@/api/types';

import {
  blockPlacement,
  clock,
  isMissingVi,
  labelStep,
  rangeLabel,
  type SpeakerInfo,
  type TimelineWindow,
} from './editorModel';
import classes from './Editor.module.css';
import { isKeptOriginal, KEEP_ORIGINAL_SHORT } from './keepOriginal';
import { IconExpand, IconShrink, IconVolume, IconVolumeOff } from './mediaIcons';

/** Khoá track Âm thanh nền trong tập track đang tắt tiếng. */
export const BACKGROUND_TRACK = '__background__';

export interface TrackTimelineProps {
  view: TimelineWindow;
  /** Thời điểm đầu đọc (giây). */
  t: number;
  speakers: readonly SpeakerInfo[];
  segments: readonly Segment[];
  selectedId: string | null;
  /** Câu video đang phát tới (khối sáng hơn). */
  playingId: string | null;
  /** Lời đang hiện của câu (bản nháp khi đang gõ), cho title của khối. */
  viOf: (segment: Segment) => string | null;
  mutedTracks: ReadonlySet<string>;
  onToggleTrack: (track: string) => void;
  onPick: (segment: Segment) => void;
  /** Bấm chỗ trống trên thước hoặc track: thời điểm (giây) ứng với chỗ bấm. */
  onSeek?: (t: number) => void;
  wide: boolean;
  onToggleWide: () => void;
  /** Có Âm thanh nền để phát (outputs/background). */
  hasBackground: boolean;
}

/** Số vạch của sóng Âm thanh nền (chỉ để nhìn, aria-hidden). */
const BAR_COUNT = 128;
const HALF = BAR_COUNT / 2;

/**
 * Hình sóng trang trí của track Âm thanh nền: độ cao (phần trăm) suy từ vị trí cửa sổ để đổi theo đoạn đang xem,
 * không phải số đo thật của âm thanh (track chỉ để bật tắt tiếng).
 */
function waveBars(seed: number): number[] {
  const bars: number[] = [];
  for (const part of [seed, seed + 0.37]) {
    let x = Math.floor(part * 97) + 13;
    for (let i = 0; i < HALF; i += 1) {
      x = (x * 1103515245 + 12345) % 2147483648;
      const wave = Math.sin((i / HALF) * Math.PI * 3 + part) * 0.5 + 0.5;
      const h = Math.max(3, Math.round(5 + wave * 14 + (x % 9)));
      bars.push(Math.round(Math.min(100, 18 + (h / 28) * 82)));
    }
  }
  return bars;
}

interface Tick {
  t: number;
  left: number;
  major: boolean;
}

/** Vạch thước mỗi giây, vạch lớn mỗi 5 giây; nhãn ở vạch lớn chia hết cho bước nhãn (labelStep). */
function rulerTicks(view: TimelineWindow): Tick[] {
  const span = view.to - view.from;
  const ticks: Tick[] = [];
  if (span <= 0) return ticks;
  for (let t = Math.ceil(view.from); t <= view.to + 1e-6; t += 1) {
    ticks.push({ t, left: ((t - view.from) / span) * 100, major: t % 5 === 0 });
  }
  return ticks;
}

function MuteIcon({ off }: { off: boolean }) {
  return off ? <IconVolumeOff size={16} /> : <IconVolume size={16} />;
}

/** Nốt nhạc ở tiêu đề track Âm thanh nền. */
function IconMusic() {
  return (
    <svg
      className={classes.trackIcon}
      width={14}
      height={14}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2.2}
      strokeLinecap="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M9 18V6l11-2v12" />
      <circle cx="6.5" cy="18" r="2.5" />
      <circle cx="17.5" cy="16" r="2.5" />
    </svg>
  );
}

/**
 * Dòng thời gian kiểu trình dựng: thước có vạch mỗi giây, đầu đọc đỏ xuyên mọi track, tiêu đề track gọn bên trái
 * (chấm màu, tên, nút loa), mỗi nhân vật một track, Âm thanh nền ở cuối. Nút loa tắt hoặc bật tiếng track đó (chỉ
 * đổi ở trình phát); bấm một khối để mở câu, bấm chỗ trống thì mở câu ở thời điểm đó (docs/adr/1034).
 */
export function TrackTimeline({
  view,
  t,
  speakers,
  segments,
  selectedId,
  playingId,
  viOf,
  mutedTracks,
  onToggleTrack,
  onPick,
  onSeek,
  wide,
  onToggleWide,
  hasBackground,
}: TrackTimelineProps) {
  const span = view.to - view.from;
  const fraction = span > 0 ? Math.min(1, Math.max(0, (t - view.from) / span)) : 0;
  const bars = useMemo(() => waveBars(view.from / 30), [view.from]);
  const ticks = useMemo(() => rulerTicks(view), [view]);
  const { ref: rulerRef, width: rulerWidth } = useElementSize();
  const step = labelStep(span, rulerWidth);
  const labelled = ticks.filter((tick) => tick.major && tick.t % step === 0);

  // Câu trong cửa sổ theo nhân vật; câu của nhân vật không có trong danh sách vào track "Nhân vật chưa rõ".
  const bySpeaker = useMemo(() => {
    const known = new Set(speakers.map((s) => s.id));
    const map = new Map<string, { segment: Segment; left: number; width: number }[]>();
    for (const segment of segments) {
      if (segment.start >= view.to) break;
      const place = blockPlacement(segment, view);
      if (!place) continue;
      const key = segment.speaker && known.has(segment.speaker) ? segment.speaker : '';
      const list = map.get(key) ?? [];
      list.push({ segment, ...place });
      map.set(key, list);
    }
    return map;
  }, [segments, speakers, view]);

  /** Chỗ bấm không trúng khối câu: đổi toạ độ ngang thành thời điểm trong cửa sổ. */
  const seekAt = (event: MouseEvent<HTMLDivElement>) => {
    if (!onSeek || span <= 0) return;
    if ((event.target as HTMLElement).closest('button')) return;
    const box = event.currentTarget.getBoundingClientRect();
    if (box.width <= 0) return;
    const x = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
    onSeek(view.from + x * span);
  };

  const toggleLabel = wide ? 'Thu gọn dòng thời gian' : 'Mở dòng thời gian toàn chiều rộng';
  const bgOff = mutedTracks.has(BACKGROUND_TRACK);

  return (
    <section aria-labelledby="wave-title" className={classes.timeline}>
      <div className={classes.timelineHead}>
        <div className={classes.timelineTitleWrap}>
          <h2 id="wave-title" className={classes.timelineTitle}>
            Dòng thời gian
          </h2>
          <span className={classes.timelineRange}>
            {clock(view.from)} – {clock(view.to)}
          </span>
        </div>
        <span className={classes.timelineMeta}>
          {wide ? (
            <span>
              Đoạn {clock(view.from)}–{clock(view.to)} · bấm vào dòng thời gian để mở câu
            </span>
          ) : null}
          <span className={classes.timelineNow} aria-label="Vị trí hiện tại">
            {clock(t)}
          </span>
          <button
            type="button"
            className={classes.iconBtnDark}
            data-size="xs"
            aria-pressed={wide}
            aria-label={toggleLabel}
            title={toggleLabel}
            onClick={onToggleWide}
          >
            {wide ? <IconShrink size={18} /> : <IconExpand size={18} />}
          </button>
        </span>
      </div>
      <div className={classes.tlBody}>
        <div className={classes.tlHeads}>
          <div className={classes.tlCorner} />
          {speakers.map((speaker) => {
            const off = mutedTracks.has(speaker.id);
            return (
              <div key={speaker.id} className={classes.trackHead} data-off={off}>
                <span aria-hidden="true" className={classes.trackDot} data-spk={speaker.palette} />
                <span className={classes.trackName} title={speaker.name}>
                  {speaker.name}
                </span>
                <button
                  type="button"
                  className={classes.trackMute}
                  data-off={off}
                  aria-label={`Tắt tiếng ${speaker.name}`}
                  aria-pressed={off}
                  title={off ? `Bật lại tiếng ${speaker.name}` : `Tắt tiếng ${speaker.name}`}
                  onClick={() => onToggleTrack(speaker.id)}
                >
                  <MuteIcon off={off} />
                </button>
              </div>
            );
          })}
          <div className={classes.trackHead} data-off={bgOff}>
            <IconMusic />
            <span className={classes.trackName}>Âm thanh nền</span>
            <button
              type="button"
              className={classes.trackMute}
              data-off={bgOff}
              aria-label="Tắt âm thanh nền"
              aria-pressed={bgOff}
              title={bgOff ? 'Bật lại âm thanh nền' : 'Tắt âm thanh nền'}
              onClick={() => onToggleTrack(BACKGROUND_TRACK)}
              disabled={!hasBackground}
            >
              <MuteIcon off={bgOff} />
            </button>
          </div>
        </div>
        <div className={classes.tlLanes} data-seek={Boolean(onSeek)} onClick={seekAt}>
          <div aria-hidden="true" className={classes.ruler} ref={rulerRef}>
            {ticks.map((tick) => (
              <span key={tick.t} className={classes.tick} data-major={tick.major} style={{ left: `${tick.left.toFixed(2)}%` }}>
                {tick.major && tick.t % step === 0 ? (
                  <span
                    className={classes.tickLabel}
                    data-edge={tick === labelled[0] && tick.left < 1 ? 'start' : tick === labelled[labelled.length - 1] && tick.left > 99 ? 'end' : undefined}
                  >
                    {clock(tick.t)}
                  </span>
                ) : null}
              </span>
            ))}
          </div>
          <div aria-hidden="true" className={classes.gridLines}>
            {ticks
              .filter((tick) => tick.major)
              .map((tick) => (
                <span key={tick.t} className={classes.gridLine} style={{ left: `${tick.left.toFixed(2)}%` }} />
              ))}
          </div>
          {speakers.map((speaker) => {
            const off = mutedTracks.has(speaker.id);
            const blocks = bySpeaker.get(speaker.id) ?? [];
            return (
              <div key={speaker.id} className={classes.lane} data-off={off}>
                {blocks.length === 0 ? <span className={classes.laneEmpty}>Không nói trong đoạn này</span> : null}
                {blocks.map(({ segment, left, width }) => {
                  const selected = segment.id === selectedId;
                  const range = rangeLabel(segment);
                  const kept = isKeptOriginal(segment);
                  const vi = viOf(segment);
                  const missing = !kept && isMissingVi(vi);
                  const text = kept ? KEEP_ORIGINAL_SHORT : missing ? 'Chưa có lời tiếng Việt' : (vi ?? '');
                  return (
                    <button
                      key={segment.id}
                      type="button"
                      className={classes.clip}
                      data-spk={speaker.palette}
                      data-selected={selected}
                      data-now={segment.id === playingId}
                      data-miss={missing}
                      aria-label={`${speaker.name} · ${range}`}
                      aria-pressed={selected}
                      title={`${speaker.name} · ${range}: ${text}`}
                      style={{ left: `${left.toFixed(2)}%`, width: `${width.toFixed(2)}%` }}
                      onClick={() => onPick(segment)}
                    />
                  );
                })}
              </div>
            );
          })}
          <div aria-hidden="true" className={`${classes.lane} ${classes.waveLane}`} data-off={bgOff}>
            <div className={classes.wave}>
              {bars.map((h, i) => (
                <span key={i} data-played={(i + 0.5) / BAR_COUNT <= fraction} style={{ height: `${h}%` }} />
              ))}
            </div>
          </div>
          <span aria-hidden="true" className={classes.playhead} style={{ left: `${(fraction * 100).toFixed(2)}%` }}>
            <span className={classes.playheadHandle} />
          </span>
        </div>
      </div>
    </section>
  );
}

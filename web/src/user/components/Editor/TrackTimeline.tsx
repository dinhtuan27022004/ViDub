import { useMemo } from 'react';

import type { Segment } from '@/api/types';

import { blockPlacement, clock, type SpeakerInfo, type TimelineWindow } from './editorModel';
import classes from './Editor.module.css';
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
  mutedTracks: ReadonlySet<string>;
  onToggleTrack: (track: string) => void;
  onPick: (segment: Segment) => void;
  wide: boolean;
  onToggleWide: () => void;
  /** Có Âm thanh nền để phát (outputs/background). */
  hasBackground: boolean;
}

/** Số vạch của sóng Âm thanh nền (chỉ để nhìn, aria-hidden). */
const BAR_COUNT = 64;

/**
 * Hình sóng trang trí của track Âm thanh nền: độ cao suy từ vị trí cửa sổ để đổi theo đoạn đang xem, không phải số
 * đo thật của âm thanh (track chỉ để bật tắt tiếng).
 */
function waveBars(seed: number): number[] {
  const bars: number[] = [];
  let x = Math.floor(seed * 97) + 13;
  for (let i = 0; i < BAR_COUNT; i += 1) {
    x = (x * 1103515245 + 12345) % 2147483648;
    const wave = Math.sin((i / BAR_COUNT) * Math.PI * 3 + seed) * 0.5 + 0.5;
    bars.push(Math.max(2, Math.round(4 + wave * 12 + (x % 9))));
  }
  return bars;
}

/**
 * Dòng thời gian: mỗi nhân vật một track, Âm thanh nền ở cuối. Nút loa của mỗi track tắt hoặc bật tiếng track đó
 * (chỉ đổi ở trình phát); bấm một khối để mở câu.
 */
export function TrackTimeline({
  view,
  t,
  speakers,
  segments,
  selectedId,
  mutedTracks,
  onToggleTrack,
  onPick,
  wide,
  onToggleWide,
  hasBackground,
}: TrackTimelineProps) {
  const span = view.to - view.from;
  const playhead = Math.min(100, Math.max(0, ((t - view.from) / span) * 100));
  const bars = useMemo(() => waveBars(view.from / 30), [view.from]);

  // Câu trong cửa sổ theo nhân vật.
  const bySpeaker = useMemo(() => {
    const map = new Map<string, { segment: Segment; left: number; width: number }[]>();
    for (const segment of segments) {
      if (segment.start >= view.to) break;
      const place = blockPlacement(segment, view);
      if (!place) continue;
      const key = segment.speaker ?? '';
      const list = map.get(key) ?? [];
      list.push({ segment, ...place });
      map.set(key, list);
    }
    return map;
  }, [segments, view]);

  const toggleLabel = wide ? 'Thu gọn dòng thời gian' : 'Mở dòng thời gian toàn chiều rộng';
  const bgOff = mutedTracks.has(BACKGROUND_TRACK);

  return (
    <section aria-labelledby="wave-title" className={classes.timeline}>
      <div className={classes.timelineHead}>
        <h2 id="wave-title" className={classes.timelineTitle}>
          Dòng thời gian
        </h2>
        <span className={classes.timelineMeta}>
          {wide ? (
            <span>
              Đoạn {clock(view.from)}–{clock(view.to)} · bấm một khối để mở câu
            </span>
          ) : null}
          <button
            type="button"
            className={classes.iconBtnDark}
            data-size="xs"
            aria-pressed={wide}
            aria-label={toggleLabel}
            title={toggleLabel}
            onClick={onToggleWide}
          >
            {wide ? <IconShrink size={16} /> : <IconExpand size={16} />}
          </button>
        </span>
      </div>
      <div className={classes.tracks}>
        {speakers.map((speaker) => {
          const off = mutedTracks.has(speaker.id);
          const blocks = bySpeaker.get(speaker.id) ?? [];
          return (
            <div key={speaker.id} className={classes.trackRow}>
              <div className={classes.trackName}>
                <button
                  type="button"
                  className={classes.trackMute}
                  data-off={off}
                  aria-label={`Tắt tiếng ${speaker.name}`}
                  aria-pressed={off}
                  title={off ? `Bật lại tiếng ${speaker.name}` : `Tắt tiếng ${speaker.name}`}
                  onClick={() => onToggleTrack(speaker.id)}
                >
                  {off ? <IconVolumeOff size={16} /> : <IconVolume size={16} />}
                </button>
                <span className={classes.trackLabel} data-off={off}>
                  {speaker.name}
                </span>
              </div>
              <div className={classes.lane}>
                {blocks.length === 0 ? <span className={classes.laneEmpty}>Không nói trong đoạn này</span> : null}
                {blocks.map(({ segment, left, width }) => {
                  const selected = segment.id === selectedId;
                  const label = `${speaker.name} · ${clock(segment.start)}–${clock(segment.end)}`;
                  return (
                    <button
                      key={segment.id}
                      type="button"
                      className={classes.block}
                      data-spk={speaker.palette}
                      data-off={off}
                      data-selected={selected}
                      aria-label={label}
                      aria-pressed={selected}
                      title={label}
                      style={{ left: `${left.toFixed(2)}%`, width: `${width.toFixed(2)}%` }}
                      onClick={() => onPick(segment)}
                    />
                  );
                })}
                <span aria-hidden="true" className={classes.playhead} style={{ left: `${playhead.toFixed(1)}%` }} />
              </div>
            </div>
          );
        })}
        <div className={classes.trackRow}>
          <div className={classes.trackName}>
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
              {bgOff ? <IconVolumeOff size={16} /> : <IconVolume size={16} />}
            </button>
            <span className={classes.trackLabel} data-off={bgOff}>
              Âm thanh nền
            </span>
          </div>
          <div aria-hidden="true" className={classes.lane}>
            <div className={classes.wave} data-off={bgOff}>
              {bars.map((h, i) => (
                <span key={i} style={{ height: `${h}px` }} />
              ))}
            </div>
            <span className={classes.playhead} style={{ left: `${playhead.toFixed(1)}%` }} />
          </div>
        </div>
      </div>
      <div aria-hidden="true" className={classes.ticks}>
        <span className={classes.ticksPad} />
        <span className={classes.ticksRow}>
          <span>{clock(view.from)}</span>
          <span>{clock((view.from + view.to) / 2)}</span>
          <span>{clock(view.to)}</span>
        </span>
      </div>
    </section>
  );
}

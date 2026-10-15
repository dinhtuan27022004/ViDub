/** Nút phát tròn và hình sóng trang trí dùng trong thẻ giọng, file vừa chọn và kết quả nghe thử. */
import { Progress } from '@mantine/core';

import { IconPause, IconPlay } from '@/shared/components/icons';
import { formatDuration } from '@/shared/format';

import { useAudioPlayer, useTrack } from './audioPlayer';
import classes from './Voices.module.css';
import { waveformBars } from './voiceLogic';

export interface PlayButtonProps {
  trackKey: string;
  src: string;
  /** "Nghe giọng Nữ miền Bắc trầm" / "Tạm dừng giọng …". */
  playLabel: string;
  pauseLabel: string;
}

export function PlayButton({ trackKey, src, playLabel, pauseLabel }: PlayButtonProps) {
  const player = useAudioPlayer();
  const track = useTrack(trackKey);
  return (
    <button
      type="button"
      className={classes.playBtn}
      aria-label={track.playing ? pauseLabel : playLabel}
      onClick={() => player.toggle(trackKey, src)}
    >
      {track.playing ? <IconPause size={18} /> : <IconPlay size={18} />}
    </button>
  );
}

export interface WavePlayerProps extends PlayButtonProps {
  /** Độ dài theo API (giây), dùng khi trình duyệt chưa đọc xong metadata. */
  duration: number;
  /** Hạt giống của hình sóng (id giọng). */
  seed: string;
}

/** Thanh phát của thẻ giọng: nút, hình sóng tô theo phần đã nghe, "0:03 / 0:09". */
export function WavePlayer({ trackKey, src, playLabel, pauseLabel, duration, seed }: WavePlayerProps) {
  const track = useTrack(trackKey);
  const bars = waveformBars(seed);
  const total = track.duration > 0 ? track.duration : duration;
  const pct = track.fraction * 100;
  return (
    <div className={classes.player} data-on={track.playing || undefined}>
      <PlayButton trackKey={trackKey} src={src} playLabel={playLabel} pauseLabel={pauseLabel} />
      <span aria-hidden="true" className={classes.wave} data-run={track.playing || undefined}>
        {bars.map((h, i) => (
          <span
            key={i}
            className={classes.bar}
            style={{ height: h, animationDelay: `${-((i * 37) % 520)}ms` }}
            data-on={((i + 0.5) / bars.length) * 100 <= pct ? 'true' : undefined}
          />
        ))}
      </span>
      <span className={classes.time}>
        {formatDuration(track.fraction >= 1 ? total : track.current)} / {formatDuration(total)}
      </span>
    </div>
  );
}

/** Thanh mảnh 4px "Đã nghe" dưới tiêu đề kết quả và file vừa chọn. */
export function ListenedBar({ trackKey, label }: { trackKey: string; label: string }) {
  const track = useTrack(trackKey);
  return (
    <Progress
      size={5}
      value={Math.round(track.fraction * 100)}
      aria-label={label}
      className={classes.thinBar}
      transitionDuration={0}
    />
  );
}

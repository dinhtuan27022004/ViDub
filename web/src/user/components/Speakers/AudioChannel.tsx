/**
 * Một kênh âm thanh cho cả trang (như prototype): bấm nghe thứ khác thì thứ đang phát dừng. Mỗi nguồn có một khoá
 * ("goc:spk_0", "clip:spk_0:seg_00012", "voice:spk_1:voice_3h8d1x7k", "thu:spk_0"); đổi tab nhân vật thì dừng
 * âm thanh của nhân vật khác.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { IconPause, IconPlay } from '@/shared/components/icons';
import { formatDuration } from '@/shared/format';

import {
  AudioChannelContext,
  IDLE_AUDIO,
  useAudioChannel,
  useAudioSource,
  type AudioChannel,
  type AudioState,
} from './audioChannel';
import { waveBars } from './speakerModel';
import classes from './Speakers.module.css';

export function AudioChannelProvider({ children }: { children: ReactNode }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const fallbackRef = useRef<string | null>(null);
  const [state, setState] = useState<AudioState>(IDLE_AUDIO);
  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  });

  const getAudio = useCallback((): HTMLAudioElement => {
    if (audioRef.current) return audioRef.current;
    const audio = new Audio();
    audio.preload = 'auto';
    audio.addEventListener('timeupdate', () => {
      setState((s) => ({ ...s, position: audio.currentTime }));
    });
    audio.addEventListener('loadedmetadata', () => {
      if (Number.isFinite(audio.duration) && audio.duration > 0) setState((s) => ({ ...s, duration: audio.duration }));
    });
    audio.addEventListener('ended', () => {
      setState((s) => ({ ...s, playing: false, position: s.duration }));
    });
    audio.addEventListener('error', () => {
      const fallback = fallbackRef.current;
      if (fallback) {
        fallbackRef.current = null;
        audio.src = fallback;
        void audio.play().catch(() => undefined);
        return;
      }
      setState((s) => ({ ...s, playing: false, failed: true }));
    });
    audioRef.current = audio;
    return audio;
  }, []);

  useEffect(
    () => () => {
      const audio = audioRef.current;
      if (audio) {
        audio.pause();
        audio.removeAttribute('src');
        audio.load();
      }
    },
    [],
  );

  const toggle = useCallback<AudioChannel['toggle']>(
    (key, url, durationHint, fallbackUrl) => {
      const audio = getAudio();
      const current = stateRef.current;
      if (current.key === key && !current.failed) {
        if (current.playing) {
          audio.pause();
          setState({ ...current, playing: false });
        } else {
          if (current.duration > 0 && audio.currentTime >= current.duration - 0.05) audio.currentTime = 0;
          void audio.play().catch(() => setState((s) => ({ ...s, playing: false, failed: true })));
          setState({ ...current, playing: true });
        }
        return;
      }
      audio.pause();
      fallbackRef.current = fallbackUrl ?? null;
      audio.src = url;
      audio.currentTime = 0;
      setState({ key, playing: true, position: 0, duration: durationHint ?? 0, failed: false });
      void audio.play().catch(() => {
        // Lỗi nạp file được xử lý trong sự kiện error (có thể thử nguồn dự phòng).
      });
    },
    [getAudio],
  );

  const stop = useCallback<AudioChannel['stop']>((prefixes) => {
    const current = stateRef.current;
    if (!current.key) return;
    if (prefixes && !prefixes.some((p) => current.key?.startsWith(p))) return;
    audioRef.current?.pause();
    setState(IDLE_AUDIO);
  }, []);

  const value = useMemo<AudioChannel>(() => ({ state, toggle, stop }), [state, toggle, stop]);
  return <AudioChannelContext.Provider value={value}>{children}</AudioChannelContext.Provider>;
}

export interface MiniPlayerProps {
  sourceKey: string;
  url: string;
  title: ReactNode;
  /** Độ dài từ API (giây) để hiện tổng trước khi file nạp xong. */
  durationHint: number | null;
  playLabel: string;
  pauseLabel: string;
  fallbackUrl?: string;
  /** Chú thích khi rê chuột (title) cho cả trình phát, ví dụ "Đoạn mẫu 8 giây, ghép từ câu lúc …". */
  tooltip?: string;
  /** Nền trắng (trong hộp Nghe Thử) thay cho nền xám. */
  onSurface?: boolean;
}

/**
 * Trình phát theo artboard: nút tròn đỏ 56px (nhấp nháy khi đang phát), tiêu đề, "0:03 / 0:08" và sóng âm 48 vạch,
 * phần đã nghe tô đỏ; vạch nhún theo nhịp khi đang phát. Sóng âm là hình trang trí cố định theo khoá nguồn.
 */
export function MiniPlayer({
  sourceKey,
  url,
  title,
  durationHint,
  playLabel,
  pauseLabel,
  fallbackUrl,
  tooltip,
  onSurface = false,
}: MiniPlayerProps) {
  const { toggle } = useAudioChannel();
  const src = useAudioSource(sourceKey);
  const bars = useMemo(() => waveBars(sourceKey), [sourceKey]);
  const total = src.duration > 0 ? src.duration : (durationHint ?? 0);
  const pct = total > 0 ? Math.min(100, Math.round((src.position / total) * 100)) : 0;
  return (
    <div className={classes.player} title={tooltip} data-surface={onSurface} data-pop={onSurface}>
      <button
        type="button"
        className={classes.playerButton}
        data-playing={src.playing}
        aria-label={src.playing ? pauseLabel : playLabel}
        onClick={() => toggle(sourceKey, url, durationHint, fallbackUrl)}
      >
        {src.playing ? <IconPause size={22} /> : <IconPlay size={22} />}
      </button>
      <div className={classes.playerBody}>
        <div className={classes.playerHead}>
          <span className={classes.playerTitle}>{title}</span>
          <span className={`${classes.playerTime} vd-mono vd-num`}>
            {formatDuration(src.position)} / {formatDuration(total)}
          </span>
        </div>
        <div
          role="progressbar"
          aria-label="Đã nghe"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          className={classes.wave}
          data-playing={src.playing}
        >
          {bars.map((h, i) => (
            <span
              // Vạch cố định theo vị trí nên khoá theo chỉ số.
              key={i}
              className={classes.waveBar}
              data-played={((i + 0.5) / bars.length) * 100 <= pct}
              style={{ height: `${h}%`, animationDelay: `calc(var(--vd-motion-k) * -${(i * 137) % 900}ms)` }}
            />
          ))}
        </div>
        {src.failed ? (
          <span role="alert" className={classes.playerError}>
            Chưa phát được đoạn âm thanh này. Bạn thử lại sau nhé.
          </span>
        ) : null}
      </div>
    </div>
  );
}

export interface PlayToggleProps {
  sourceKey: string;
  url: string;
  durationHint?: number | null;
  playLabel: string;
  pauseLabel: string;
  fallbackUrl?: string;
  /** Chữ cạnh biểu tượng ("Nghe thử"/"Dừng nghe"); không có thì nút tròn chỉ có biểu tượng. */
  text?: { play: string; pause: string };
  onPlay?: () => void;
}

/** Nút nghe tròn 44px (câu trong danh sách) hoặc nút phụ có chữ ("Nghe thử") kèm bốn vạch nhún khi đang phát. */
export function PlayToggle({ sourceKey, url, durationHint, playLabel, pauseLabel, fallbackUrl, text, onPlay }: PlayToggleProps) {
  const { toggle } = useAudioChannel();
  const src = useAudioSource(sourceKey);
  const button = (
    <button
      type="button"
      className={text ? classes.listenButton : classes.roundButton}
      data-playing={src.playing}
      aria-label={src.playing ? pauseLabel : playLabel}
      onClick={() => {
        if (!src.playing) onPlay?.();
        toggle(sourceKey, url, durationHint, fallbackUrl);
      }}
    >
      {src.playing ? <IconPause size={16} /> : <IconPlay size={16} />}
      {text ? (src.playing ? text.pause : text.play) : null}
    </button>
  );
  if (!text) return button;
  return (
    <>
      {button}
      {src.playing ? (
        <span aria-hidden="true" className={classes.listenBars}>
          <span />
          <span />
          <span />
          <span />
        </span>
      ) : null}
    </>
  );
}

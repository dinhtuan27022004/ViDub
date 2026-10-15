/**
 * Trình phát kiểu YouTube của trang Hoàn thành (ResultGold.dc.html): thanh điều khiển đè lên hình với lớp tối ở
 * đáy, thanh tiến độ mảnh chạy hết chiều ngang, bấm lên hình để phát/dừng. Đang phát mà không rê chuột thì thanh
 * điều khiển ẩn đi và phụ đề hạ xuống; thông báo đổi tiếng hiện nổi ở góc trên trái rồi tự mờ.
 *
 * Trình phát riêng của trang này (không dùng chung MediaPanel của Duyệt phụ đề); đồng hồ vẫn là usePlayback.
 */
import { useEffect, useRef, useState, type MutableRefObject } from 'react';

import { IconForward5, IconPause, IconPlay, IconRewind5 } from '@/shared/components/icons';

import { clock } from '../Editor/editorModel';
import type { Playback } from '../Editor/usePlayback';

import classes from './ResultPlayer.module.css';

export type AudioChoice = 'vi' | 'orig';

export interface ResultSubtitle {
  /** Khoá của câu (đổi câu thì phụ đề hiện lại có chuyển động). */
  key: string;
  orig: string;
  origLang: string;
  /** Rỗng thì không có dòng tiếng Việt (câu giữ tiếng gốc). */
  vi: string;
  /** Tiếng Việt là dòng chính (chữ trắng lớn), câu gốc chữ xám; ngược lại khi đang nghe tiếng gốc. */
  viFirst: boolean;
}

export interface SwitchNote {
  text: string;
  /** Số lần đổi tiếng: đổi liên tiếp thì thông báo chạy lại chuyển động từ đầu. */
  n: number;
}

export interface ResultPlayerProps {
  videoRef: MutableRefObject<HTMLVideoElement | null>;
  src: string | null;
  poster?: string | null;
  playback: Playback;
  duration: number;
  audio: AudioChoice;
  onAudioChange: (next: AudioChoice) => void;
  subtitle: ResultSubtitle | null;
  subtitlesOn: boolean;
  onToggleSubtitles: () => void;
  muted: boolean;
  onToggleMuted: () => void;
  onSeek: (t: number) => void;
  note: SwitchNote | null;
}

/** Đang phát mà chuột đứng yên quá lâu thì ẩn thanh điều khiển. */
const IDLE_MS = 2500;
const STEP_SECONDS = 5;

const AUDIO_OPTIONS: { key: AudioChoice; first: string; rest: string }[] = [
  { key: 'vi', first: 'Tiếng', rest: 'Việt' },
  { key: 'orig', first: 'Tiếng', rest: 'gốc' },
];

export function ResultPlayer({
  videoRef,
  src,
  poster,
  playback,
  duration,
  audio,
  onAudioChange,
  subtitle,
  subtitlesOn,
  onToggleSubtitles,
  muted,
  onToggleMuted,
  onSeek,
  note,
}: ResultPlayerProps) {
  const { t, playing } = playback;
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const [active, setActive] = useState(false);
  const idleTimer = useRef<number | undefined>(undefined);
  const resumeRef = useRef(false);
  const lastSrcRef = useRef<string | null>(src);

  // Giữ thời điểm và trạng thái phát khi đổi nguồn: nhớ trước khi nguồn mới nạp, áp lại ở loadedmetadata.
  useEffect(() => {
    const video = videoRef.current;
    if (!video || lastSrcRef.current === src) return;
    if (lastSrcRef.current !== null) resumeRef.current = !video.paused;
    lastSrcRef.current = src;
  }, [src, videoRef]);

  useEffect(() => {
    const video = videoRef.current;
    if (video) video.muted = muted;
  }, [muted, videoRef]);

  useEffect(() => () => window.clearTimeout(idleTimer.current), []);

  const poke = () => {
    setActive(true);
    window.clearTimeout(idleTimer.current);
    idleTimer.current = window.setTimeout(() => setActive(false), IDLE_MS);
  };
  const leave = () => {
    window.clearTimeout(idleTimer.current);
    setActive(false);
  };

  const failed = src === null || failedSrc === src;
  const playLabel = playing ? 'Tạm dừng' : 'Phát video';
  const showSub = subtitlesOn && subtitle !== null && !failed;
  const max = Math.max(1, Math.floor(duration));
  const pct = duration > 0 ? Math.min(100, (t / duration) * 100) : 0;
  const isVi = audio === 'vi';

  return (
    <div className={classes.player}>
      <div
        className={classes.frame}
        data-playing={playing}
        data-chrome={!playing || active}
        onPointerMove={poke}
        onPointerDown={poke}
        onPointerLeave={leave}
      >
        {!failed ? (
          <video
            ref={videoRef}
            className={classes.video}
            src={src}
            poster={poster ?? undefined}
            preload="metadata"
            playsInline
            onLoadedMetadata={(event) => {
              const resume = resumeRef.current;
              resumeRef.current = false;
              playback.onLoaded(event.currentTarget, resume);
            }}
            onPlay={() => playback.setPlaying(true)}
            onPause={() => playback.setPlaying(false)}
            onEnded={() => playback.setPlaying(false)}
            // Đổi nguồn thì trình duyệt về giây 0 và báo timeupdate trước khi nạp xong (readyState 0): bỏ qua để
            // onLoaded còn tua về đúng chỗ đang xem.
            onTimeUpdate={(event) => {
              if (event.currentTarget.readyState > 0) playback.onTime(event.currentTarget.currentTime);
            }}
            onSeeked={(event) => {
              if (event.currentTarget.readyState > 0) playback.onTime(event.currentTarget.currentTime);
            }}
            onError={() => {
              setFailedSrc(src);
              playback.setPlaying(false);
            }}
          />
        ) : (
          <div className={classes.unavailable}>
            <span>Chưa phát được video này.</span>
          </div>
        )}

        {/* Bấm lên hình để phát/dừng (bàn phím dùng nút phát ở thanh điều khiển). */}
        {!failed ? (
          <button
            type="button"
            className={classes.hit}
            aria-hidden="true"
            tabIndex={-1}
            onClick={playback.toggle}
          />
        ) : null}

        <span className={classes.tag} key={audio}>
          <span aria-hidden="true" className={classes.langDot} data-vi={isVi} />
          {isVi ? 'Tiếng Việt' : 'Tiếng gốc'}
          {playing && !muted ? (
            <span aria-hidden="true" className={classes.eq}>
              <i />
              <i />
              <i />
            </span>
          ) : null}
        </span>

        {!playing && !failed ? (
          <span aria-hidden="true" className={classes.bigPlay}>
            <IconPlay size={26} />
          </span>
        ) : null}

        {showSub ? (
          <div className={classes.subs} key={subtitle.key}>
            {subtitle.orig ? (
              <span lang={subtitle.origLang} data-main={!subtitle.viFirst || !subtitle.vi}>
                {subtitle.orig}
              </span>
            ) : null}
            {subtitle.vi ? (
              <span lang="vi" data-main={subtitle.viFirst}>
                {subtitle.vi}
              </span>
            ) : null}
          </div>
        ) : null}

        <p role="status" className={classes.note} data-on={note !== null} data-n={note ? note.n % 2 : 0}>
          {note?.text ?? 'Đổi giữa tiếng Việt và tiếng gốc vẫn giữ nguyên chỗ bạn đang xem.'}
        </p>

        <div className={classes.controls}>
          <label htmlFor="seek" className="vd-sr-only">
            Vị trí trong video
          </label>
          <input
            id="seek"
            type="range"
            min={0}
            max={max}
            step={1}
            value={Math.min(max, Math.floor(t))}
            aria-valuetext={`${clock(t)} trên ${clock(duration)}`}
            className={classes.seek}
            style={{ ['--p' as string]: `${pct.toFixed(2)}%` }}
            onChange={(event) => onSeek(Number(event.currentTarget.value))}
          />
          <div className={classes.bar}>
            <div className={classes.side}>
              <button type="button" className={classes.btn} aria-label={playLabel} title={playLabel} onClick={playback.toggle}>
                {playing ? <IconPause size={24} /> : <IconPlay size={24} />}
              </button>
              <button
                type="button"
                className={`${classes.btn} ${classes.skip}`}
                aria-label="Lùi 5 giây"
                title="Lùi 5 giây"
                onClick={() => onSeek(Math.max(0, t - STEP_SECONDS))}
              >
                <IconRewind5 size={26} strokeWidth={2} />
                <span aria-hidden="true" className={classes.skipNum}>
                  5
                </span>
              </button>
              <button
                type="button"
                className={`${classes.btn} ${classes.skip}`}
                aria-label="Tua tới 5 giây"
                title="Tua tới 5 giây"
                onClick={() => onSeek(Math.min(duration, t + STEP_SECONDS))}
              >
                <IconForward5 size={26} strokeWidth={2} />
                <span aria-hidden="true" className={classes.skipNum}>
                  5
                </span>
              </button>
              <button
                type="button"
                className={`${classes.btn} ${classes.mute}`}
                aria-label="Tắt tiếng"
                aria-pressed={muted}
                title={muted ? 'Bật lại tiếng' : 'Tắt tiếng'}
                onClick={onToggleMuted}
              >
                {muted ? <IconVolumeOff /> : <IconVolume />}
              </button>
              <span className={`${classes.time} vd-num`}>
                <span>{clock(t)}</span>
                <span className={classes.total}> / {clock(duration)}</span>
              </span>
            </div>
            <div className={classes.side}>
              <div role="group" aria-label="Âm thanh" className={classes.audio}>
                {AUDIO_OPTIONS.map((option) => (
                  <button
                    key={option.key}
                    type="button"
                    aria-pressed={audio === option.key}
                    onClick={() => onAudioChange(option.key)}
                  >
                    {/* Khung hẹp chỉ hiện "Việt | gốc"; tên đầy đủ vẫn đọc được bằng trình đọc màn hình. */}
                    <span className={classes.audioFirst}>{option.first} </span>
                    {option.rest}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className={`${classes.btn} ${classes.cc}`}
                aria-label="Phụ đề"
                aria-pressed={subtitlesOn}
                title="Phụ đề"
                onClick={onToggleSubtitles}
              >
                <IconCc />
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/* Biểu tượng riêng của trình phát (nét 2 như artboard). */

function IconVolume() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M4 9h4l5-4v14l-5-4H4z" />
      <path d="M17 8.5a5 5 0 0 1 0 7M19.5 6a8.5 8.5 0 0 1 0 12" />
    </svg>
  );
}

function IconVolumeOff() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M4 9h4l5-4v14l-5-4H4z" />
      <path d="M17 9l5 6M22 9l-5 6" />
    </svg>
  );
}

function IconCc() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <rect x="3" y="5" width="18" height="14" rx="3" />
      <path d="M10.5 10.2a2.2 2.2 0 1 0 0 3.6M17 10.2a2.2 2.2 0 1 0 0 3.6" />
    </svg>
  );
}

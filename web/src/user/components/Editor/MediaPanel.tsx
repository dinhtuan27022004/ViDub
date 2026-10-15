import { useEffect, useRef, useState, type ReactNode, type MutableRefObject } from 'react';

import { IconExpand, IconPause, IconPlay, IconShrink, IconSubtitles } from '@/shared/components/icons';

import { clock } from './editorModel';
import classes from './Editor.module.css';
import { IconVolume, IconVolumeOff } from './mediaIcons';

export type AudioChoice = 'vi' | 'orig';

export interface SubtitleView {
  who: string;
  palette: number;
  start: number;
  orig: string;
  origLang: string;
  /** Rỗng thì không có dòng tiếng Việt (câu giữ tiếng gốc, ADR 0997). */
  vi: string;
  /** Tiếng Việt là dòng chính (chữ trắng), câu gốc chữ xám; ngược lại khi đang nghe tiếng gốc. */
  viFirst: boolean;
}

export interface MediaFrameProps {
  videoRef: MutableRefObject<HTMLVideoElement | null>;
  src: string | null;
  /** Chữ thay khung hình khi chưa có video hoặc không phát được. */
  unavailableText: string;
  /** Nhãn góc trên bên phải (Editor: nhân vật · thời điểm; Result: Tiếng Việt / Tiếng gốc). */
  tag?: ReactNode;
  subtitle: SubtitleView | null;
  subtitlesOn: boolean;
  /** Tiếng của video: tắt khi người dùng tắt tiếng hoặc trình trộn đang phát thay. */
  muted: boolean;
  onPlayingChange: (playing: boolean) => void;
  onTime: (t: number) => void;
  /** Nguồn vừa nạp xong: đặt lại thời điểm đang xem; `resume` là đang phát trước khi đổi nguồn. */
  onLoaded: (video: HTMLVideoElement, resume: boolean) => void;
  onEnded?: () => void;
  /** Lớp nổi trong khung hình (nút "Thoát phóng to" của trang Duyệt phụ đề). */
  children?: ReactNode;
}

/**
 * Khung video tối (5.18 của prototype) có phụ đề song ngữ đè lên. Đổi nguồn video (Tiếng Việt / Tiếng gốc) vẫn giữ
 * nguyên chỗ đang xem và tiếp tục phát nếu đang phát.
 */
export function MediaFrame({
  videoRef,
  src,
  unavailableText,
  tag,
  subtitle,
  subtitlesOn,
  muted,
  onPlayingChange,
  onTime,
  onLoaded,
  onEnded,
  children,
}: MediaFrameProps) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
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

  const failed = src !== null && failedSrc === src;
  const showSub = subtitlesOn && subtitle !== null;

  return (
    <div className={classes.frame}>
      {src && !failed ? (
        <video
          ref={videoRef}
          className={classes.video}
          src={src}
          preload="metadata"
          playsInline
          onLoadedMetadata={(event) => {
            const resume = resumeRef.current;
            resumeRef.current = false;
            onLoaded(event.currentTarget, resume);
          }}
          onPlay={() => onPlayingChange(true)}
          onPause={() => onPlayingChange(false)}
          onEnded={() => {
            onPlayingChange(false);
            onEnded?.();
          }}
          // Đổi nguồn thì trình duyệt về giây 0 và báo timeupdate trước khi nạp xong (readyState 0): bỏ qua để
          // onLoaded còn tua về đúng chỗ đang xem.
          onTimeUpdate={(event) => {
            if (event.currentTarget.readyState > 0) onTime(event.currentTarget.currentTime);
          }}
          onSeeked={(event) => {
            if (event.currentTarget.readyState > 0) onTime(event.currentTarget.currentTime);
          }}
          onError={() => {
            setFailedSrc(src);
            onPlayingChange(false);
          }}
        />
      ) : (
        <div className={classes.videoPlaceholder}>
          <span>{unavailableText}</span>
        </div>
      )}
      {children}
      {tag ? <span className={classes.frameTag}>{tag}</span> : null}
      {showSub ? (
        <div className={classes.subtitles}>
          {subtitle.orig ? (
            <span lang={subtitle.origLang} className={classes.subOrig} data-main={!subtitle.viFirst || !subtitle.vi}>
              {subtitle.orig}
            </span>
          ) : null}
          {subtitle.vi ? (
            <span lang="vi" className={classes.subVi} data-main={subtitle.viFirst}>
              {subtitle.vi}
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** Nhãn nhân vật · thời điểm ở góc khung (Editor). */
export function SpeakerTag({ who, palette, start }: { who: string; palette: number; start: number }) {
  return (
    <>
      <span aria-hidden="true" className={classes.tagDot} data-spk={palette} />
      {who} · {clock(start)}
    </>
  );
}

export interface PlayButtonProps {
  playing: boolean;
  disabled?: boolean;
  onToggle: () => void;
  /** aria-label khi đang phát (Editor: "Tạm dừng video"; Result: "Tạm dừng"). */
  pauseLabel?: string;
}

export function PlayButton({ playing, disabled, onToggle, pauseLabel = 'Tạm dừng video' }: PlayButtonProps) {
  return (
    <button
      type="button"
      className={classes.playBtn}
      aria-label={playing ? pauseLabel : 'Phát video'}
      onClick={onToggle}
      disabled={disabled}
    >
      {playing ? <IconPause size={22} /> : <IconPlay size={22} />}
    </button>
  );
}

export function MuteButton({
  muted,
  onToggle,
  size = 'md',
}: {
  muted: boolean;
  onToggle: () => void;
  size?: 'md' | 'sm';
}) {
  return (
    <button
      type="button"
      className={classes.iconBtnDark}
      data-size={size}
      aria-label="Tắt tiếng"
      aria-pressed={muted}
      title={muted ? 'Bật lại tiếng' : 'Tắt tiếng'}
      onClick={onToggle}
    >
      {muted ? <IconVolumeOff size={20} /> : <IconVolume size={20} />}
    </button>
  );
}

/** Phóng to / thu nhỏ khung phim (chế độ phóng to của trang Duyệt phụ đề). */
export function TheaterButton({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  const label = on ? 'Thu nhỏ khung phim' : 'Phóng to khung phim';
  return (
    <button
      type="button"
      className={`${classes.iconBtnDark} ${classes.theaterBtn}`}
      aria-label={label}
      title={label}
      aria-pressed={on}
      onClick={onToggle}
    >
      {on ? <IconShrink size={20} /> : <IconExpand size={20} />}
    </button>
  );
}

export function SubtitlesButton({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  return (
    <button type="button" className={classes.subsBtn} aria-pressed={on} onClick={onToggle}>
      <IconSubtitles size={18} />
      Phụ đề
    </button>
  );
}

export function AudioSwitch({ value, onChange }: { value: AudioChoice; onChange: (value: AudioChoice) => void }) {
  const options: { key: AudioChoice; label: string }[] = [
    { key: 'vi', label: 'Tiếng Việt' },
    { key: 'orig', label: 'Tiếng gốc' },
  ];
  return (
    <div role="group" aria-label="Âm thanh" className={classes.audioGroup}>
      {options.map((option) => (
        <button
          key={option.key}
          type="button"
          aria-pressed={value === option.key}
          className={classes.audioOpt}
          onClick={() => onChange(option.key)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

/** Mã thời gian "1:23 / 5:12". */
export function TimeCode({ t, duration }: { t: number; duration: number }) {
  return (
    <span className={classes.timecode}>
      {clock(t)} <span className={classes.timecodeTotal}>/ {clock(duration)}</span>
    </span>
  );
}

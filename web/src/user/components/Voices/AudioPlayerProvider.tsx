/** Nơi giữ thẻ <audio> dùng chung của trang Giọng đọc (xem audioPlayer.ts). */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { AudioPlayerContext, IDLE_PLAYER as IDLE, type PlayerState } from './audioPlayer';

export function AudioPlayerProvider({ children }: { children: ReactNode }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const keyRef = useRef<string | null>(null);
  const [state, setState] = useState<PlayerState>(IDLE);

  const element = useCallback((): HTMLAudioElement => {
    if (audioRef.current) return audioRef.current;
    const audio = new Audio();
    audio.preload = 'auto';
    const sync = (patch: Partial<PlayerState>) => {
      setState((old) => (old.key === keyRef.current ? { ...old, ...patch } : old));
    };
    audio.addEventListener('timeupdate', () => sync({ current: audio.currentTime }));
    audio.addEventListener('loadedmetadata', () =>
      sync({ duration: Number.isFinite(audio.duration) ? audio.duration : 0 }),
    );
    audio.addEventListener('play', () => sync({ playing: true, ended: false, failed: false }));
    audio.addEventListener('pause', () => sync({ playing: false }));
    audio.addEventListener('ended', () => sync({ playing: false, ended: true, current: audio.duration || 0 }));
    audio.addEventListener('error', () => sync({ playing: false, failed: true }));
    audioRef.current = audio;
    return audio;
  }, []);

  const start = useCallback(
    (key: string, src: string, fromStart: boolean) => {
      const audio = element();
      if (keyRef.current !== key) {
        audio.pause();
        keyRef.current = key;
        audio.src = src;
        setState({ ...IDLE, key });
      } else if (fromStart || audio.ended) {
        audio.currentTime = 0;
      }
      audio.play().catch(() => {
        // Trình duyệt chặn tự phát hoặc không đọc được file: nút vẫn ở trạng thái "Nghe".
        setState((old) => (old.key === key ? { ...old, playing: false } : old));
      });
    },
    [element],
  );

  const toggle = useCallback(
    (key: string, src: string) => {
      const audio = audioRef.current;
      if (audio && keyRef.current === key && !audio.paused) {
        audio.pause();
        return;
      }
      start(key, src, false);
    },
    [start],
  );

  const play = useCallback((key: string, src: string) => start(key, src, true), [start]);

  const stop = useCallback((key?: string) => {
    const audio = audioRef.current;
    if (!audio || (key !== undefined && keyRef.current !== key)) return;
    audio.pause();
    audio.removeAttribute('src');
    keyRef.current = null;
    setState(IDLE);
  }, []);

  useEffect(
    () => () => {
      const audio = audioRef.current;
      if (audio) {
        audio.pause();
        audio.removeAttribute('src');
      }
    },
    [],
  );

  const value = useMemo(() => ({ state, toggle, play, stop }), [state, toggle, play, stop]);
  return <AudioPlayerContext.Provider value={value}>{children}</AudioPlayerContext.Provider>;
}


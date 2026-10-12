/**
 * Đồng hồ của trình phát: đọc thời điểm video theo khung hình khi đang phát (đầu đọc trên dòng thời gian chạy mượt),
 * và điều khiển trình trộn theo track (F70).
 */
import { useCallback, useEffect, useRef, useState, type MutableRefObject } from 'react';

import { TrackMixer, type MixerConfig } from './trackMixer';

/** Cập nhật state thời điểm tối đa 10 lần mỗi giây. */
const TICK_MS = 100;

export interface Playback {
  t: number;
  playing: boolean;
  setPlaying: (playing: boolean) => void;
  /** Thời điểm do video báo (timeupdate, seeked). */
  onTime: (t: number) => void;
  /** Video vừa nạp (lần đầu hoặc đổi nguồn): tua tới chỗ đang xem, phát tiếp nếu đang phát. */
  onLoaded: (video: HTMLVideoElement, resume: boolean) => void;
  toggle: () => void;
  /** Tua tới thời điểm t (giây). */
  seek: (t: number) => void;
}

export function usePlayback(
  videoRef: MutableRefObject<HTMLVideoElement | null>,
  initial: number,
  mixerConfig: MixerConfig,
): Playback {
  const [t, setT] = useState(initial);
  const [playing, setPlaying] = useState(false);
  const tRef = useRef(initial);
  const mixerRef = useRef<TrackMixer | null>(null);

  const mixer = useCallback(() => {
    mixerRef.current ??= new TrackMixer();
    return mixerRef.current;
  }, []);

  useEffect(
    () => () => {
      mixerRef.current?.dispose();
      mixerRef.current = null;
    },
    [],
  );

  // Cấu hình đổi (tắt bật track, đổi tiếng) thì đồng bộ ngay.
  useEffect(() => {
    const m = mixer();
    m.configure(mixerConfig);
    m.sync(tRef.current, playing);
  }, [mixer, mixerConfig, playing]);

  // Đang phát: đọc currentTime mỗi khung hình cho trình trộn, cập nhật state mỗi 100 ms.
  useEffect(() => {
    if (!playing) return undefined;
    let frame = 0;
    let last = 0;
    const loop = (now: number) => {
      const video = videoRef.current;
      if (video) {
        const time = video.currentTime;
        tRef.current = time;
        mixer().sync(time, !video.paused);
        if (now - last >= TICK_MS) {
          last = now;
          setT(time);
        }
      }
      frame = requestAnimationFrame(loop);
    };
    frame = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(frame);
  }, [playing, videoRef, mixer]);

  const onTime = useCallback(
    (time: number) => {
      tRef.current = time;
      setT(time);
      mixer().sync(time, !(videoRef.current?.paused ?? true));
    },
    [mixer, videoRef],
  );

  const onLoaded = useCallback((video: HTMLVideoElement, resume: boolean) => {
    if (Math.abs(video.currentTime - tRef.current) > 0.05) video.currentTime = tRef.current;
    if (resume) void video.play().catch(() => setPlaying(false));
  }, []);

  const seek = useCallback(
    (time: number) => {
      const target = Math.max(0, time);
      const video = videoRef.current;
      if (video) video.currentTime = target;
      tRef.current = target;
      setT(target);
      const m = mixer();
      m.seeked();
      m.sync(target, !(video?.paused ?? true));
    },
    [mixer, videoRef],
  );

  const toggle = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      if (video.ended) video.currentTime = 0;
      void video.play().catch(() => setPlaying(false));
    } else {
      video.pause();
    }
  }, [videoRef]);

  return { t, playing, setPlaying, onTime, onLoaded, toggle, seek };
}

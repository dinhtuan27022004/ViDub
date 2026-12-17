/**
 * Một trình phát audio dùng chung cho cả trang Giọng đọc: mẫu giọng, file vừa chọn, kết quả nghe thử. Mỗi lúc
 * chỉ phát một đoạn (bấm đoạn khác thì đoạn đang phát dừng), như prototype.
 */
import { createContext, useContext } from 'react';

export interface PlayerState {
  /** Khoá của đoạn đang nạp hoặc đang phát ("voice:<id>", "file", "result:<task_id>"). */
  key: string | null;
  playing: boolean;
  /** Giây đã phát của đoạn hiện tại. */
  current: number;
  /** Độ dài theo trình duyệt (0 khi chưa biết). */
  duration: number;
  /** Đoạn hiện tại đã phát hết. */
  ended: boolean;
  /** Trình duyệt không phát được đoạn này. */
  failed: boolean;
}

export interface AudioPlayerApi {
  state: PlayerState;
  /** Phát hoặc tạm dừng đoạn `key` từ `src`; bấm đoạn khác thì đổi đoạn. */
  toggle: (key: string, src: string) => void;
  /** Phát ngay đoạn `key` từ đầu (kết quả nghe thử vừa xong). */
  play: (key: string, src: string) => void;
  /** Dừng nếu đoạn đang phát là `key` (không truyền thì dừng mọi đoạn). */
  stop: (key?: string) => void;
}

export const IDLE_PLAYER: PlayerState = { key: null, playing: false, current: 0, duration: 0, ended: false, failed: false };

export const AudioPlayerContext = createContext<AudioPlayerApi | null>(null);

export function useAudioPlayer(): AudioPlayerApi {
  const ctx = useContext(AudioPlayerContext);
  if (!ctx) throw new Error('useAudioPlayer cần AudioPlayerProvider');
  return ctx;
}

/** Trạng thái của một đoạn cụ thể. */
export function useTrack(key: string): { playing: boolean; current: number; duration: number; fraction: number } {
  const { state } = useAudioPlayer();
  if (state.key !== key) return { playing: false, current: 0, duration: 0, fraction: 0 };
  const fraction = state.ended ? 1 : state.duration > 0 ? Math.min(1, state.current / state.duration) : 0;
  return { playing: state.playing, current: state.current, duration: state.duration, fraction };
}

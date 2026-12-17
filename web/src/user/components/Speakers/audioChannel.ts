/**
 * Ngữ cảnh của kênh âm thanh chung cho trang Thông tin nhân vật (AudioChannelProvider ở AudioChannel.tsx).
 */
import { createContext, useContext } from 'react';

export interface AudioState {
  key: string | null;
  playing: boolean;
  /** Giây đã phát. */
  position: number;
  /** Độ dài (giây) đọc từ file, hoặc gợi ý từ API khi file chưa nạp. */
  duration: number;
  /** File không phát được. */
  failed: boolean;
}

export interface AudioChannel {
  state: AudioState;
  /** Phát hoặc tạm dừng nguồn `key`; nguồn khác đang phát thì dừng. `fallbackUrl` dùng khi url lỗi. */
  toggle: (key: string, url: string, durationHint?: number | null, fallbackUrl?: string) => void;
  /** Dừng nếu nguồn đang phát có khoá bắt đầu bằng một trong các tiền tố (không truyền: dừng hết). */
  stop: (prefixes?: readonly string[]) => void;
}

export const IDLE_AUDIO: AudioState = { key: null, playing: false, position: 0, duration: 0, failed: false };

export const AudioChannelContext = createContext<AudioChannel | null>(null);

export function useAudioChannel(): AudioChannel {
  const channel = useContext(AudioChannelContext);
  if (!channel) throw new Error('useAudioChannel cần AudioChannelProvider');
  return channel;
}

/** Trạng thái của một nguồn: đang phát, đã nghe bao nhiêu. */
export function useAudioSource(key: string): { playing: boolean; position: number; duration: number; failed: boolean } {
  const { state } = useAudioChannel();
  const mine = state.key === key;
  return {
    playing: mine && state.playing,
    position: mine ? state.position : 0,
    duration: mine ? state.duration : 0,
    failed: mine && state.failed,
  };
}

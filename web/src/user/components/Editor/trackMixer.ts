/**
 * Phát theo track khi người dùng tắt tiếng một track trên dòng thời gian (F70). Thao tác chỉ đổi ở trình phát,
 * không ghi gì vào job.
 *
 * Khi không track nào bị tắt, video phát tiếng của chính nó (đầy đủ và khớp nhất). Khi có track bị tắt, video
 * im tiếng và trình trộn phát thay: Âm thanh nền (outputs/background) bám theo thời điểm của video, còn mỗi nhân
 * vật phát câu đang nói bằng audio của câu (giọng Việt kind=tts, hoặc lời gốc kind=vocals; ADR 0921). Track bị tắt
 * thì không phát.
 */

export interface MixerSegment {
  id: string;
  start: number;
  end: number;
  speaker: string | null;
}

export interface MixerConfig {
  /** Có track nào bị tắt: bật trình trộn và tắt tiếng video. */
  enabled: boolean;
  /** Đường dẫn Âm thanh nền; null khi chưa có (khâu separate chưa xong). */
  backgroundUrl: string | null;
  backgroundMuted: boolean;
  /** Nhân vật đang tắt tiếng. */
  mutedSpeakers: ReadonlySet<string>;
  /** Câu theo từng nhân vật, sắp theo start. */
  segmentsBySpeaker: ReadonlyMap<string, readonly MixerSegment[]>;
  /** Audio của một câu; null khi câu không có tiếng để phát (chưa có giọng Việt). */
  clipUrl: (segment: MixerSegment) => string | null;
  /**
   * Clip có độ dài khớp câu (lời gốc) nên được chỉnh lệch; giọng Việt thì chỉ phát từ đầu. Hàm thì quyết theo từng câu
   * (video lồng tiếng: câu giữ tiếng gốc phát stem giọng gốc, ADR 0997).
   */
  clipFollowsTimeline: boolean | ((segment: MixerSegment) => boolean);
  /** Người dùng bấm "Tắt tiếng" cho cả trình phát. */
  muted: boolean;
}

/** Lệch quá ngưỡng này (giây) thì tua lại cho khớp video. */
const DRIFT = 0.35;

function quietPlay(el: HTMLMediaElement): void {
  const result = el.play() as Promise<void> | undefined;
  // play() bị chặn (chưa có thao tác người dùng, file lỗi): bỏ qua, lần đồng bộ sau thử lại.
  result?.catch(() => undefined);
}

function activeAt(list: readonly MixerSegment[] | undefined, t: number): MixerSegment | null {
  if (!list) return null;
  let hit: MixerSegment | null = null;
  for (const item of list) {
    if (item.start > t) break;
    if (t < item.end) hit = item;
  }
  return hit;
}

interface Clip {
  el: HTMLAudioElement;
  segmentId: string | null;
  url: string | null;
}

export class TrackMixer {
  private config: MixerConfig | null = null;
  private background: HTMLAudioElement | null = null;
  private readonly clips = new Map<string, Clip>();
  private readonly createAudio: () => HTMLAudioElement;

  constructor(createAudio: () => HTMLAudioElement = () => new Audio()) {
    this.createAudio = createAudio;
  }

  configure(config: MixerConfig): void {
    this.config = config;
    if (!config.enabled) this.stopAll();
  }

  /** Gọi liên tục khi video phát, và khi tua hoặc dừng. */
  sync(t: number, playing: boolean): void {
    const config = this.config;
    if (!config?.enabled) {
      this.stopAll();
      return;
    }
    this.syncBackground(config, t, playing);
    for (const [speaker, list] of config.segmentsBySpeaker) {
      const clip = this.clipFor(speaker);
      if (config.mutedSpeakers.has(speaker)) {
        clip.el.pause();
        continue;
      }
      const segment = activeAt(list, t);
      const url = segment ? config.clipUrl(segment) : null;
      if (!segment || !url) {
        clip.el.pause();
        clip.segmentId = null;
        continue;
      }
      const offset = Math.max(0, t - segment.start);
      const follows =
        typeof config.clipFollowsTimeline === 'function' ? config.clipFollowsTimeline(segment) : config.clipFollowsTimeline;
      clip.el.muted = config.muted;
      if (clip.segmentId !== segment.id || clip.url !== url) {
        clip.segmentId = segment.id;
        clip.url = url;
        clip.el.src = url;
        clip.el.currentTime = follows ? offset : 0;
      } else if (follows && Math.abs(clip.el.currentTime - offset) > DRIFT) {
        clip.el.currentTime = offset;
      }
      if (playing) {
        if (clip.el.paused && !clip.el.ended) quietPlay(clip.el);
      } else {
        clip.el.pause();
      }
    }
  }

  /** Người dùng tua: câu đang phát được nạp lại từ đúng chỗ ở lần đồng bộ sau. */
  seeked(): void {
    for (const clip of this.clips.values()) clip.segmentId = null;
  }

  dispose(): void {
    this.stopAll();
    for (const clip of this.clips.values()) clip.el.removeAttribute('src');
    this.clips.clear();
    this.background?.removeAttribute('src');
    this.background = null;
    this.config = null;
  }

  private clipFor(speaker: string): Clip {
    let clip = this.clips.get(speaker);
    if (!clip) {
      const el = this.createAudio();
      el.preload = 'auto';
      clip = { el, segmentId: null, url: null };
      this.clips.set(speaker, clip);
    }
    return clip;
  }

  private syncBackground(config: MixerConfig, t: number, playing: boolean): void {
    if (!config.backgroundUrl || config.backgroundMuted) {
      this.background?.pause();
      return;
    }
    let bg = this.background;
    if (!bg) {
      bg = this.createAudio();
      bg.preload = 'auto';
      this.background = bg;
    }
    if (bg.getAttribute('src') !== config.backgroundUrl) {
      bg.src = config.backgroundUrl;
      bg.currentTime = t;
    } else if (Math.abs(bg.currentTime - t) > DRIFT) {
      bg.currentTime = t;
    }
    bg.muted = config.muted;
    if (playing) {
      if (bg.paused) quietPlay(bg);
    } else {
      bg.pause();
    }
  }

  private stopAll(): void {
    this.background?.pause();
    for (const clip of this.clips.values()) {
      clip.el.pause();
      clip.segmentId = null;
    }
  }
}

import { describe, expect, it } from 'vitest';

import { TrackMixer, type MixerConfig, type MixerSegment } from './trackMixer';

/** Audio giả: đủ thuộc tính TrackMixer dùng, chạy trên Node. */
class FakeAudio {
  src = '';
  currentTime = 0;
  paused = true;
  ended = false;
  muted = false;
  preload = '';
  plays = 0;
  getAttribute(name: string) {
    return name === 'src' && this.src ? this.src : null;
  }
  removeAttribute() {
    this.src = '';
  }
  play() {
    this.paused = false;
    this.plays += 1;
    return Promise.resolve();
  }
  pause() {
    this.paused = true;
  }
}

const segs: MixerSegment[] = [
  { id: 'seg_00012', start: 83.42, end: 86.1, speaker: 'spk_0' },
  { id: 'seg_00013', start: 86.4, end: 88.95, speaker: 'spk_1' },
];

function setup(over: Partial<MixerConfig> = {}) {
  const made: FakeAudio[] = [];
  const mixer = new TrackMixer(() => {
    const a = new FakeAudio();
    made.push(a);
    return a as unknown as HTMLAudioElement;
  });
  const config: MixerConfig = {
    enabled: true,
    backgroundUrl: '/api/v1/jobs/j/outputs/background',
    backgroundMuted: false,
    mutedSpeakers: new Set(['spk_1']),
    segmentsBySpeaker: new Map([
      ['spk_0', [segs[0]!]],
      ['spk_1', [segs[1]!]],
    ]),
    clipUrl: (s) => `/clip/${s.id}`,
    clipFollowsTimeline: true,
    muted: false,
    ...over,
  };
  mixer.configure(config);
  return { mixer, made, config };
}

describe('TrackMixer', () => {
  it('phát âm thanh nền và câu của nhân vật đang bật, không phát nhân vật đã tắt', () => {
    const { mixer, made } = setup();
    mixer.sync(84, true);
    const bg = made.find((a) => a.src.includes('background'));
    expect(bg?.paused).toBe(false);
    expect(bg?.currentTime).toBe(84);
    const clip = made.find((a) => a.src === '/clip/seg_00012');
    expect(clip?.paused).toBe(false);
    expect(clip?.currentTime).toBeCloseTo(84 - 83.42);
    mixer.sync(87, true);
    expect(made.some((a) => a.src === '/clip/seg_00013')).toBe(false);
    expect(clip?.paused).toBe(true);
  });

  it('tắt âm thanh nền và dừng khi video dừng; tắt trình trộn thì dừng hết', () => {
    const { mixer, made, config } = setup({ backgroundMuted: true });
    mixer.sync(84, true);
    expect(made.some((a) => a.src.includes('background'))).toBe(false);
    mixer.sync(84.5, false);
    expect(made.every((a) => a.paused)).toBe(true);
    mixer.sync(84.6, true);
    mixer.configure({ ...config, enabled: false });
    expect(made.every((a) => a.paused)).toBe(true);
  });

  it('giọng Việt chỉ phát từ đầu câu, không chỉnh lệch', () => {
    const { mixer, made } = setup({ clipFollowsTimeline: false, mutedSpeakers: new Set() });
    mixer.sync(84, true);
    const clip = made.find((a) => a.src === '/clip/seg_00012');
    expect(clip?.currentTime).toBe(0);
    clip!.currentTime = 0.1;
    mixer.sync(85.5, true);
    expect(clip?.currentTime).toBe(0.1);
  });

  it('video lồng tiếng: câu giữ tiếng gốc phát stem giọng gốc theo thời điểm, câu khác phát giọng Việt từ đầu', () => {
    const kept = new Set(['seg_00013']);
    const { mixer, made } = setup({
      mutedSpeakers: new Set(),
      clipUrl: (s) => (kept.has(s.id) ? `/vocals/${s.id}` : `/tts/${s.id}`),
      clipFollowsTimeline: (s) => kept.has(s.id),
    });
    mixer.sync(84, true);
    expect(made.find((a) => a.src === '/tts/seg_00012')?.currentTime).toBe(0);
    mixer.sync(87, true);
    const vocals = made.find((a) => a.src === '/vocals/seg_00013');
    expect(vocals?.paused).toBe(false);
    expect(vocals?.currentTime).toBeCloseTo(87 - 86.4);
  });
});

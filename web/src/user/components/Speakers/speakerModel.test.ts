import { describe, expect, it } from 'vitest';

import type { Voice } from '@/api/speakers';
import type { Segment, Speaker } from '@/api/types';

import {
  confirmPayload,
  dirtyParts,
  draftOf,
  effectiveName,
  fallbackName,
  isDirty,
  missingVoiceIds,
  noisySampleSegments,
  patchPayload,
  pickState,
  previewHelp,
  previewBlockReason,
  sampleCaption,
  speakerInitials,
  speakerMetaLine,
  speechShares,
  voiceUse,
  waveBars,
} from './speakerModel';

function speaker(id: string, patch: Partial<Speaker> = {}): Speaker {
  const n = Number(id.split('_')[1]);
  return {
    id,
    label: `SPK_${n}`,
    name: `Nhân vật ${n + 1}`,
    relation: null,
    segment_count: 10,
    total_speech: 20,
    voice_mode: 'clone',
    voice_id: null,
    ref: {
      audio_url: `/api/v1/jobs/job_7k2m9qxa/speakers/${id}/ref-audio`,
      spans: [
        { start: 83.42, end: 86.1 },
        { start: 95.2, end: 100.9 },
      ],
      duration: 8.38,
      source: 'auto',
    },
    ...patch,
  };
}

function segment(id: string, start: number, end: number, patch: Partial<Segment> = {}): Segment {
  return {
    id,
    idx: Number(id.slice(4)),
    start,
    end,
    duration: end - start,
    speaker: 'spk_0',
    addressee: null,
    text: '你怎么现在才来？',
    words: [],
    vi: null,
    vi_max_chars: 40,
    vi_max_syllables: 11,
    vi_min_syllables: 8,
    asr_confidence: 0.9,
    flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false },
    vi_edited: false,
    timing_edited: false,
    translation: { stale: false },
    version: 1,
    tts: null,
    ...patch,
  };
}

const VOICE: Voice = {
  id: 'voice_3h8d1x7k',
  is_builtin: true,
  name: 'Nữ miền Bắc trầm',
  gender: 'female',
  duration: 9.4,
  ref_text: null,
  source: { type: 'upload' },
  consent_note: 'Đã đồng ý',
  created_at: '2026-10-07T09:12:30Z',
};

describe('tên và bản nháp', () => {
  it('tên mặc định suy từ nhãn SPK_n', () => {
    expect(fallbackName({ id: 'spk_2', label: 'SPK_2' })).toBe('Nhân vật 3');
    expect(speakerInitials('Nhân vật 3')).toBe('N3');
    expect(speakerInitials('Lão Trương')).toBe('LT');
  });

  it('để trống tên thì dùng tên mặc định và không tính là thay đổi', () => {
    const s = speaker('spk_1');
    const draft = { ...draftOf(s), name: '   ' };
    expect(effectiveName(draft, s)).toBe('Nhân vật 2');
    expect(isDirty(draft, s)).toBe(false);
  });

  it('đổi tên và giọng thì báo phần chưa lưu', () => {
    const s = speaker('spk_0');
    const draft = { name: 'Lão Trương', voice_mode: 'voice' as const, voice_id: VOICE.id };
    expect(dirtyParts(draft, s)).toEqual(['tên', 'giọng']);
    expect(patchPayload(draft, s)).toEqual({ name: 'Lão Trương', voice_mode: 'voice', voice_id: VOICE.id });
  });

  it('PATCH chỉ gửi phần đã đổi; chế độ clone gửi voice_id null', () => {
    const s = speaker('spk_1', { voice_mode: 'voice', voice_id: VOICE.id });
    expect(patchPayload({ name: s.name, voice_mode: 'clone_per_line', voice_id: VOICE.id }, s)).toEqual({
      voice_mode: 'clone_per_line',
      voice_id: null,
    });
  });

  it('body của confirm có đủ mọi nhân vật, nhân vật chưa sửa giữ giá trị đang lưu', () => {
    const a = speaker('spk_0');
    const b = speaker('spk_1', { voice_mode: 'voice', voice_id: VOICE.id });
    const body = confirmPayload([a, b], { spk_0: { name: 'Lão Trương', voice_mode: 'clone', voice_id: null } });
    expect(body).toEqual([
      { id: 'spk_0', name: 'Lão Trương', voice_mode: 'clone', voice_id: null },
      { id: 'spk_1', name: 'Nhân vật 2', voice_mode: 'voice', voice_id: VOICE.id },
    ]);
  });

  it('nhân vật chọn giọng có sẵn mà chưa chọn giọng bị chỉ ra', () => {
    const a = speaker('spk_0');
    const c = speaker('spk_2');
    expect(missingVoiceIds([a, c], { spk_2: { name: 'Nhân vật 3', voice_mode: 'voice', voice_id: null } })).toEqual([
      'spk_2',
    ]);
  });
});

describe('giọng đang dùng', () => {
  it('theo chế độ và giọng đã chọn', () => {
    const base = { name: 'X', voice_id: null };
    expect(voiceUse({ ...base, voice_mode: 'clone' }, 'Lão Trương', [], false)).toMatchObject({
      badge: 'Giữ giọng gốc',
      who: 'Giọng gốc của Lão Trương',
      usesSample: true,
    });
    expect(voiceUse({ ...base, voice_mode: 'clone_per_line' }, 'A', [], false).badge).toBe('Giọng gốc từng câu');
    expect(voiceUse({ ...base, voice_mode: 'voice' }, 'A', [VOICE], false)).toMatchObject({
      badge: 'Chưa chọn giọng',
      missing: true,
    });
    expect(voiceUse({ name: 'A', voice_mode: 'voice', voice_id: VOICE.id }, 'A', [VOICE], false).badge).toBe(
      'Giọng Nữ miền Bắc trầm',
    );
    expect(voiceUse({ ...base, voice_mode: 'clone' }, 'A', [], true).badge).toBe('Giọng đọc chuẩn');
  });

  it('chưa nghe thử được khi câu trống, quá 200 ký tự hoặc chưa chọn giọng', () => {
    const ok = voiceUse({ name: 'A', voice_mode: 'clone', voice_id: null }, 'A', [], false);
    const missing = voiceUse({ name: 'A', voice_mode: 'voice', voice_id: null }, 'A', [], false);
    expect(previewBlockReason('  ', ok)?.bad).toBe(false);
    expect(previewBlockReason('a'.repeat(201), ok)).toEqual({
      text: 'Câu dài hơn 200 ký tự, bạn rút ngắn giúp nhé.',
      bad: true,
    });
    expect(previewBlockReason('Sao giờ anh mới tới?', missing)?.text).toBe(
      'Bạn chọn một giọng có sẵn ở trên trước, rồi nghe thử câu này.',
    );
    expect(previewBlockReason('Sao giờ anh mới tới?', ok)).toBeNull();
  });

  it('lời ngắn dưới ô Nghe Thử theo giọng đang dùng', () => {
    const clone = voiceUse({ name: 'A', voice_mode: 'clone', voice_id: null }, 'A', [], false);
    const library = voiceUse({ name: 'A', voice_mode: 'voice', voice_id: VOICE.id }, 'A', [VOICE], false);
    const standard = voiceUse({ name: 'A', voice_mode: 'clone', voice_id: null }, 'A', [], true);
    expect(previewHelp(clone, 'clone')).toBe('Chỉ để nghe thử, không đổi video.');
    expect(previewHelp(library, 'voice')).toBe('Đọc bằng giọng Nữ miền Bắc trầm · chỉ để nghe thử.');
    expect(previewHelp(standard, 'clone')).toBe('Đọc bằng Giọng đọc chuẩn · chỉ để nghe thử.');
  });
});

describe('sóng âm', () => {
  it('cố định theo khoá nguồn, 48 vạch cao 18–100%', () => {
    const a = waveBars('goc:spk_0');
    expect(a).toHaveLength(48);
    expect(a).toEqual(waveBars('goc:spk_0'));
    expect(a).not.toEqual(waveBars('goc:spk_1'));
    expect(Math.min(...a)).toBeGreaterThanOrEqual(18);
    expect(Math.max(...a)).toBeLessThanOrEqual(100);
  });
});

describe('Tóm tắt', () => {
  it('phần trăm lời thoại theo total_speech cộng lại đúng 100', () => {
    const shares = speechShares([
      { id: 'spk_0', total_speech: 96.4 },
      { id: 'spk_1', total_speech: 128.7 },
      { id: 'spk_2', total_speech: 61.5 },
    ]);
    expect(shares).toEqual({ spk_0: 34, spk_1: 45, spk_2: 21 });
    expect(Object.values(shares).reduce((a, b) => a + b, 0)).toBe(100);
    expect(speechShares([{ id: 'spk_0', total_speech: 0 }])).toEqual({ spk_0: 0 });
  });

  it('dòng mô tả của thẻ', () => {
    expect(speakerMetaLine({ segment_count: 41, total_speech: 96.4 })).toBe('41 câu thoại · nói tổng cộng 1:36');
  });
});

describe('đoạn mẫu', () => {
  it('chú thích đoạn mẫu tự cắt và đoạn bạn chọn', () => {
    const s = speaker('spk_0');
    expect(sampleCaption(s.ref, 'Lão Trương')).toBe(
      'Đoạn mẫu 8 giây, ghép từ câu lúc 1:23 và 1:35. Chỉ có lời của Lão Trương.',
    );
    const manual = { ...s.ref!, source: 'manual' as const, spans: [{ start: 95.2, end: 100.9 }], duration: 5.7 };
    expect(sampleCaption(manual, 'Lão Trương')).toBe(
      'Đoạn mẫu bạn chọn: 6 giây, lấy từ câu lúc 1:35. Chỉ có lời của Lão Trương.',
    );
    expect(sampleCaption(null, 'A')).toBe('Chưa có đoạn mẫu giọng gốc của A.');
  });

  it('báo đoạn mẫu chưa rõ khi có câu low_confidence nằm trong mẫu', () => {
    const s = speaker('spk_0');
    const noisy = segment('seg_00012', 83.42, 86.1, {
      flags: { too_long: false, too_short: false, overlap: false, low_confidence: true, address_mismatch: false },
    });
    const clean = segment('seg_00030', 197.2, 200.6, {
      flags: { too_long: false, too_short: false, overlap: false, low_confidence: true, address_mismatch: false },
    });
    expect(noisySampleSegments(s.ref, [noisy, clean]).map((x) => x.id)).toEqual(['seg_00012']);
  });

  it('kiểm tra các câu chọn làm đoạn mẫu mới: 3 đến 15 giây, khác đoạn đang dùng', () => {
    const s = speaker('spk_0');
    expect(pickState([], s.ref)).toMatchObject({ ok: false, note: 'Chọn ít nhất một đoạn.' });
    expect(pickState([segment('seg_00001', 10, 12)], s.ref)).toMatchObject({ ok: false, tone: 'warning' });
    expect(pickState([segment('seg_00001', 10, 17), segment('seg_00002', 20, 29)], s.ref).ok).toBe(false);
    expect(
      pickState([segment('seg_00012', 83.42, 86.1), segment('seg_00016', 95.2, 100.9)], s.ref).note,
    ).toBe('Giống đoạn mẫu đang dùng.');
    const good = pickState([segment('seg_00021', 112.1, 118.3), segment('seg_00011', 79.8, 82.95)], s.ref);
    expect(good).toMatchObject({ ok: true, tone: 'success', note: 'Độ dài vừa đẹp.' });
    expect(good.summary).toBe('Đoạn mẫu mới: 2 đoạn · 9,4 giây');
    const overlap = pickState(
      [
        segment('seg_00017', 100.7, 104.95, {
          flags: { too_long: false, too_short: false, overlap: true, low_confidence: false, address_mismatch: false },
        }),
      ],
      s.ref,
    );
    expect(overlap.note).toBe('Đoạn lúc 1:40 có hai người nói cùng lúc, giọng người khác có thể lẫn vào.');
    expect(overlap.ok).toBe(true);
  });
});

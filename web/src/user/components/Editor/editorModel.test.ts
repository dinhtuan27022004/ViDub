import { describe, expect, it } from 'vitest';

import type { Job, Segment } from '@/api/types';

import {
  labelStep,
  blockPlacement,
  collectIssues,
  editorPhase,
  fitOf,
  flagView,
  isMissingVi,
  jumpNote,
  reviewReasons,
  reviewSummary,
  segmentAt,
  segmentNear,
  segmentFlagKeys,
  sourceLang,
  sourceLangLabel,
  speakerDirectory,
  speakerOf,
  speechRates,
  speechSeconds,
  timelineWindow,
  UNKNOWN_SPEAKER,
  viSyllables,
  type FlagContext,
  SPEAKER_CONFLICT_TIP,
} from './editorModel';

function seg(over: Partial<Segment> & Pick<Segment, 'id' | 'start' | 'end'>): Segment {
  return {
    idx: 1,
    duration: over.end - over.start,
    speaker: 'spk_0',
    addressee: 'spk_1',
    text: '你怎么现在才来？',
    words: [],
    vi: 'Sao giờ anh mới tới?',
    vi_max_chars: 46,
    vi_max_syllables: 11,
    vi_min_syllables: 8,
    asr_confidence: 0.87,
    flags: { too_long: false, too_short: true, overlap: false, low_confidence: false, address_mismatch: false },
    vi_edited: false,
    timing_edited: false,
    translation: { stale: false },
    version: 2,
    tts: null,
    ...over,
  };
}

const ctx = (over: Partial<FlagContext> = {}): FlagContext => ({
  vi: 'Sao giờ anh mới tới?',
  mode: 'review',
  checked: false,
  freshVoice: false,
  dirty: false,
  ...over,
});

function job(over: Partial<Job>): Job {
  return {
    id: 'job_7k2m9qxa',
    title: 'Phim mẫu 01',
    owner_id: 'usr_1',
    status: 'awaiting_review',
    current_stage: null,
    progress: 0.7,
    queue_position: null,
    cancel_requested: false,
    detected_lang: 'zh',
    detected_lang_prob: 0.98,
    run_no: 1,
    outputs_stale: false,
    pause_reason: null,
    has_video: true,
    is_sample: false,
    archived: false,
    options: {
      source_lang: 'auto',
      diarize: { enabled: true, min_speakers: null, max_speakers: null },
      translation: { adapter: 'qwen25_hf', max_chars_per_second: 17, glossary: [] },
      tts: { adapter: 'indextts2_vi', duration_mode: 2, default_voice: 'clone' },
      mix: { ducking_db: -12, max_atempo: 1.3, burn_subtitles: false },
    },
    input: { filename: 'a.mp4', size_bytes: 1, duration: 312.48 },
    counts: { segments: 142, speakers: 3 },
    address_matrix: null,
    stages: (['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'] as const).map((name, i) => ({
      name,
      status: i < 5 ? 'done' : 'pending',
      progress: i < 5 ? 1 : 0,
      started_at: null,
      finished_at: null,
      elapsed_sec: null,
      message: null,
      error: null,
    })),
    billing: { kind: 'dub', status: 'held', credits: 6, run_no: 1, hold_id: 'hld_1' },
    credits_spent: 0,
    error: null,
    thumbnail_url: null,
    created_at: '2026-10-07T10:35:02Z',
    started_at: null,
    finished_at: null,
    updated_at: '2026-10-07T10:35:02Z',
    ...over,
  };
}

describe('độ dài câu', () => {
  it('đếm âm tiết như máy chủ (số đọc thành chữ, dấu câu không tính) và nhận câu trống', () => {
    expect(viSyllables('Sao giờ này anh mới tới?')).toBe(6);
    expect(viSyllables('Có 19 người ở đó.')).toBe(6);
    expect(viSyllables(null)).toBe(0);
    expect(isMissingVi('   ')).toBe(true);
    expect(isMissingVi(null)).toBe(true);
    expect(isMissingVi('Được thôi.')).toBe(false);
  });

  it('Vừa khít trong khoảng, Hơi ngắn dưới mức nên có, Quá dài khi vượt tối đa', () => {
    const budget = { vi_min_syllables: 8, vi_max_syllables: 11 };
    expect(fitOf(9, budget)).toMatchObject({ level: 'fit', label: 'Vừa khít', over: false, short: false, text: '9 / 11 âm tiết' });
    expect(fitOf(8, budget)).toMatchObject({ level: 'fit', label: 'Vừa khít' });
    expect(fitOf(11, budget)).toMatchObject({ level: 'fit', label: 'Vừa khít' });
    expect(fitOf(5, budget)).toMatchObject({ level: 'short', label: 'Hơi ngắn', over: false, short: true, text: '5 / 11 âm tiết' });
    expect(fitOf(12, budget)).toMatchObject({ level: 'too_long', label: 'Quá dài', over: true, short: false });
    expect(fitOf(3, { vi_min_syllables: 5, vi_max_syllables: 2 }).over).toBe(true);
  });

  it('nhịp nói của hai ngôn ngữ tính trên thời gian nhân vật nói, bỏ khoảng lặng dài', () => {
    // Trailer: 9 âm tiết nói trong 2,18 giây rồi lặng tới hết khe 6,24 giây (ADR 0998).
    const spans = [
      [12.78, 13.16],
      [13.2, 13.32],
      [13.36, 13.68],
      [13.7, 13.92],
      [13.94, 14.12],
      [14.22, 14.32],
      [14.4, 14.96],
    ] as const;
    const seg = {
      start: 12.5,
      end: 18.74,
      text: 'Something we fought this day is done.',
      words: spans.map(([start, end]) => ({ w: 'x', start, end })),
    };
    expect(speechSeconds(seg)).toBeCloseTo(2.18, 2);
    const rates = speechRates(seg, 13);
    expect(rates?.source).toBeCloseTo(9 / 2.18, 2);
    expect(rates?.vi).toBeCloseTo(13 / 2.18, 2);
    // khoảng lặng từ 1 giây trở lên không tính; không có mốc từ thì là cả khe
    const gap = { start: 0, end: 5, words: [{ w: 'a', start: 0.5, end: 1 }, { w: 'b', start: 3, end: 3.5 }] };
    expect(speechSeconds(gap)).toBeCloseTo(1, 2);
    expect(speechSeconds({ start: 0, end: 2.68, words: [] })).toBe(2.68);
    expect(speechRates({ start: 1, end: 1, words: [], text: 'Hi' }, 2)).toBeNull();
  });
});

describe('nhãn của câu', () => {
  it('câu chưa có lời: Chưa có lời Việt kèm Dịch giúp tôi', () => {
    const s = seg({ id: 'seg_00013', start: 86.4, end: 88.95, vi: null });
    const keys = segmentFlagKeys(s, ctx({ vi: null }));
    expect(keys).toEqual(['missing']);
    expect(flagView('missing', s, ctx({ vi: null }))).toMatchObject({ label: 'Chưa có lời Việt', action: 'Dịch giúp tôi' });
  });

  it('đo lại theo bản nháp: gõ nhiều âm tiết hơn vi_max_syllables thì Quá dài, chỉ giọng vượt khe thì Hơi dài', () => {
    const s = seg({ id: 'seg_00031', start: 201.05, end: 204.7 });
    const long = 'Chuyện này mai bàn tiếp đi, hôm nay ai cũng mệt rồi.'; // 12 âm tiết > 11
    expect(segmentFlagKeys(s, ctx({ vi: long, dirty: true }))).toEqual(['too_long', 'edited']);
    expect(flagView('too_long', s, ctx({ vi: long })).label).toBe('Quá dài');
    expect(segmentFlagKeys(s, ctx({ vi: 'Chuyện này mai bàn tiếp đi nhé.', dirty: true }))).toEqual(['edited']);
    expect(flagView('too_long', s, ctx()).label).toBe('Hơi dài');
    // Cờ của máy chủ (giọng vượt khe) vẫn hiện khi không sửa.
    const serverLong = seg({ id: 'seg_1', start: 0, end: 1, flags: { ...s.flags, too_long: true } });
    expect(segmentFlagKeys(serverLong, ctx())).toContain('too_long');
    expect(segmentFlagKeys(serverLong, ctx({ dirty: true }))).not.toContain('too_long');
  });

  it('address_mismatch hiện Cần kiểm tra, bấm Đã kiểm tra xong thì mất', () => {
    const s = seg({ id: 'seg_2', start: 0, end: 2, flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: true } });
    expect(segmentFlagKeys(s, ctx())).toEqual(['check']);
    const view = flagView('check', s, ctx());
    expect(view.label).toBe('Cần kiểm tra');
    expect(view.tip).toContain('Xưng hô');
    expect(view.action2).toBe('Đã kiểm tra xong');
    expect(segmentFlagKeys(s, ctx({ checked: true }))).toEqual([]);
  });

  it('sau khi có video: Cần đọc lại giọng khi giọng cũ, Đã có giọng mới khi vừa tạo', () => {
    const tts = { status: 'done' as const, stale: true, audio_url: '/x', duration: 2, target_duration: 2, duration_mode: 2, speed: 1 };
    const s = seg({ id: 'seg_3', start: 0, end: 2, tts, vi_edited: true });
    expect(segmentFlagKeys(s, ctx({ mode: 'after' }))).toEqual(['needs_voice']);
    const fresh = seg({ id: 'seg_3', start: 0, end: 2, tts: { ...tts, stale: false } });
    expect(segmentFlagKeys(fresh, ctx({ mode: 'after', freshVoice: true }))).toEqual(['new_voice']);
    // Ở bước duyệt, câu đã sửa có nhãn Đã sửa.
    expect(segmentFlagKeys(s, ctx())).toEqual(['edited']);
  });

  it('hai người nói cùng lúc', () => {
    const s = seg({ id: 'seg_4', start: 0, end: 2, flags: { too_long: false, too_short: false, overlap: true, low_confidence: false, address_mismatch: false } });
    expect(flagView('overlap', s, ctx()).label).toBe('Hai người nói cùng lúc');
  });

  it('máy nghe lại thấy giọng đọc chưa khớp lời (ADR 1014)', () => {
    const s = seg({
      id: 'seg_5',
      start: 0,
      end: 2,
      flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false, voice_mismatch: true },
      tts: {
        status: 'done',
        stale: false,
        audio_url: null,
        duration: 1.2,
        target_duration: 1.3,
        duration_mode: 2,
        speed: 1,
        verify: { ok: false, cer: 0.5, asr_text: 'giao tụ', attempts: 3 },
      },
    });
    expect(segmentFlagKeys(s, ctx())).toEqual(['voice']);
    const view = flagView('voice', s, ctx());
    expect(view.label).toBe('Giọng đọc chưa khớp lời');
    expect(view.tip).toContain('nghe thành “giao tụ”');
    expect(reviewReasons(s)).toEqual(['voice']);
  });

  it('người nói chưa chắc: lý do của máy làm lời nhắc, bấm Đã kiểm tra xong thì mất (ADR 1017)', () => {
    const flags = { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false, speaker_conflict: true };
    const s = seg({ id: 'seg_8', start: 0, end: 2, flags, speaker_source: 'acoustic', speaker_reason: 'Câu đáp lời Lão Trương' });
    expect(segmentFlagKeys(s, ctx())).toEqual(['speaker']);
    const view = flagView('speaker', s, ctx());
    expect(view.label).toBe('Người nói chưa chắc');
    expect(view.tone).toBe('warning');
    expect(view.tip).toContain('Câu đáp lời Lão Trương');
    expect(view.action2).toBe('Đã kiểm tra xong');
    expect(segmentFlagKeys(s, ctx({ checked: true }))).toEqual([]);
    expect(reviewReasons(s)).toEqual(['speaker']);
    expect(reviewSummary([s])).toMatchObject({ total: 1, speaker: 1 });
    // Không có lý do: lời nhắc chung.
    expect(flagView('speaker', { ...s, speaker_reason: null }, ctx()).tip).toContain('chọn đúng người nói');
    // Máy nhắc nhân vật bằng {spk_n}: thay bằng tên đang hiện; nhãn P1 của job cũ hoặc nhân vật không còn: lời nhắc chung.
    const speakers = new Map([['spk_0', { name: 'Lão Trương' }]]);
    const ref = { ...s, speaker_reason: 'Giọng nam, không phải {spk_0} (nữ).' };
    expect(flagView('speaker', ref, ctx({ speakers })).tip).toBe('Máy chưa chắc ai nói câu này: Giọng nam, không phải Lão Trương (nữ).');
    expect(flagView('speaker', { ...s, speaker_reason: 'Giọng nam, không phải P1 (nữ).' }, ctx({ speakers })).tip).toBe(SPEAKER_CONFLICT_TIP);
    expect(flagView('speaker', { ...s, speaker_reason: 'Đáp lời {spk_9}' }, ctx({ speakers })).tip).toBe(SPEAKER_CONFLICT_TIP);
    // Câu giữ tiếng gốc không cần duyệt người nói.
    expect(reviewReasons({ ...s, keep_original: true })).toEqual([]);
  });

  it('máy soát bản dịch: đã sửa thì cho dùng lại bản trước, chỉ gợi ý thì cho dùng gợi ý (ADR 1012)', () => {
    const fixed = seg({
      id: 'seg_6',
      start: 0,
      end: 2,
      flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false },
      translation: {
        stale: false,
        reviewed: true,
        review: { category: 'meaning', applied: true, previous_vi: 'Bản cũ', suggested_vi: null, reject_reason: null, note: null },
      },
    });
    expect(segmentFlagKeys(fixed, ctx())).toEqual(['machine_fixed']);
    expect(flagView('machine_fixed', fixed, ctx()).tip).toContain('sai nghĩa');
    expect(reviewReasons(fixed)).toEqual([]);
    const hint = seg({
      id: 'seg_7',
      start: 0,
      end: 2,
      flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false },
      translation: {
        stale: false,
        reviewed: true,
        review: { category: 'address', applied: false, previous_vi: null, suggested_vi: 'Bản gợi ý', reject_reason: 'too_long', note: null },
      },
    });
    expect(segmentFlagKeys(hint, ctx())).toEqual(['machine_suggests']);
    expect(flagView('machine_suggests', hint, ctx()).action).toBe('Dùng gợi ý');
    expect(reviewReasons(hint)).toEqual(['suggestion']);
    expect(segmentFlagKeys({ ...hint, vi_edited: true }, ctx())).not.toContain('machine_suggests');
    expect(reviewSummary([fixed, hint])).toMatchObject({ total: 1, suggestion: 1 });
  });
});

describe('thời gian', () => {
  const list = [
    seg({ id: 'a', start: 83.42, end: 86.1 }),
    seg({ id: 'b', start: 86.4, end: 88.95 }),
    seg({ id: 'c', start: 88.5, end: 92.1 }),
  ];

  it('câu đang nói tại t, câu chồng nhau lấy câu bắt đầu sau', () => {
    expect(segmentAt(list, 83.42)?.id).toBe('a');
    expect(segmentAt(list, 86.2)).toBeNull();
    expect(segmentAt(list, 86.4)?.id).toBe('b');
    expect(segmentAt(list, 88.7)?.id).toBe('c');
    expect(segmentAt(list, 100)).toBeNull();
    expect(segmentAt([], 1)).toBeNull();
  });

  it('cửa sổ dòng thời gian 30 giây, video ngắn thì cả video', () => {
    expect(timelineWindow(83.42, 312.48)).toEqual({ from: 60, to: 90 });
    expect(timelineWindow(311, 312.48)).toEqual({ from: 282.48, to: 312.48 });
    expect(timelineWindow(5, 12)).toEqual({ from: 0, to: 12 });
  });

  it('vị trí khối trong cửa sổ', () => {
    expect(blockPlacement({ start: 75, end: 78 }, { from: 60, to: 90 })).toEqual({ left: 50, width: 10 });
    expect(blockPlacement({ start: 95, end: 98 }, { from: 60, to: 90 })).toBeNull();
    expect(blockPlacement({ start: 55, end: 63 }, { from: 60, to: 90 })).toEqual({ left: 0, width: 10 });
  });
});

describe('nhân vật và ngôn ngữ', () => {
  it('tên theo danh sách, màu theo thứ tự, câu không rõ nhân vật', () => {
    const dir = speakerDirectory([
      { id: 'spk_0', name: 'Lão Trương', label: 'Nhân vật 1' },
      { id: 'spk_1', name: ' ', label: 'Nhân vật 2' },
    ]);
    expect(speakerOf(dir, 'spk_0')).toEqual({ id: 'spk_0', name: 'Lão Trương', palette: 0 });
    expect(speakerOf(dir, 'spk_1').name).toBe('Nhân vật 2');
    expect(speakerOf(dir, null)).toBe(UNKNOWN_SPEAKER);
  });

  it('ngôn ngữ gốc', () => {
    expect(sourceLang(job({}))).toBe('zh');
    expect(sourceLang(job({ detected_lang: null, options: { ...job({}).options, source_lang: 'en' } }))).toBe('en');
    expect(sourceLangLabel('zh')).toBe('Tiếng Trung');
    expect(sourceLangLabel('en')).toBe('Tiếng Anh');
  });
});

describe('trạng thái trang', () => {
  it('theo trạng thái job', () => {
    expect(editorPhase(job({ status: 'awaiting_review' }))).toBe('review');
    expect(editorPhase(job({ status: 'completed' }))).toBe('after');
    expect(editorPhase(job({ status: 'awaiting_speakers' }))).toBe('preparing');
    expect(editorPhase(job({ status: 'running', current_stage: 'translate' }))).toBe('preparing');
    expect(editorPhase(job({ status: 'running', current_stage: 'tts' }))).toBe('dubbing');
    // Lồng tiếng lần đầu (ADR 1010): xem được, chưa sửa được.
    expect(editorPhase(job({ status: 'queued', current_stage: null }))).toBe('dubbing');
    expect(

      editorPhase(
        job({ status: 'queued', current_stage: null, billing: { kind: 'rerender', status: 'free', credits: 0, run_no: 2, hold_id: null } }),
      ),
    ).toBe('rerendering');
    expect(editorPhase(job({ status: 'failed' }))).toBe('stopped');
    const early = job({ status: 'failed' });
    early.stages = early.stages.map((s) => (s.name === 'translate' ? { ...s, status: 'failed' } : s));
    expect(editorPhase(early)).toBe('preparing');
  });
});

describe('câu cần xử lý', () => {
  it('gom câu thiếu lời và câu quá dài theo lời đang hiện', () => {
    const a = seg({ id: 'a', start: 0, end: 1, vi: null });
    const b = seg({ id: 'b', start: 1, end: 2, vi: 'Có 2024 người đang chờ anh ở ngoài.' }); // 14 âm tiết
    const c = seg({ id: 'c', start: 2, end: 3 });
    const { missing, tooLong } = collectIssues([a, b, c], (s) => (s.id === 'c' ? '' : s.vi));
    expect(missing.map((i) => i.segment.id)).toEqual(['a', 'c']);
    expect(tooLong.map((i) => i.segment.id)).toEqual(['b']);
    expect(jumpNote(missing[0]!)).toBe('chưa có lời');
    expect(jumpNote(tooLong[0]!)).toBe('14 / 11 âm tiết');
  });
});

describe('labelStep', () => {
  it('giữ nhãn mỗi 5 giây khi thước rộng, giãn ra khi thước hẹp (điện thoại)', () => {
    expect(labelStep(30, 1100)).toBe(5);
    expect(labelStep(30, 210)).toBe(10);
    expect(labelStep(30, 100)).toBe(15);
    expect(labelStep(0, 300)).toBe(5);
  });
});

describe('segmentNear', () => {
  const segs = [
    { start: 1, end: 3 },
    { start: 4, end: 6 },
    { start: 10, end: 12 },
  ];
  it('câu đang nói tại thời điểm bấm', () => {
    expect(segmentNear(segs, 5)).toBe(segs[1]);
  });
  it('bấm vào khoảng lặng thì lấy câu gần hơn', () => {
    expect(segmentNear(segs, 3.2)).toBe(segs[0]);
    expect(segmentNear(segs, 9)).toBe(segs[2]);
    expect(segmentNear(segs, 0)).toBe(segs[0]);
    expect(segmentNear(segs, 20)).toBe(segs[2]);
  });
  it('danh sách rỗng thì null', () => {
    expect(segmentNear([], 2)).toBeNull();
  });
});

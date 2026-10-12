import { describe, expect, it } from 'vitest';

import type { Job, Segment } from '@/api/types';

import {
  blockPlacement,
  collectIssues,
  editorPhase,
  fitOf,
  flagView,
  isMissingVi,
  jumpNote,
  segmentAt,
  segmentFlagKeys,
  sourceLang,
  sourceLangLabel,
  speakerDirectory,
  speakerOf,
  timelineWindow,
  UNKNOWN_SPEAKER,
  viLength,
  type FlagContext,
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
    asr_confidence: 0.87,
    flags: { too_long: false, overlap: false, low_confidence: false, address_mismatch: false },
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
  it('đếm ký tự theo điểm mã và nhận câu trống', () => {
    expect(viLength('Sao giờ này anh mới tới?')).toBe(24);
    expect(viLength(null)).toBe(0);
    expect(isMissingVi('   ')).toBe(true);
    expect(isMissingVi(null)).toBe(true);
    expect(isMissingVi('Được thôi.')).toBe(false);
  });

  it('Vừa khít, Hơi dài tới 120%, Quá dài', () => {
    expect(fitOf(24, 46)).toMatchObject({ level: 'fit', label: 'Vừa khít', over: false, text: '24 / 46 ký tự' });
    expect(fitOf(52, 46)).toMatchObject({ level: 'long', label: 'Hơi dài', over: true });
    expect(fitOf(60, 46)).toMatchObject({ level: 'too_long', label: 'Quá dài', over: true });
    expect(fitOf(3, 0).over).toBe(true);
  });
});

describe('nhãn của câu', () => {
  it('câu chưa có lời: Chưa có lời Việt kèm Dịch giúp tôi', () => {
    const s = seg({ id: 'seg_00013', start: 86.4, end: 88.95, vi: null });
    const keys = segmentFlagKeys(s, ctx({ vi: null }));
    expect(keys).toEqual(['missing']);
    expect(flagView('missing', s, ctx({ vi: null }))).toMatchObject({ label: 'Chưa có lời Việt', action: 'Dịch giúp tôi' });
  });

  it('đo lại theo bản nháp: gõ dài hơn vi_max_chars thì Hơi dài, quá 120% thì Quá dài', () => {
    const s = seg({ id: 'seg_00031', start: 201.05, end: 204.7 });
    const long = 'Chuyện này mai bàn tiếp đi, hôm nay ai cũng mệt rồi.'; // 52 ký tự
    expect(segmentFlagKeys(s, ctx({ vi: long, dirty: true }))).toEqual(['too_long', 'edited']);
    expect(flagView('too_long', s, ctx({ vi: long })).label).toBe('Hơi dài');
    expect(flagView('too_long', s, ctx({ vi: long + long })).label).toBe('Quá dài');
    // Cờ của máy chủ (giọng vượt khe) vẫn hiện khi không sửa.
    const serverLong = seg({ id: 'seg_1', start: 0, end: 1, flags: { ...s.flags, too_long: true } });
    expect(segmentFlagKeys(serverLong, ctx())).toContain('too_long');
    expect(segmentFlagKeys(serverLong, ctx({ dirty: true }))).not.toContain('too_long');
  });

  it('address_mismatch hiện Cần kiểm tra, bấm Đã kiểm tra xong thì mất', () => {
    const s = seg({ id: 'seg_2', start: 0, end: 2, flags: { too_long: false, overlap: false, low_confidence: false, address_mismatch: true } });
    expect(segmentFlagKeys(s, ctx())).toEqual(['check']);
    const view = flagView('check', s, ctx());
    expect(view.label).toBe('Cần kiểm tra');
    expect(view.tip).toContain('xưng hô');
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
    const s = seg({ id: 'seg_4', start: 0, end: 2, flags: { too_long: false, overlap: true, low_confidence: false, address_mismatch: false } });
    expect(flagView('overlap', s, ctx()).label).toBe('Hai người nói cùng lúc');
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
    const b = seg({ id: 'b', start: 1, end: 2, vi: 'x'.repeat(50) });
    const c = seg({ id: 'c', start: 2, end: 3 });
    const { missing, tooLong } = collectIssues([a, b, c], (s) => (s.id === 'c' ? '' : s.vi));
    expect(missing.map((i) => i.segment.id)).toEqual(['a', 'c']);
    expect(tooLong.map((i) => i.segment.id)).toEqual(['b']);
    expect(jumpNote(missing[0]!)).toBe('chưa có lời');
    expect(jumpNote(tooLong[0]!)).toBe('50 / 46 ký tự');
  });
});

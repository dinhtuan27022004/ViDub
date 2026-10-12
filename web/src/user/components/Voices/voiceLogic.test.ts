import { describe, expect, it } from 'vitest';

import type { Capabilities, Voice } from '@/api/voices';

import {
  buildConsentNote,
  checkSampleFile,
  CONSENT_SENTENCE,
  librarySummary,
  matchesVoice,
  pageOf,
  previewCheck,
  readerAdapter,
  readerDef,
  readerNeedsRefText,
  readerOptions,
  sampleNote,
  sortVoices,
  uploadDoneText,
  uploadReadiness,
  voiceMeta,
  voiceSourceLine,
  waveformBars,
} from './voiceLogic';

function voice(patch: Partial<Voice>): Voice {
  return {
    id: 'voice_3h8d1x7k',
    is_builtin: true,
    name: 'Nữ miền Bắc trầm',
    gender: 'female',
    duration: 9.4,
    ref_text: 'Xin chào',
    source: { type: 'upload' },
    consent_note: 'Đã đồng ý',
    created_at: '2026-09-28T03:00:00Z',
    ...patch,
  };
}

const CAPS = {
  source_langs: ['auto', 'en', 'zh'],
  tts: { engine: 'indextts2_vi', duration_modes: [1, 2], duration_factor_range: [0.5, 2] },
  adapters: {
    tts: [
      { name: 'indextts2_vi', default: true, clone: true, needs_ref_text: false, duration_modes: [1, 2], duration_factor_range: [0.5, 2], languages: ['vi'], available: true },
      { name: 'f5tts_vi', default: false, clone: true, needs_ref_text: true, duration_modes: [1, 2], duration_factor_range: [0.5, 2], languages: ['vi'], available: true },
      { name: 'mms_tts_vie', default: false, clone: false, needs_ref_text: false, duration_modes: [1], duration_factor_range: [0.8, 1.25], languages: ['vi'], available: false },
    ],
    translate: [],
  },
  billing: { credits_per_minute: 1, signup_bonus: 10, rounding: 'ceil_minute', extra_version: 'same_as_new', rerun_edited: 'free', credit_expiry: 'none' },
  diarize: true,
  limits: { max_upload_mb: 500, max_media_duration: 600, max_active_jobs: 5, max_active_jobs_per_user: 2, voice_sample_seconds: [5, 15], preview_max_chars: 200 },
} as unknown as Capabilities;

describe('nhãn giọng', () => {
  it('ghi loại giọng và độ dài mẫu', () => {
    expect(voiceMeta(voice({}))).toBe('Giọng nữ · đoạn mẫu 9 giây');
    expect(voiceMeta(voice({ gender: null, duration: 8.38 }))).toBe('Chưa ghi loại giọng · đoạn mẫu 8 giây');
  });

  it('ghi nguồn theo loại giọng', () => {
    expect(voiceSourceLine(voice({}))).toBe('Nhóm thu âm · thêm ngày 28/09/2026');
    expect(
      voiceSourceLine(voice({ is_builtin: false, source: { type: 'speaker', job_id: 'job_7k2m9qxa', speaker_id: 'spk_0' } })),
    ).toBe('Lưu từ trang Thông tin nhân vật · ngày 28/09/2026');
    expect(voiceSourceLine(voice({ is_builtin: false }))).toBe('Bạn tải lên · ngày 28/09/2026');
  });

  it('tóm tắt thư viện', () => {
    expect(librarySummary(3, 1)).toBe('4 giọng: 3 giọng có sẵn và 1 giọng của bạn.');
    expect(librarySummary(3, 0)).toBe('3 giọng có sẵn. Bạn chưa có giọng riêng.');
  });
});

describe('lọc và sắp xếp', () => {
  it('tìm không dấu và lọc theo loại giọng', () => {
    const v = voice({ name: 'Lão Trương', gender: 'male' });
    expect(matchesVoice(v, { q: 'lao truong', gender: 'all' })).toBe(true);
    expect(matchesVoice(v, { q: '', gender: 'female' })).toBe(false);
    expect(matchesVoice(v, { q: 'nu', gender: 'all' })).toBe(false);
  });

  it('sắp xếp theo ngày, tên, độ dài', () => {
    const a = voice({ id: 'a', name: 'Bình', duration: 5, created_at: '2026-10-01T00:00:00Z' });
    const b = voice({ id: 'b', name: 'An', duration: 12, created_at: '2026-10-03T00:00:00Z' });
    expect(sortVoices([a, b], 'new').map((v) => v.id)).toEqual(['b', 'a']);
    expect(sortVoices([a, b], 'name').map((v) => v.id)).toEqual(['b', 'a']);
    expect(sortVoices([b, a], 'dur').map((v) => v.id)).toEqual(['b', 'a']);
  });

  it('chia trang và ghi khoảng', () => {
    const list = Array.from({ length: 8 }, (_, i) => i);
    const p = pageOf(list, 2, 6);
    expect(p.items).toEqual([6, 7]);
    expect(p.pageCount).toBe(2);
    expect(p.range).toBe('Giọng 7 đến 8 trong 8 giọng');
    expect(pageOf(list, 9, 6).page).toBe(2);
    expect(pageOf([], 1).range).toBe('');
  });

  it('hình sóng cố định theo id, cao 4–28 px', () => {
    const bars = waveformBars('voice_3h8d1x7k');
    expect(bars).toHaveLength(36);
    expect(bars).toEqual(waveformBars('voice_3h8d1x7k'));
    expect(Math.min(...bars)).toBeGreaterThanOrEqual(4);
    expect(Math.max(...bars)).toBeLessThanOrEqual(28);
  });
});

describe('file mẫu', () => {
  it('nhận file đúng định dạng và độ dài', () => {
    expect(checkSampleFile({ name: 'giong_minh.wav', size: 2_100_000 }, 12.4)).toBeNull();
    expect(checkSampleFile({ name: 'giong.M4A', size: 100 }, null)).toBeNull();
  });

  it('báo file quá ngắn, quá dài, sai định dạng, quá lớn', () => {
    expect(checkSampleFile({ name: 'ghi_am_ngan.mp3', size: 400_000 }, 2.1)?.title).toBe('Đoạn ghi âm quá ngắn');
    expect(checkSampleFile({ name: 'ghi_am_ngan.mp3', size: 400_000 }, 2.1)?.text).toContain('chỉ dài 2 giây');
    expect(checkSampleFile({ name: 'dai.wav', size: 400_000 }, 20)?.title).toBe('Đoạn ghi âm quá dài');
    expect(checkSampleFile({ name: 'video.mp4', size: 400 }, 8)?.title).toBe('Chưa đọc được file này');
    expect(checkSampleFile({ name: 'lon.wav', size: 11 * 1024 * 1024 }, 8)?.title).toBe('File lớn hơn 10 MB');
  });

  it('ghi chú cắt còn 10 giây khi không có lời của đoạn mẫu', () => {
    expect(sampleNote(12.4, false)).toBe('Đoạn dài 0:12. Hệ thống tự bỏ khoảng lặng và giữ 10 giây đầu.');
    expect(sampleNote(12.4, true)).toBe('Độ dài vừa đẹp.');
    expect(sampleNote(8, false)).toBe('Độ dài vừa đẹp.');
  });

  it('ghép câu xác nhận với ghi chú', () => {
    expect(buildConsentNote('  ')).toBe(CONSENT_SENTENCE);
    expect(buildConsentNote('Anh Minh đồng ý')).toBe(`${CONSENT_SENTENCE} Ghi chú: Anh Minh đồng ý`);
  });

  it('lý do nút Lưu giọng bị khoá', () => {
    expect(uploadReadiness({ hasFile: false, fileProblem: false, name: '', consent: false, busy: false }).reason).toBe(
      'Để lưu giọng, bạn cần chọn đoạn ghi âm, đặt tên giọng và đánh dấu ô xác nhận quyền dùng giọng.',
    );
    expect(uploadReadiness({ hasFile: true, fileProblem: false, name: 'A', consent: false, busy: false }).reason).toBe(
      'Để lưu giọng, bạn cần đánh dấu ô xác nhận quyền dùng giọng.',
    );
    const bad = uploadReadiness({ hasFile: true, fileProblem: true, name: 'A', consent: true, busy: false });
    expect(bad.can).toBe(false);
    expect(bad.isError).toBe(true);
    expect(uploadReadiness({ hasFile: true, fileProblem: false, name: 'A', consent: true, busy: false }).can).toBe(true);
  });

  it('câu báo sau khi lưu', () => {
    expect(uploadDoneText(12.4, 10)).toBe(
      'Giọng đã có trong mục Giọng của bạn. Đoạn ghi âm dài 0:12, hệ thống giữ 10 giây đầu sau khi bỏ khoảng lặng.',
    );
    expect(uploadDoneText(8, 7.9)).toBe('Giọng đã có trong mục Giọng của bạn. Đoạn ghi âm dài 0:08, giữ nguyên.');
  });
});

describe('nghe thử', () => {
  it('chọn adapter theo cách đọc', () => {
    expect(readerAdapter(readerDef('giu_giong'), CAPS)?.name).toBe('indextts2_vi');
    expect(readerAdapter(readerDef('giu_giong_nhanh'), CAPS)?.name).toBe('f5tts_vi');
    expect(readerNeedsRefText(readerDef('giu_giong_nhanh'), CAPS)).toBe(true);
  });

  it('khoá cách đọc chưa có hoặc tạm chưa chạy', () => {
    const opts = readerOptions(CAPS);
    expect(opts.find((o) => o.key === 'giu_giong')?.disabled).toBe(false);
    expect(opts.find((o) => o.key === 'giong_chuan')).toEqual({
      key: 'giong_chuan',
      label: 'Giọng đọc chuẩn (tạm chưa dùng được)',
      disabled: true,
    });
    expect(opts.find((o) => o.key === 'giong_moi')?.label).toBe('Giọng mới của nhóm (sắp có)');
    expect(readerOptions(undefined).filter((o) => !o.disabled).map((o) => o.key)).toEqual(['giu_giong']);
  });

  it('kiểm tra câu trước khi nghe thử', () => {
    const base = { hasVoice: true, text: 'Sao giờ anh mới tới?', maxChars: 200, needsRefText: false, voiceHasRefText: true, busy: false };
    expect(previewCheck(base).can).toBe(true);
    expect(previewCheck({ ...base, text: '  ' }).reason).toBe('Bạn gõ một câu tiếng Việt để nghe thử nhé.');
    const long = previewCheck({ ...base, text: 'a'.repeat(201) });
    expect(long.tooLong).toBe(true);
    expect(long.reason).toBe('Câu dài 201 ký tự, tối đa 200. Bạn rút gọn bớt nhé.');
    expect(previewCheck({ ...base, needsRefText: true, voiceHasRefText: false }).needsFix).toBe(true);
    expect(previewCheck({ ...base, busy: true }).reason).toBe('Đang đọc câu trước, bạn đợi một chút nhé.');
    expect(previewCheck({ ...base, hasVoice: false }).reason).toBe('Chưa có giọng nào để nghe thử.');
  });
});

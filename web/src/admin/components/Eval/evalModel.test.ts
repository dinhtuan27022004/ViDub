import { describe, expect, it } from 'vitest';

import { normalizeResponseCode, type MosSet, type MosSystemResult } from '@/api/adminEval';

import {
  bestSystem,
  clipsPerVoice,
  defaultSet,
  inviteText,
  quickSummary,
  scaleWord,
  sortResults,
  surveyDescription,
  surveyNote,
  surveyUrl,
  voiceInfo,
} from './evalModel';

function sys(system: string, nat: [number, number] | null, sim: [number, number] | null, sync: [number, number] | null): MosSystemResult {
  const s = (v: [number, number] | null) => (v ? { mean: v[0], ci95: v[1] } : null);
  return { system, n: 70, naturalness: s(nat), similarity: s(sim), sync: s(sync) };
}

const RESULTS: MosSystemResult[] = [
  sys('human_ref', [4.52, 0.14], null, null),
  sys('indextts2_vi_m2', [3.61, 0.19], [3.48, 0.21], [3.72, 0.24]),
  sys('indextts25_vi_m2', [3.84, 0.18], [3.66, 0.2], [3.79, 0.23]),
  sys('indextts25_vi_m3', [3.79, 0.19], [3.63, 0.21], [3.95, 0.22]),
  sys('f5tts_vi_m2', [3.52, 0.2], [3.41, 0.22], [3.88, 0.23]),
  sys('mms_tts_vie_m1', [2.86, 0.21], [1.62, 0.17], null),
];

const MAIN: MosSet = {
  id: 'set_4m8q2x7c',
  name: 'Bộ chính v1',
  status: 'open',
  main: true,
  systems: RESULTS.map((r) => r.system),
  sentences: 30,
  items: 180,
  items_per_session: 30,
  raters: 14,
  ratings: 420,
  min_raters: 20,
  target_raters: 24,
  link: '/eval/set_4m8q2x7c',
  created_at: '2026-10-02T03:00:00Z',
  closed_at: null,
};

const TRIAL: MosSet = {
  ...MAIN,
  id: 'set_9d2k5p1w',
  name: 'Bộ thử nghiệm',
  status: 'closed',
  main: false,
  systems: ['indextts2_vi_m2', 'f5tts_vi_m2', 'mms_tts_vie_m1'],
  sentences: 10,
  items: 30,
  items_per_session: 10,
  raters: 3,
  ratings: 30,
  min_raters: null,
  target_raters: null,
  link: '/eval/set_9d2k5p1w',
  created_at: '2026-09-28T03:00:00Z',
  closed_at: '2026-10-01T10:00:00Z',
};

describe('tên giọng', () => {
  it('đổi khoá <adapter>_m<mức> thành tên dễ hiểu', () => {
    expect(voiceInfo('human_ref')).toMatchObject({ name: 'Giọng người thật (bản tham chiếu)', ref: true, badges: ['ref'] });
    expect(voiceInfo('indextts2_vi_m2').name).toBe('Giữ giọng nhân vật');
    expect(voiceInfo('indextts25_vi_m3').name).toBe('Giọng mới của nhóm · khớp chính xác');
    expect(voiceInfo('indextts25_vi_m1').name).toBe('Giọng mới của nhóm · co giãn tốc độ');
    expect(voiceInfo('mms_tts_vie_m1')).toMatchObject({ name: 'Giọng đọc chuẩn', badges: ['live', 'low'] });
    expect(voiceInfo('la_m2').name).toBe('Giọng la_m2');
  });
});

describe('kết quả', () => {
  it('thang chấm bằng lời', () => {
    expect(scaleWord(3.48)).toBe('Tạm được');
    expect(scaleWord(3.52)).toBe('Tốt');
    expect(scaleWord(4.52)).toBe('Rất tốt');
    expect(scaleWord(0.2)).toBe('Rất kém');
  });

  it('cao nhất không tính bản người thật', () => {
    expect(bestSystem(RESULTS, 'naturalness')).toBe('indextts25_vi_m2');
    expect(bestSystem(RESULTS, 'sync')).toBe('indextts25_vi_m3');
    expect(bestSystem(RESULTS.slice(0, 1), 'naturalness')).toBeNull();
  });

  it('sắp theo điểm, ô null xuống cuối', () => {
    expect(sortResults(RESULTS, 'sync', 'score').map((r) => r.system)).toEqual([
      'indextts25_vi_m3',
      'f5tts_vi_m2',
      'indextts25_vi_m2',
      'indextts2_vi_m2',
      'human_ref',
      'mms_tts_vie_m1',
    ]);
    expect(sortResults(RESULTS, 'sync', 'order')).toEqual(RESULTS);
  });

  it('Đọc nhanh: CI chồng nhau thì chưa đủ chắc', () => {
    const lines = quickSummary(RESULTS);
    expect(lines.map((l) => l.criterion)).toEqual(['Độ tự nhiên', 'Giống giọng gốc', 'Khớp thời gian']);
    expect(lines[0]?.text).toBe(
      '“Giọng mới của nhóm” cao nhất (3,84), tiếp theo là “Giọng mới của nhóm · khớp chính xác” (3,79). Hai giọng chênh nhau ít, chưa đủ chắc để nói giọng nào hơn.',
    );
    const clear = quickSummary([sys('indextts2_vi_m2', [4.5, 0.1], null, null), sys('mms_tts_vie_m1', [2.0, 0.1], null, null)]);
    expect(clear[0]?.text.endsWith('Cách biệt đủ rõ để nói giọng đầu hơn.')).toBe(true);
  });
});

describe('khảo sát', () => {
  it('mô tả, ghi chú và bộ chọn sẵn', () => {
    expect(clipsPerVoice(MAIN)).toBe(5);
    expect(surveyDescription(MAIN)).toBe(
      '30 câu thoại, mỗi câu có 6 giọng đọc. Mỗi người nghe 30 đoạn theo thứ tự xáo trộn riêng, mỗi câu một lần và mỗi giọng 5 đoạn. Tạo ngày 02/10/2026.',
    );
    expect(surveyNote(MAIN)).toBe('Cần thêm 6 người để đủ mức tối thiểu 20 người.');
    expect(surveyNote(TRIAL)).toBe('Dùng để thử trang khảo sát, không đưa vào báo cáo.');
    expect(defaultSet([TRIAL, MAIN])?.id).toBe(MAIN.id);
    expect(defaultSet([TRIAL])?.id).toBe(TRIAL.id);
    expect(defaultSet([])).toBeNull();
  });

  it('link đầy đủ và lời mời', () => {
    const link = surveyUrl(MAIN, 'https://longtieng.example');
    expect(link).toBe('https://longtieng.example/eval/set_4m8q2x7c');
    expect(inviteText(MAIN, link)).toContain('nghe 30 đoạn ngắn');
    expect(inviteText(MAIN, link)).toContain('mất khoảng 15 phút');
    expect(inviteText(MAIN, link).endsWith(`Link khảo sát: ${link}`)).toBe(true);
  });

  it('chuẩn hoá mã lượt trả lời', () => {
    expect(normalizeResponseCode('5q8w2e3r')).toBe('5Q8W-2E3R');
    expect(normalizeResponseCode(' 5Q8W-2E3R ')).toBe('5Q8W-2E3R');
    expect(normalizeResponseCode('5Q8W-2E3')).toBeNull();
    expect(normalizeResponseCode('5Q8W_2E3R')).toBeNull();
  });
});

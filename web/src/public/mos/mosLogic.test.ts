import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import type { MosCriterion, MosItem } from '@/api/mos';

import {
  firstUnratedIndex,
  friendlyCode,
  hasAnyScore,
  joinVi,
  minutesLeft,
  missingQuestions,
  QUESTIONS,
  questionsFor,
  questionsForItem,
  ratedCount,
  readStoredSession,
  storageKey,
  toneSide,
  toRating,
  writeStoredSession,
} from './mosLogic';

const ITEM_VIDEO: MosItem = {
  item_id: 'mi_q7w2k9ze',
  audio_url: '/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r',
  reference_url: '/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=reference',
  video_url: '/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=video',
  text_vi: 'Sao giờ anh mới tới?',
};
const ITEM_AUDIO: MosItem = { ...ITEM_VIDEO, item_id: 'mi_3v8n1c6x', video_url: null, text_vi: 'Đường kẹt xe quá, xin lỗi nhé.' };

describe('câu hỏi', () => {
  it('lấy câu chữ của máy chủ, giữ thứ tự', () => {
    const criteria: MosCriterion[] = [
      { key: 'sync', label: 'Khớp không?', min: 1, max: 5, only_with_video: true },
      { key: 'naturalness', label: 'Tự nhiên không?', min: 1, max: 5 },
    ];
    expect(questionsFor(criteria).map((q) => [q.key, q.question])).toEqual([
      ['naturalness', 'Tự nhiên không?'],
      ['sync', 'Khớp không?'],
    ]);
    expect(questionsFor(undefined)).toHaveLength(3);
  });

  it('bỏ câu khớp khẩu hình ở bài không có đoạn phim', () => {
    expect(questionsForItem(QUESTIONS, ITEM_VIDEO)).toHaveLength(3);
    expect(questionsForItem(QUESTIONS, ITEM_AUDIO).map((q) => q.key)).toEqual(['naturalness', 'similarity']);
  });

  it('câu hỏi còn thiếu', () => {
    const qs = questionsForItem(QUESTIONS, ITEM_VIDEO);
    expect(missingQuestions(qs, undefined)).toEqual([1, 2, 3]);
    expect(missingQuestions(qs, { naturalness: 4, sync: 2 })).toEqual([2]);
    expect(hasAnyScore({ comment: 'x' })).toBe(false);
    expect(hasAnyScore({ similarity: 3 })).toBe(true);
  });
});

describe('dòng điểm gửi máy chủ', () => {
  it('sync null ở bài không có đoạn phim, nhận xét rỗng là null', () => {
    expect(toRating(ITEM_AUDIO, { naturalness: 3, similarity: 3, sync: 5, comment: '  ' })).toEqual({
      item_id: 'mi_3v8n1c6x',
      naturalness: 3,
      similarity: 3,
      sync: null,
      comment: null,
    });
    expect(toRating(ITEM_VIDEO, { naturalness: 4, similarity: 3, sync: 4, comment: ' Cuối câu hơi nhanh ' })).toEqual({
      item_id: 'mi_q7w2k9ze',
      naturalness: 4,
      similarity: 3,
      sync: 4,
      comment: 'Cuối câu hơi nhanh',
    });
  });
});

describe('tiến độ', () => {
  it('bài đầu tiên chưa chấm', () => {
    const items = [ITEM_VIDEO, ITEM_AUDIO];
    expect(firstUnratedIndex(items, new Set())).toBe(0);
    expect(firstUnratedIndex(items, new Set(['mi_q7w2k9ze']))).toBe(1);
    expect(firstUnratedIndex(items, new Set(['mi_q7w2k9ze', 'mi_3v8n1c6x']))).toBe(2);
    expect(ratedCount(items, new Set(['mi_3v8n1c6x', 'mi_khac']))).toBe(1);
  });

  it('thời gian còn lại và mã lượt trả lời', () => {
    expect(minutesLeft(30)).toBe(15);
    expect(minutesLeft(1)).toBe(1);
    expect(friendlyCode('5Q8W-2E3R')).toBe('5Q8W-2E3R');
    expect(friendlyCode('mos_5q8w2e3r')).toBe('5Q8W-2E3R');
    expect(joinVi(['1', '2', '3'])).toBe('1, 2 và 3');
    expect(joinVi(['2'])).toBe('2');
  });

  it('tiếng bíp xen kẽ phải, trái', () => {
    expect([0, 1, 2].map(toneSide)).toEqual(['right', 'left', 'right']);
  });
});

describe('lưu phiên trên máy', () => {
  const store = new Map<string, string>();
  const original = (globalThis as { window?: unknown }).window;

  beforeEach(() => {
    store.clear();
    (globalThis as { window?: unknown }).window = {
      localStorage: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => store.set(k, v),
        removeItem: (k: string) => store.delete(k),
      },
    };
  });

  afterEach(() => {
    (globalThis as { window?: unknown }).window = original;
  });

  it('ghi, đọc và xoá theo bộ', () => {
    expect(readStoredSession('set_4m8q2x7c')).toBeNull();
    writeStoredSession('set_4m8q2x7c', { sessionId: 'mos_5q8w2e3r' });
    expect(store.get(storageKey('set_4m8q2x7c'))).toBe('{"sessionId":"mos_5q8w2e3r"}');
    expect(readStoredSession('set_4m8q2x7c')).toEqual({ sessionId: 'mos_5q8w2e3r' });
    expect(readStoredSession('set_khac')).toBeNull();
    writeStoredSession('set_4m8q2x7c', null);
    expect(readStoredSession('set_4m8q2x7c')).toBeNull();
  });

  it('bỏ qua dữ liệu hỏng', () => {
    store.set(storageKey('set_4m8q2x7c'), '{hỏng');
    expect(readStoredSession('set_4m8q2x7c')).toBeNull();
    store.set(storageKey('set_4m8q2x7c'), '{"sessionId": 5}');
    expect(readStoredSession('set_4m8q2x7c')).toBeNull();
  });
});

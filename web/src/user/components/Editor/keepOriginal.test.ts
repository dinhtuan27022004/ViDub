import { describe, expect, it } from 'vitest';

import type { Segment } from '@/api/types';

import {
  dubbedClipKind,
  dubbedSegments,
  isKeptOriginal,
  KEEP_ORIGINAL_CHIP,
  MISSING_VI_SUBTITLE,
  reviewClipKind,
  subtitleVi,
} from './keepOriginal';

const done = { status: 'done', stale: false, audio_url: null, duration: 1, target_duration: 1, duration_mode: 2, speed: 1 } as const;

describe('câu giữ tiếng gốc', () => {
  it('nhận câu keep_original, thiếu trường coi như false', () => {
    expect(isKeptOriginal({ keep_original: true })).toBe(true);
    expect(isKeptOriginal({ keep_original: false })).toBe(false);
    expect(isKeptOriginal({})).toBe(false);
    expect(isKeptOriginal(null)).toBe(false);
    expect(KEEP_ORIGINAL_CHIP).toBe('Giữ tiếng gốc (tiếng hét, cảm thán)');
  });

  it('bỏ câu giữ tiếng gốc khỏi danh sách cần lời Việt', () => {
    const list = [{ id: 'a', keep_original: false }, { id: 'b', keep_original: true }, { id: 'c' }];
    expect(dubbedSegments(list).map((s) => s.id)).toEqual(['a', 'c']);
  });

  it('phụ đề trên khung: câu giữ tiếng gốc không có dòng tiếng Việt', () => {
    expect(subtitleVi({ keep_original: true }, 'Á!')).toBe('');
    expect(subtitleVi({ keep_original: false }, null)).toBe(MISSING_VI_SUBTITLE);
    expect(subtitleVi({ keep_original: false }, '  ')).toBe(MISSING_VI_SUBTITLE);
    expect(subtitleVi({}, 'Sao giờ anh mới tới?')).toBe('Sao giờ anh mới tới?');
  });

  it('trình trộn track: câu giữ tiếng gốc phát giọng gốc', () => {
    const kept = { keep_original: true, tts: null } as Pick<Segment, 'keep_original' | 'tts'>;
    expect(dubbedClipKind(kept)).toBe('vocals');
    expect(dubbedClipKind({ keep_original: false, tts: done })).toBe('tts');
    expect(dubbedClipKind({ keep_original: false, tts: null })).toBe(null);
    expect(dubbedClipKind({ keep_original: true, tts: done })).toBe('vocals');
    expect(dubbedClipKind(undefined)).toBe(null);
  });
});

describe('nghe giọng Việt lúc đang duyệt', () => {
  it('giọng Việt khớp lời thì phát giọng Việt, còn lại phát giọng gốc', () => {
    expect(reviewClipKind({ keep_original: false, tts: done })).toBe('tts');
    expect(reviewClipKind({ keep_original: false, tts: { ...done, stale: true } })).toBe('vocals');
    expect(reviewClipKind({ keep_original: false, tts: null })).toBe('vocals');
    expect(reviewClipKind({ keep_original: true, tts: done })).toBe('vocals');
    expect(reviewClipKind(undefined)).toBeNull();
  });
});

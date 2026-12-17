import { describe, expect, it } from 'vitest';

import type { Segment } from '@/api/types';

import { affectedSegmentIds, appliedText } from './addressApply';

const seg = (id: string, speaker: string | null, addressee: string | null) => ({ id, speaker, addressee }) as Segment;

describe('affectedSegmentIds', () => {
  const segments = [seg('s1', 'spk_0', 'spk_1'), seg('s2', 'spk_1', 'spk_0'), seg('s3', 'spk_0', 'all'), seg('s4', null, null)];

  it('ô from>to là câu from nói với to', () => {
    expect(affectedSegmentIds(segments, { cells: { 'spk_0>spk_1': 'cô' }, self: {} })).toEqual(['s1']);
  });

  it('tự xưng là mọi câu của người nói', () => {
    expect(affectedSegmentIds(segments, { cells: {}, self: { spk_0: 'cháu' } })).toEqual(['s1', 's3']);
  });
});

describe('appliedText', () => {
  it('báo số câu đang sửa và câu sửa tay chỉ đổi từ xưng hô', () => {
    expect(appliedText({ res: null, taskId: 't', segments: 3, kept: 1 })).toBe(
      'Đang sửa 3 câu theo cách xưng hô mới, phụ đề tự cập nhật khi xong. 1 câu bạn đã sửa tay chỉ đổi từ xưng hô, phần còn lại giữ nguyên.',
    );
    expect(appliedText({ res: null, taskId: null, segments: 0, kept: 0 })).toBe('Không có câu nào cần sửa.');
  });
});

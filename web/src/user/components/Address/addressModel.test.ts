import { describe, expect, it } from 'vitest';

import { mergeSavedMatrix } from '@/api/address';
import type { AddressMatrix } from '@/api/types';

import {
  buildUpdate,
  cellEdited,
  cellValue,
  dropSent,
  findCell,
  genderValue,
  NO_EDITS,
  roleLabel,
  selfEdited,
  selfValue,
} from './addressModel';

/** Ví dụ GET address-matrix của hợp đồng (job_7k2m9qxa, version 3). */
function matrix(): AddressMatrix {
  return {
    job_id: 'job_7k2m9qxa',
    version: 3,
    status: 'ready',
    approved_version: null,
    speakers: [
      { id: 'spk_0', name: 'Lão Trương', relation: { age_group: 'older', gender: 'male', role: null } },
      { id: 'spk_1', name: 'Nhân vật 2', relation: { age_group: 'younger', gender: 'male', role: null } },
      { id: 'spk_2', name: 'Nhân vật 3', relation: { age_group: null, gender: null, role: 'superior' } },
    ],
    self_terms: { spk_0: 'tôi', spk_1: 'tôi', spk_2: 'tôi' },
    suggested_self_terms: { spk_0: 'tôi', spk_1: 'tôi', spk_2: 'tôi' },
    cells: [
      { from: 'spk_0', to: 'spk_1', term: 'anh', suggested_term: 'anh', edited: false, line_count: 31 },
      { from: 'spk_0', to: 'spk_2', term: 'sếp', suggested_term: 'sếp', edited: false, line_count: 4 },
      { from: 'spk_0', to: 'all', term: null, suggested_term: null, edited: false, line_count: 0 },
      { from: 'spk_1', to: 'spk_0', term: 'ông', suggested_term: 'ông', edited: false, line_count: 38 },
      { from: 'spk_1', to: 'spk_2', term: 'sếp', suggested_term: 'sếp', edited: false, line_count: 6 },
      { from: 'spk_1', to: 'all', term: 'mọi người', suggested_term: 'mọi người', edited: false, line_count: 2 },
      { from: 'spk_2', to: 'spk_0', term: 'ông', suggested_term: 'ông', edited: false, line_count: 7 },
      { from: 'spk_2', to: 'spk_1', term: 'anh', suggested_term: 'cậu', edited: true, line_count: 5 },
      { from: 'spk_2', to: 'all', term: 'mọi người', suggested_term: 'mọi người', edited: false, line_count: 11 },
    ],
  };
}

describe('vai vế và giới tính', () => {
  it('chỉ hiện vai vế, không hiện tuổi', () => {
    const m = matrix();
    expect(m.speakers.map((s) => roleLabel(s.relation))).toEqual(['', '', 'cấp trên']);
    expect(roleLabel(null)).toBe('');
  });

  it('giới tính đang chọn và body gửi genders khi khác máy chủ', () => {
    const m = matrix();
    expect(genderValue(m, 'spk_0', NO_EDITS)).toBe('male');
    expect(genderValue(m, 'spk_0', { ...NO_EDITS, genders: { spk_0: 'female' } })).toBe('female');
    expect(buildUpdate(m, { ...NO_EDITS, genders: { spk_0: 'male' } })).toBeNull();
    expect(buildUpdate(m, { ...NO_EDITS, genders: { spk_0: 'female', spk_2: null } })).toEqual({
      version: 3,
      genders: { spk_0: 'female' },
    });
    const sent = { ...NO_EDITS, genders: { spk_0: 'female' as const } };
    expect(dropSent(sent, sent)).toEqual(NO_EDITS);
  });
});

describe('giá trị và trạng thái ô', () => {
  it('ô đã sửa trên máy chủ hiện từ đã sửa và "Về gợi ý"', () => {
    const m = matrix();
    const cell = findCell(m, 'spk_2', 'spk_1')!;
    expect(cellValue(cell, NO_EDITS)).toBe('anh');
    expect(cellEdited(cell, NO_EDITS)).toBe(true);
    const reset = { cells: { 'spk_2>spk_1': null }, self: {} };
    expect(cellValue(cell, reset)).toBe('cậu');
    expect(cellEdited(cell, reset)).toBe(false);
  });

  it('gõ trùng gợi ý hoặc để trống thì coi như gợi ý', () => {
    const cell = findCell(matrix(), 'spk_0', 'spk_1')!;
    expect(cellEdited(cell, { cells: { 'spk_0>spk_1': 'anh' }, self: {} })).toBe(false);
    expect(cellEdited(cell, { cells: { 'spk_0>spk_1': '' }, self: {} })).toBe(false);
    expect(cellEdited(cell, { cells: { 'spk_0>spk_1': 'cậu' }, self: {} })).toBe(true);
  });

  it('tự xưng', () => {
    const m = matrix();
    const edits = { cells: {}, self: { spk_1: 'em' } };
    expect(selfValue(m, 'spk_1', edits)).toBe('em');
    expect(selfEdited(m, 'spk_1', edits)).toBe(true);
    expect(selfEdited(m, 'spk_0', edits)).toBe(false);
  });
});

describe('body của PUT', () => {
  it('chỉ gửi ô và tự xưng khác bản trên máy chủ, kèm version', () => {
    const m = matrix();
    const body = buildUpdate(m, {
      cells: { 'spk_1>spk_0': 'bác', 'spk_2>spk_1': null, 'spk_0>spk_1': 'anh' },
      self: { spk_1: 'em', spk_0: 'tôi' },
    });
    expect(body).toEqual({
      version: 3,
      cells: [
        { from: 'spk_1', to: 'spk_0', term: 'bác' },
        { from: 'spk_2', to: 'spk_1', term: null },
      ],
      self_terms: { spk_1: 'em' },
    });
  });

  it('không có gì khác thì không gửi', () => {
    expect(buildUpdate(matrix(), { cells: { 'spk_0>spk_1': ' anh ' }, self: { spk_2: '' } })).toBeNull();
    expect(buildUpdate(matrix(), NO_EDITS)).toBeNull();
  });

  it('bỏ chỗ sửa đã gửi, giữ chỗ người dùng gõ thêm trong lúc lưu', () => {
    const sent = { cells: { 'spk_1>spk_0': 'bác' }, self: { spk_1: 'em' } };
    const now = { cells: { 'spk_1>spk_0': 'bác cả' }, self: { spk_1: 'em' } };
    expect(dropSent(now, sent)).toEqual({ cells: { 'spk_1>spk_0': 'bác cả' }, self: {} });
  });

  it('ghép response của PUT vào ma trận đang có', () => {
    const m = matrix();
    const merged = mergeSavedMatrix(m, {
      job_id: 'job_7k2m9qxa',
      version: 4,
      status: 'ready',
      approved_version: 3,
      self_terms: { spk_0: 'tôi', spk_1: 'em', spk_2: 'tôi' },
      suggested_self_terms: { spk_0: 'tôi', spk_1: 'tôi', spk_2: 'tôi' },
      speakers: m.speakers.map((sp) =>
        sp.id === 'spk_0' ? { ...sp, relation: { age_group: 'older', gender: 'female', role: null } } : sp,
      ),
      cells: [{ from: 'spk_1', to: 'spk_0', term: 'bác', suggested_term: 'ông', edited: true, line_count: 38 }],
      stale_segments: 46,
    });
    expect(merged.speakers[0]?.relation?.gender).toBe('female');
    expect(merged.version).toBe(4);
    expect(merged.self_terms.spk_1).toBe('em');
    expect(findCell(merged, 'spk_1', 'spk_0')?.term).toBe('bác');
    expect(merged.speakers).toHaveLength(3);
    expect(merged.cells).toHaveLength(9);
  });
});

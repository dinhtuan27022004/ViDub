import { describe, expect, it } from 'vitest';

import cases from '../../../schemas/fixtures/text/vi_syllables.json';

import { countSyllables, isVietnameseSyllable, normalizeVi, readNumber, readNumeral } from './syllables';

interface SyllableCase {
  text: string;
  normalized: string;
  syllables: number;
}

const fixture: SyllableCase[] = cases;

describe('countSyllables khớp bộ đếm của máy chủ (schemas/fixtures/text/vi_syllables.json)', () => {
  it('fixture đủ lớn', () => {
    expect(fixture.length).toBeGreaterThanOrEqual(100);
  });

  it.each(fixture.map((c) => [JSON.stringify(c.text), c] as const))('%s', (_label, c) => {
    expect(normalizeVi(c.text)).toBe(c.normalized);
    expect(countSyllables(c.text)).toBe(c.syllables);
  });
});

describe('đọc số tiếng Việt', () => {
  it.each([
    [0, 'không'],
    [15, 'mười lăm'],
    [21, 'hai mươi mốt'],
    [24, 'hai mươi tư'],
    [105, 'một trăm linh năm'],
    [2024, 'hai nghìn không trăm hai mươi tư'],
    [1_000_005, 'một triệu không trăm linh năm'],
    [2_500_000_000, 'hai tỷ năm trăm triệu'],
    [-5, 'âm năm'],
  ])('%d', (n, words) => {
    expect(readNumber(n)).toBe(words);
  });

  it('số có dấu nghìn, thập phân, số bắt đầu bằng 0, số rất lớn', () => {
    expect(readNumeral('1.000.000')).toBe('một triệu');
    expect(readNumeral('3,25')).toBe('ba phẩy hai mươi lăm');
    expect(readNumeral('0912')).toBe('không chín một hai');
    expect(readNumber(1_234_000_000_000n)).toBe('một nghìn hai trăm ba mươi tư tỷ');
  });
});

describe('đếm âm tiết', () => {
  it('số đọc thành chữ, dấu câu không tính, tên nước ngoài theo cụm nguyên âm', () => {
    expect(countSyllables('Có 19 người ở đó.')).toBe(6);
    expect(countSyllables('Sao giờ anh mới tới?')).toBe(5);
    expect(countSyllables('Steve')).toBe(1);
    expect(countSyllables('VisionQuest')).toBe(3);
    expect(countSyllables('FBI')).toBe(3);
    expect(countSyllables('')).toBe(0);
    expect(countSyllables(null)).toBe(0);
  });

  it('nhận âm tiết tiếng Việt', () => {
    expect(['người', 'khuya', 'quốc', 'gì', 'ANH'].every(isVietnameseSyllable)).toBe(true);
    expect(isVietnameseSyllable('Steve')).toBe(false);
  });
});

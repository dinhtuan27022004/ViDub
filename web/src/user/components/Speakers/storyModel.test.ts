import { describe, expect, it } from 'vitest';

import { characterText, relationText } from './storyModel';

const NAMES: Record<string, string> = { spk_0: 'Lão Trương', spk_1: 'Cô Lan' };
const nameOf = (id: string) => NAMES[id] ?? id;

describe('lời của khối đọc hiểu kịch bản', () => {
  it('quan hệ ghi vai trên và cách gọi nhau', () => {
    const text = relationText(
      {
        a: 'spk_0',
        b: 'spk_1',
        type: 'family',
        detail: 'bố con',
        senior: 'spk_0',
        formality: 'informal',
        a_calls_b: 'con',
        b_calls_a: 'bố',
        a_self: 'bố',
        b_self: 'con',
      },
      nameOf,
    );
    expect(text).toBe(
      'Lão Trương – Cô Lan: gia đình (bố con). Lão Trương vai trên. Lão Trương gọi “con”, xưng “bố”. Cô Lan gọi “bố”, xưng “con”.',
    );
  });

  it('quan hệ thiếu thông tin vẫn đọc được', () => {
    const text = relationText(
      { a: 'spk_0', b: 'spk_1', type: null, detail: null, senior: null, formality: null, a_calls_b: null, b_calls_a: null, a_self: null, b_self: null },
      nameOf,
    );
    expect(text).toBe('Lão Trương – Cô Lan.');
  });

  it('hồ sơ nhân vật: giới tính, tuổi, vai trò', () => {
    expect(
      characterText({ name: 'Trương', gender: 'male', age_group: 'middle_aged', role: 'chủ quán', description: null }),
    ).toBe('nam, trung niên, chủ quán');
    expect(characterText({ name: null, gender: null, age_group: null, role: null, description: null })).toBe('');
  });
});

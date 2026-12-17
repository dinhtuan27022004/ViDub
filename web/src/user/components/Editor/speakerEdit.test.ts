import { describe, expect, it } from 'vitest';

import { speakerEditMessage, type SpeakerEditOutcome } from './speakerEdit';

const base: SpeakerEditOutcome = {
  kind: 'assign',
  name: 'Lão Trương',
  removedNames: [],
  missingSample: false,
  hadVi: false,
  after: false,
};

describe('speakerEditMessage', () => {
  it('chuyển câu sang nhân vật có sẵn', () => {
    expect(speakerEditMessage(base)).toBe('Đã chuyển câu này sang Lão Trương.');
  });

  it('tách câu thành nhân vật mới, nhắc chọn giọng khi chưa có mẫu', () => {
    const text = speakerEditMessage({ ...base, kind: 'split', name: 'Nhân vật 4', missingSample: true });
    expect(text).toContain('Đã tách câu này thành Nhân vật 4.');
    expect(text).toContain('Nhân vật 4 chưa có đoạn giọng mẫu vì lời quá ngắn');
  });

  it('không nhắc mẫu giọng khi chỉ chuyển câu', () => {
    expect(speakerEditMessage({ ...base, missingSample: true })).not.toContain('đoạn giọng mẫu');
  });

  it('báo nhân vật bị bỏ, lời Việt cần dịch lại và video cần tạo lại', () => {
    const text = speakerEditMessage({ ...base, removedNames: ['Nhân vật 2'], hadVi: true, after: true });
    expect(text).toContain('Nhân vật 2 không còn câu nào nên đã được bỏ khỏi danh sách nhân vật.');
    expect(text).toContain('cần dịch lại cho đúng cách xưng hô');
    expect(text).toContain('“Tạo lại video với các thay đổi”');
  });
});

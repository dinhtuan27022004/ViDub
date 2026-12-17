import { describe, expect, it } from 'vitest';

import { neighborIndex } from './editorLayout';

describe('editorLayout', () => {
  it('câu trước, câu sau dừng ở hai đầu danh sách', () => {
    expect(neighborIndex(3, 0, -1)).toBeNull();
    expect(neighborIndex(3, 0, 1)).toBe(1);
    expect(neighborIndex(3, 2, 1)).toBeNull();
    expect(neighborIndex(3, -1, 1)).toBe(0);
    expect(neighborIndex(3, -1, -1)).toBe(2);
    expect(neighborIndex(0, -1, 1)).toBeNull();
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { DEFAULT_LAYOUT, isEditorLayout, loadLayout, neighborIndex, saveLayout } from './editorLayout';

describe('editorLayout', () => {
  let store: Map<string, string>;

  beforeEach(() => {
    store = new Map();
    vi.stubGlobal('window', {
      localStorage: {
        getItem: (key: string) => store.get(key) ?? null,
        setItem: (key: string, value: string) => void store.set(key, value),
      },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mặc định là Bảng, nhớ bố cục đã chọn', () => {
    expect(loadLayout()).toBe(DEFAULT_LAYOUT);
    saveLayout('focus');
    expect(loadLayout()).toBe('focus');
  });

  it('bỏ qua giá trị lạ trong bộ nhớ trình duyệt', () => {
    store.set('vidub:editor:layout', 'studio');
    expect(loadLayout()).toBe(DEFAULT_LAYOUT);
    expect(isEditorLayout('script')).toBe(true);
    expect(isEditorLayout('')).toBe(false);
  });

  it('trình duyệt chặn lưu trữ: vẫn dùng bố cục mặc định, không lỗi', () => {
    vi.stubGlobal('window', {
      localStorage: {
        getItem: () => {
          throw new Error('blocked');
        },
        setItem: () => {
          throw new Error('blocked');
        },
      },
    });
    expect(loadLayout()).toBe(DEFAULT_LAYOUT);
    expect(() => saveLayout('script')).not.toThrow();
  });

  it('câu trước, câu sau dừng ở hai đầu danh sách', () => {
    expect(neighborIndex(3, 0, -1)).toBeNull();
    expect(neighborIndex(3, 0, 1)).toBe(1);
    expect(neighborIndex(3, 2, 1)).toBeNull();
    expect(neighborIndex(3, -1, 1)).toBe(0);
    expect(neighborIndex(3, -1, -1)).toBe(2);
    expect(neighborIndex(0, -1, 1)).toBeNull();
  });
});

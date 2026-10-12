import { describe, expect, it } from 'vitest';

import { DEMO_CLIP_SECONDS, DEMOS, demoLineAt, demoVideoUrl } from './homeDemo';

const [first, second] = DEMOS;

describe('video demo của trang giới thiệu', () => {
  it('có 3 phim mẫu, mỗi phim 4 câu thoại', () => {
    expect(DEMOS.map((demo) => demo.title)).toEqual(['Phim mẫu 01', 'Phim mẫu 02', 'Phim mẫu 03']);
    for (const demo of DEMOS) expect(demo.lines).toHaveLength(4);
  });

  it('mỗi câu dài 6 giây, giây cuối vẫn là câu cuối', () => {
    if (!first) throw new Error('thiếu phim mẫu');
    expect(demoLineAt(first, 0).line.vi).toBe('Mấy giờ rồi mà vẫn chưa thấy đâu.');
    expect(demoLineAt(first, 12.5).line.vi).toBe('Sao giờ anh mới tới?');
    expect(demoLineAt(first, 12.5).speaker.name).toBe('Lão Trương');
    expect(demoLineAt(first, DEMO_CLIP_SECONDS).line.vi).toBe('Đường kẹt xe quá, xin lỗi nhé.');
    expect(demoLineAt(first, -1).line.orig).toBe('都几点了，怎么还不来？');
  });

  it('file video tĩnh theo phim và bản nghe', () => {
    if (!second) throw new Error('thiếu phim mẫu');
    expect(demoVideoUrl(second, 'vi')).toBe('/demo/phim-mau-02.vi.mp4');
    expect(demoVideoUrl(second, 'orig')).toBe('/demo/phim-mau-02.orig.mp4');
  });
});

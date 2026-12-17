import { describe, expect, it } from 'vitest';

import {
  DEMO_CLIP_SECONDS,
  DEMOS,
  FILM_CREDIT,
  HERO_SLIDES,
  POSTERS,
  PROMO_VIDEO,
  STILLS,
  demoLineAt,
  demoVideoUrl,
  promoPhaseAt,
} from './homeDemo';

describe('video quảng cáo trước và sau khi lồng tiếng', () => {
  it('nửa đầu là phim gốc, từ thẻ chuyển trở đi là bản lồng tiếng', () => {
    expect(promoPhaseAt(0)).toBe('before');
    expect(promoPhaseAt(PROMO_VIDEO.afterStartsAt - 0.01)).toBe('before');
    expect(promoPhaseAt(PROMO_VIDEO.afterStartsAt)).toBe('after');
    expect(promoPhaseAt(PROMO_VIDEO.duration)).toBe('after');
  });

  it('file video và ảnh bìa có trong public/promo', () => {
    const files = Object.keys(import.meta.glob('../../../public/promo/*.{mp4,jpg}')).map((key) =>
      key.replace('../../../public', ''),
    );
    expect(files).toContain(PROMO_VIDEO.src);
    expect(files).toContain(PROMO_VIDEO.poster);
  });
});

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

  it('ảnh phim đều có trong public/films và dòng ghi nguồn đúng câu của CREDITS.md', () => {
    const files = Object.keys(import.meta.glob('../../../public/films/*.jpg')).map((key) =>
      key.replace('../../../public', ''),
    );
    const images = [...HERO_SLIDES, ...POSTERS.map((p) => p.src), ...STILLS.map((s) => s.src), ...DEMOS.map((d) => d.image)];
    for (const src of images) expect(files).toContain(src);
    const [readme] = Object.values(
      import.meta.glob<string>('../../../public/films/CREDITS.md', { query: '?raw', import: 'default', eager: true }),
    );
    const quote = (readme ?? '')
      .split('\n')
      .filter((line) => line.startsWith('>'))
      .map((line) => line.replace(/^>\s?/, ''))
      .join(' ');
    expect(quote).toBe(FILM_CREDIT);
  });
});

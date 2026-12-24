import { describe, expect, it } from 'vitest';

import {
  DEMO_SUB_HOLD,
  DEMOS,
  FILM_CREDIT,
  HERO_SLIDES,
  POSTERS,
  PROMO_VIDEO,
  STILLS,
  demoLineAt,
  demoPosterUrl,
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
  it('là 4 phim đã lồng tiếng thật: 2 tiếng Anh, 2 tiếng Trung', () => {
    expect(DEMOS.map((demo) => demo.key)).toEqual(['gladiator', 'a-few-good-men', 'chan-hoan-truyen', 'de-dan-bay']);
    expect(DEMOS.filter((demo) => demo.langCode === 'en')).toHaveLength(2);
    expect(DEMOS.filter((demo) => demo.langCode === 'zh')).toHaveLength(2);
  });

  it('câu thoại theo thứ tự thời gian, mỗi câu có lời Việt và nhân vật có thật', () => {
    for (const demo of DEMOS) {
      expect(demo.lines.length).toBeGreaterThan(0);
      demo.lines.forEach((line, i) => {
        expect(line.end).toBeGreaterThan(line.start);
        expect(line.vi.trim()).not.toBe('');
        expect(demo.who[line.speaker]).toBeDefined();
        const prev = demo.lines[i - 1];
        if (prev) expect(line.start).toBeGreaterThanOrEqual(prev.start);
      });
    }
  });

  it('phụ đề theo giây đang phát, giữ thêm một chút sau câu, không ai nói thì trống', () => {
    if (!first || !second) throw new Error('thiếu phim demo');
    expect(demoLineAt(first, 0)).toBeNull();
    expect(demoLineAt(first, 10)?.line.vi).toMatch(/^Tên ta là Maximus/);
    expect(demoLineAt(first, 10)?.speaker.name).toBe('Maximus');
    expect(demoLineAt(first, 16 + DEMO_SUB_HOLD / 2)?.line.start).toBe(5.84);
    expect(demoLineAt(first, 17)).toBeNull();
    // Câu sau bắt đầu sát câu trước (2,52 giây): phụ đề chuyển ngay sang câu mới.
    expect(demoLineAt(second, 2.5)?.line.start).toBe(0.79);
    expect(demoLineAt(second, 2.55)?.line.vi).toBe('Vì chính ông đã lệnh cho Kendrick làm thế.');
    expect(demoLineAt(second, 26)?.speaker.name).toBe('Jessup');
  });

  it('file video, ảnh bìa theo phim và đều có trong public/demo', () => {
    if (!second) throw new Error('thiếu phim demo');
    expect(demoVideoUrl(second, 'vi')).toBe('/demo/a-few-good-men.vi.mp4');
    expect(demoVideoUrl(second, 'orig')).toBe('/demo/a-few-good-men.orig.mp4');
    expect(demoPosterUrl(second)).toBe('/demo/a-few-good-men.jpg');
    const files = Object.keys(import.meta.glob('../../../public/demo/*.{mp4,jpg}')).map((key) =>
      key.replace('../../../public', ''),
    );
    for (const demo of DEMOS) {
      expect(files).toContain(demoVideoUrl(demo, 'vi'));
      expect(files).toContain(demoVideoUrl(demo, 'orig'));
      expect(files).toContain(demoPosterUrl(demo));
    }
  });

  it('ảnh phim đều có trong public/films và dòng ghi nguồn đúng câu của CREDITS.md', () => {
    const files = Object.keys(import.meta.glob('../../../public/films/*.jpg')).map((key) =>
      key.replace('../../../public', ''),
    );
    const images = [...HERO_SLIDES, ...POSTERS.map((p) => p.src), ...STILLS.map((s) => s.src)];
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

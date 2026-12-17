/**
 * Dữ liệu tĩnh của trang giới thiệu (prototype HomeGold.dc.html): 3 phim mẫu cho phần Video demo, ảnh nền phần
 * giới thiệu và hai hàng băng phim trượt. Mỗi phim mẫu có một đoạn trích 24 giây (4 câu, mỗi câu 6 giây) để phát
 * minh hoạ khi file video demo chưa có trên máy chủ.
 *
 * Ảnh là poster và khung hình phim mở của Blender Foundation (web/public/films/, ghi nguồn ở CREDITS.md và chân
 * trang giới thiệu).
 */

export type DemoMode = 'vi' | 'orig';

export interface DemoSpeaker {
  name: string;
  /** Màu chấm cạnh tên nhân vật trên khung hình (trên nền tối). */
  color: string;
}

export interface DemoLine {
  /** Chỉ số trong `who`. */
  speaker: number;
  orig: string;
  vi: string;
}

export interface Demo {
  key: string;
  title: string;
  /** "Tiếng Trung", "Tiếng Anh". */
  lang: string;
  langCode: 'zh' | 'en';
  /** Thời lượng phim mẫu, ví dụ "5:12". */
  length: string;
  kind: string;
  /** Khung hình minh hoạ (ảnh trong web/public/films/). */
  image: string;
  who: DemoSpeaker[];
  lines: DemoLine[];
}

/** URL ảnh phim tĩnh theo tên file (không đuôi) trong web/public/films/. */
export function filmUrl(name: string): string {
  return `/films/${name}.jpg`;
}

export interface FilmImage {
  src: string;
  /** Tên phim, hiện khi rê chuột lên ảnh trong băng phim. */
  title: string;
}

/** Ba khung hình chuyển dần ở nền phần giới thiệu. */
export const HERO_SLIDES: readonly string[] = [
  filmUrl('still-tos-9'),
  filmUrl('still-sintel-4'),
  filmUrl('still-tos-5'),
];

/** Hàng poster của băng phim trượt. */
export const POSTERS: readonly FilmImage[] = [
  { src: filmUrl('poster-tears-of-steel'), title: 'Tears of Steel' },
  { src: filmUrl('poster-sintel'), title: 'Sintel' },
  { src: filmUrl('poster-charge'), title: 'Charge' },
  { src: filmUrl('poster-cosmos'), title: 'Cosmos Laundromat' },
  { src: filmUrl('poster-sprite-fright'), title: 'Sprite Fright' },
  { src: filmUrl('poster-spring'), title: 'Spring' },
  { src: filmUrl('poster-bunny'), title: 'Big Buck Bunny' },
  { src: filmUrl('poster-cosmos-victor'), title: 'Cosmos Laundromat' },
];

/** Hàng khung hình của băng phim trượt (chạy ngược chiều hàng poster). */
export const STILLS: readonly FilmImage[] = [
  { src: filmUrl('still-tos-1'), title: 'Tears of Steel' },
  { src: filmUrl('still-caminandes'), title: 'Caminandes' },
  { src: filmUrl('still-sintel-1'), title: 'Sintel' },
  { src: filmUrl('still-charge'), title: 'Charge' },
  { src: filmUrl('still-elephants-dream'), title: 'Elephants Dream' },
  { src: filmUrl('still-spring'), title: 'Spring' },
  { src: filmUrl('still-sprite-fright'), title: 'Sprite Fright' },
  { src: filmUrl('still-tos-5'), title: 'Tears of Steel' },
];

/** Dòng ghi nguồn ảnh phim ở chân trang (đúng câu trong web/public/films/CREDITS.md). */
export const FILM_CREDIT =
  'Hình ảnh phim: Big Buck Bunny, Elephants Dream, Sintel, Tears of Steel, Cosmos Laundromat, Caminandes, Sprite ' +
  'Fright, Charge © Blender Foundation (CC BY 2.5, 3.0, 4.0); Spring (CC0). Nguồn: Wikimedia Commons.';

/**
 * Video quảng cáo ở khung màn hình phần giới thiệu: một file ghép bản gốc và bản lồng tiếng của cùng một đoạn phim
 * (job_mf0ecd1r, đoạn 22 giây tiếng Trung, bản render r3). Thứ tự trong file: 22,02 giây phim gốc, 1,8 giây thẻ
 * "Sau khi lồng tiếng Việt", rồi 22,02 giây bản lồng tiếng có phụ đề Việt in sẵn.
 */
export const PROMO_VIDEO = {
  src: '/promo/truoc-sau.mp4',
  poster: '/promo/truoc-sau.jpg',
  /** Giây bắt đầu thẻ chuyển sang bản lồng tiếng. */
  afterStartsAt: 22.02,
  /** Tổng thời lượng file (giây), để vẽ vạch chia trước khi video nạp xong. */
  duration: 45.86,
} as const;

export type PromoPhase = 'before' | 'after';

/** Đoạn đang phát của video quảng cáo ở giây `t`: phim gốc hay bản lồng tiếng (kể cả thẻ chuyển). */
export function promoPhaseAt(t: number): PromoPhase {
  return t < PROMO_VIDEO.afterStartsAt ? 'before' : 'after';
}

/** Độ dài đoạn trích minh hoạ (giây) và độ dài mỗi câu. */
export const DEMO_CLIP_SECONDS = 24;
export const DEMO_LINE_SECONDS = 6;

export const DEMOS: readonly Demo[] = [
  {
    key: 'phim-mau-01',
    title: 'Phim mẫu 01',
    lang: 'Tiếng Trung',
    langCode: 'zh',
    length: '5:12',
    kind: 'Phim truyện, 2 nhân vật',
    image: filmUrl('still-tos-1'),
    who: [
      { name: 'Lão Trương', color: '#8EA6F5' },
      { name: 'Nhân vật 2', color: '#F2A66B' },
    ],
    lines: [
      { speaker: 0, orig: '都几点了，怎么还不来？', vi: 'Mấy giờ rồi mà vẫn chưa thấy đâu.' },
      { speaker: 1, orig: '老张，你还在等我吗？', vi: 'Lão Trương, ông vẫn còn đợi tôi à?' },
      { speaker: 0, orig: '你怎么现在才来？', vi: 'Sao giờ anh mới tới?' },
      { speaker: 1, orig: '路上堵车了，对不起。', vi: 'Đường kẹt xe quá, xin lỗi nhé.' },
    ],
  },
  {
    key: 'phim-mau-02',
    title: 'Phim mẫu 02',
    lang: 'Tiếng Anh',
    langCode: 'en',
    length: '3:40',
    kind: 'Phiêu lưu, 2 nhân vật',
    image: filmUrl('still-sintel-1'),
    who: [
      { name: 'Nhân vật 1', color: '#8EA6F5' },
      { name: 'Nhân vật 2', color: '#5CC8BA' },
    ],
    lines: [
      { speaker: 0, orig: 'Are you sure this is the right place?', vi: 'Anh chắc đây đúng chỗ chứ?' },
      { speaker: 1, orig: 'The map says it’s right behind that door.', vi: 'Bản đồ ghi nó ở ngay sau cánh cửa kia.' },
      { speaker: 0, orig: 'Then let’s go before it gets dark.', vi: 'Vậy đi thôi, kẻo trời tối.' },
      { speaker: 1, orig: 'Wait. Did you hear that?', vi: 'Khoan. Anh có nghe thấy gì không?' },
    ],
  },
  {
    key: 'phim-mau-03',
    title: 'Phim mẫu 03',
    lang: 'Tiếng Trung',
    langCode: 'zh',
    length: '1:58',
    kind: 'Văn phòng, 2 nhân vật',
    image: filmUrl('still-elephants-dream'),
    who: [
      { name: 'Trưởng phòng', color: '#F2A66B' },
      { name: 'Tiểu Lý', color: '#8EA6F5' },
    ],
    lines: [
      { speaker: 0, orig: '今天的会议改到下午三点。', vi: 'Cuộc họp hôm nay dời sang ba giờ chiều.' },
      { speaker: 1, orig: '那我先把资料准备好。', vi: 'Vậy tôi chuẩn bị tài liệu trước.' },
      { speaker: 0, orig: '记得通知小王。', vi: 'Nhớ báo cho Tiểu Vương nhé.' },
      { speaker: 1, orig: '好的，我马上打电话。', vi: 'Được, tôi gọi ngay đây.' },
    ],
  },
];

/** Câu đang nói ở giây `t` của đoạn trích (giây cuối vẫn là câu cuối). */
export function demoLineAt(demo: Demo, t: number): { line: DemoLine; speaker: DemoSpeaker } {
  const clamped = Math.min(Math.max(t, 0), DEMO_CLIP_SECONDS - 0.01);
  const index = Math.min(demo.lines.length - 1, Math.floor(clamped / DEMO_LINE_SECONDS));
  const line = demo.lines[index] ?? demo.lines[0];
  if (!line) throw new Error(`Phim mẫu ${demo.key} không có câu thoại`);
  const speaker = demo.who[line.speaker] ?? demo.who[0];
  if (!speaker) throw new Error(`Phim mẫu ${demo.key} không có nhân vật`);
  return { line, speaker };
}

/**
 * File video demo tĩnh (đặt ở web/public/demo/ khi có): bản lồng tiếng Việt và bản tiếng gốc của từng phim mẫu.
 * Chưa có file thì trình phát dùng khung hình minh hoạ và phụ đề có sẵn ở trên.
 */
export function demoVideoUrl(demo: Demo, mode: DemoMode): string {
  return `/demo/${demo.key}.${mode}.mp4`;
}

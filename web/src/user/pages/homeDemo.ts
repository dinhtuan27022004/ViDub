/**
 * Dữ liệu tĩnh của trang giới thiệu (prototype HomeGold.dc.html): phần Video demo, ảnh nền phần giới thiệu và hai
 * hàng băng phim trượt.
 *
 * Video demo là kết quả lồng tiếng thật của hệ thống (bốn job đã hoàn tất, file ở web/public/demo/, xuất bằng
 * scripts/make_home_demo.sh): mỗi phim có bản tiếng gốc, bản lồng tiếng Việt và ảnh bìa. Câu thoại (thời điểm, lời gốc,
 * lời Việt) chép từ bảng segments của job đó, để hiện phụ đề theo giây đang phát.
 *
 * Ảnh băng phim là poster và khung hình phim mở của Blender Foundation (web/public/films/, ghi nguồn ở CREDITS.md và
 * chân trang giới thiệu).
 */

export type DemoMode = 'vi' | 'orig';

export interface DemoSpeaker {
  name: string;
  /** Màu chấm cạnh tên nhân vật trên khung hình (trên nền tối). */
  color: string;
}

export interface DemoLine {
  /** Giây bắt đầu và kết thúc câu trong phim gốc. */
  start: number;
  end: number;
  /** Chỉ số trong `who`. */
  speaker: number;
  orig: string;
  vi: string;
}

export interface Demo {
  key: string;
  /** Job đã lồng tiếng ra video này (để truy lại nguồn). */
  jobId: string;
  title: string;
  /** "Tiếng Trung", "Tiếng Anh". */
  lang: string;
  langCode: 'zh' | 'en';
  /** Thời lượng đoạn phim, ví dụ "0:32". */
  length: string;
  kind: string;
  /** Phim gốc đã in sẵn phụ đề trên hình: khi nghe tiếng gốc thì không chồng thêm phụ đề. */
  hardsub: boolean;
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

export const DEMOS: readonly Demo[] = [
  {
    key: 'gladiator',
    jobId: 'job_mqxhbcrd',
    title: 'Gladiator',
    lang: 'Tiếng Anh',
    langCode: 'en',
    length: '0:32',
    kind: 'Phim sử thi, 1 nhân vật',
    hardsub: false,
    who: [{ name: 'Maximus', color: '#F2A66B' }],
    lines: [
      { start: 5.84, end: 16.0, speaker: 0, orig: 'My name is Maximus Decimus Meridius, Commander of the Armies of the North, General of the Felix Legions, loyal servant to the true Emperor Marcus Aurelius,', vi: 'Tên ta là Maximus Decimus Meridius, Thống soái Đạo quân phương Bắc, Đại tướng Binh đoàn Felix, bề tôi trung thành của Hoàng đế chân chính Marcus Aurelius,' },
      { start: 17.94, end: 26.68, speaker: 0, orig: 'father to a murdered son, husband to a murdered wife, and I will have my vengeance, in this life or the next.', vi: 'cha của đứa con bị sát hại, chồng của người vợ bị giết hại, và ta sẽ báo thù, ở kiếp này hay kiếp sau.' },
    ],
  },
  {
    key: 'a-few-good-men',
    jobId: 'job_q6kn26kn',
    title: 'A Few Good Men',
    lang: 'Tiếng Anh',
    langCode: 'en',
    length: '0:28',
    kind: 'Phim toà án, 4 nhân vật',
    hardsub: false,
    who: [
      { name: 'Kaffee', color: '#8EA6F5' },
      { name: 'Jessup', color: '#F2A66B' },
      { name: 'Thẩm phán', color: '#5CC8BA' },
      { name: 'Công tố viên', color: '#D99BE8' },
    ],
    lines: [
      { start: 0.79, end: 2.44, speaker: 0, orig: 'Lieutenant Kendrick ordered the Code Red, didn’t he?', vi: 'Trung úy Kendrick ra Lệnh Đỏ chứ?' },
      { start: 2.52, end: 4.59, speaker: 0, orig: 'Because that’s what you told Lieutenant Kendrick to do.', vi: 'Vì chính ông đã lệnh cho Kendrick làm thế.' },
      { start: 4.61, end: 5.01, speaker: 3, orig: 'Object!', vi: 'Phản đối!' },
      { start: 5.06, end: 7.68, speaker: 0, orig: 'And when it went bad, you cut these guys loose!', vi: 'Khi hỏng chuyện, ông biến họ thành tốt thí!' },
      { start: 7.73, end: 8.21, speaker: 3, orig: 'Your Honor,', vi: 'Kính thưa ông!' },
      { start: 8.23, end: 9.97, speaker: 0, orig: 'you had Markinson sign a phony transfer order!', vi: 'Ông ép Markinson ký lệnh chuyển giả!' },
      { start: 10.02, end: 10.4, speaker: 3, orig: 'Your Honor,', vi: 'Kính thưa ông!' },
      { start: 10.42, end: 11.44, speaker: 0, orig: 'you doctored the logbook!', vi: 'Ông sửa sổ nhật ký!' },
      { start: 11.49, end: 11.92, speaker: 2, orig: 'Damn it, Cappy!', vi: 'Kaffee, thôi!' },
      { start: 11.94, end: 12.7, speaker: 0, orig: 'You coerced the doctor!', vi: 'Ông đã ép bác sĩ!' },
      { start: 12.75, end: 14.12, speaker: 2, orig: 'Consider yourself in contempt!', vi: 'Tôi phạt anh tội khinh tòa!' },
      { start: 14.19, end: 17.17, speaker: 0, orig: 'Colonel Jessup, did you order the Code Red?', vi: 'Đại tá Jessup, có phải ông ra lệnh Code Red không?' },
      { start: 17.22, end: 18.58, speaker: 2, orig: 'You don’t have to answer that question.', vi: 'Ông không cần trả lời câu đó.' },
      { start: 18.78, end: 20.12, speaker: 1, orig: 'I’ll answer the question.', vi: 'Tôi sẽ trả lời câu đó.' },
      { start: 20.99, end: 21.94, speaker: 1, orig: 'You want answers?', vi: 'Anh muốn biết chứ?' },
      { start: 22.06, end: 22.97, speaker: 0, orig: 'I think I’m entitled to them.', vi: 'Tôi có quyền biết!' },
      { start: 23.02, end: 24.13, speaker: 1, orig: 'You want answers!', vi: 'Anh muốn biết hả!' },
      { start: 24.18, end: 25.32, speaker: 0, orig: 'I want the truth!', vi: 'Tôi muốn sự thật!' },
      { start: 25.44, end: 27.12, speaker: 1, orig: 'You can’t handle the truth!', vi: 'Anh không chịu nổi sự thật đâu!' },
    ],
  },
  {
    key: 'chan-hoan-truyen',
    jobId: 'job_ne30fq5x',
    title: 'Hậu cung Chân Hoàn truyện',
    lang: 'Tiếng Trung',
    langCode: 'zh',
    length: '0:58',
    kind: 'Phim cổ trang, 1 nhân vật',
    hardsub: true,
    who: [{ name: 'Người cha', color: '#F2A66B' }],
    lines: [
      { start: 9.52, end: 14.5, speaker: 0, orig: '看你这几日照顾安孝竹行事分当', vi: 'Cha thấy mấy hôm nay con chăm sóc An Hiếu Trúc rất là đúng mực đấy.' },
      { start: 16.17, end: 20.52, speaker: 0, orig: '为父知道我的还儿依然长大成人了', vi: 'Cha biết con gái của cha giờ đây đã thực sự trưởng thành rồi.' },
      { start: 22.35, end: 29.32, speaker: 0, orig: '有句话为父本不便当面叮嘱你可是事到如今我顾不得了', vi: 'Có một điều cha không tiện dặn dò con trực tiếp, nhưng đến nước này thì cha không thể không nói nữa.' },
      { start: 30.29, end: 45.14, speaker: 0, orig: '你要切记若无完全把握获得皇上恩宠你可一定要韬光养晦脸疯吗为父不指望你日后大富大贵能重观六宫', vi: 'Con phải ghi nhớ, nếu không chắc chắn có được sự sủng ái của Hoàng thượng, con nhất định phải ẩn mình, đừng quá phô trương. Cha không mong con sau này giàu sang phú quý, được cai quản lục cung đâu.' },
      { start: 46.63, end: 48.6, speaker: 0, orig: '但愿我的掌上明珠', vi: 'Chỉ mong con gái của cha,' },
      { start: 50.39, end: 55.02, speaker: 0, orig: '能属心快乐平安诸老', vi: 'Chỉ cần con sống vui vẻ, bình an là đủ rồi.' },
    ],
  },
  {
    key: 'de-dan-bay',
    jobId: 'job_mf0ecd1r',
    title: 'Để đạn bay',
    lang: 'Tiếng Trung',
    langCode: 'zh',
    length: '0:22',
    kind: 'Phim hài hành động, 3 nhân vật',
    hardsub: true,
    who: [
      { name: 'Nhân vật 1', color: '#8EA6F5' },
      { name: 'Nhân vật 2', color: '#F2A66B' },
      { name: 'Nhân vật 3', color: '#5CC8BA' },
    ],
    lines: [
      { start: 1.19, end: 3.14, speaker: 0, orig: '翻译翻译什么叫惊喜？', vi: 'Anh giải thích thế nào là bất ngờ?' },
      { start: 3.52, end: 4.34, speaker: 1, orig: '这还用翻译？', vi: 'Cần thiết à?' },
      { start: 4.6, end: 8.13, speaker: 0, orig: '我让你翻译给我听什么叫惊喜！', vi: 'Tôi bảo anh giải thích cho tôi nghe bất ngờ là gì!' },
      { start: 8.18, end: 9.36, speaker: 1, orig: '不用翻译，就是', vi: 'Không cần thiết, mà...' },
      { start: 9.36, end: 10.44, speaker: 2, orig: '惊喜，难道你听不懂什么叫', vi: 'Bất ngờ, anh không hiểu à?' },
      { start: 10.44, end: 13.8, speaker: 0, orig: '惊喜？我就想让你翻译翻译什么叫惊喜！', vi: 'Bất ngờ? Tôi chỉ muốn anh giải thích bất ngờ là gì!' },
      { start: 13.85, end: 14.49, speaker: 1, orig: '惊喜！', vi: 'Bất ngờ!' },
      { start: 14.54, end: 15.76, speaker: 0, orig: '翻译出来给我听！', vi: 'Giải thích cho tôi nghe!' },
      { start: 16.14, end: 18.4, speaker: 0, orig: '什么他妈的叫惊喜？！', vi: 'Cái quái gì gọi là bất ngờ hả anh?' },
      { start: 18.44, end: 19.03, speaker: 1, orig: '什么？', vi: 'Cái gì?' },
      { start: 19.08, end: 21.66, speaker: 0, orig: '什么他妈的叫他妈的？！', vi: 'Cái quái gì gọi là cái quái bất ngờ?' },
    ],
  },
];

/** Giữ phụ đề thêm chừng này giây sau khi câu kết thúc (không quá câu kế tiếp), cho kịp đọc. */
export const DEMO_SUB_HOLD = 0.6;

/** Lời gốc dài hơn chừng này ký tự thì không hiện dòng nhỏ phía trên phụ đề Việt, kẻo che quá nửa khung hình. */
export const DEMO_ORIG_SUB_MAX = 90;

/** Câu đang nói ở giây `t` (tính cả lúc giữ phụ đề sau câu), hoặc null khi không ai nói. */
export function demoLineAt(demo: Demo, t: number): { line: DemoLine; speaker: DemoSpeaker } | null {
  const index = demo.lines.findIndex((line, i) => {
    const next = demo.lines[i + 1];
    const until = Math.min(line.end + DEMO_SUB_HOLD, next ? next.start : Infinity);
    return t >= line.start && t < Math.max(until, line.end);
  });
  const line = demo.lines[index];
  if (!line) return null;
  const speaker = demo.who[line.speaker] ?? demo.who[0];
  if (!speaker) throw new Error(`Phim demo ${demo.key} không có nhân vật`);
  return { line, speaker };
}

/** File video demo tĩnh trong web/public/demo/: bản lồng tiếng Việt hoặc bản tiếng gốc. */
export function demoVideoUrl(demo: Demo, mode: DemoMode): string {
  return `/demo/${demo.key}.${mode}.mp4`;
}

/** Ảnh bìa của phim demo (một khung hình của chính video). */
export function demoPosterUrl(demo: Demo): string {
  return `/demo/${demo.key}.jpg`;
}

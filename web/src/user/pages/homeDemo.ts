/**
 * Dữ liệu tĩnh của trang giới thiệu (prototype Home.dc.html): 3 phim mẫu cho phần Video demo. Mỗi phim có một
 * đoạn trích 24 giây (4 câu, mỗi câu 6 giây) để phát minh hoạ khi file video demo chưa có trên máy chủ.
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
  /** Màu nền và mảng tường của khung hình minh hoạ. */
  bg: string;
  panel: string;
  who: DemoSpeaker[];
  lines: DemoLine[];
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
    bg: '#1A1D23',
    panel: '#232833',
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
    bg: '#1C1F1A',
    panel: '#2A2E25',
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
    bg: '#1F1B1D',
    panel: '#2E272B',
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

/**
 * Token thiết kế "Đỏ nhung" (docs/adr/1000-giao-dien-do-nhung.md; prototype ở canvas "ViDub giao diện mới", trang
 * "Phương án 2 · Đỏ nhung"). Đây là nguồn duy nhất của màu, cỡ chữ, bo góc, bóng đổ, chuyển động:
 *
 * - `lightColor` / `darkColor`: mã màu thật cho giao diện sáng và tối (cùng bộ khoá).
 * - `color`: cùng bộ khoá nhưng giá trị là `var(--vd-color-*)`, nên style inline trong TS (`color.primary`) tự đổi
 *   theo giao diện sáng/tối. CSS Modules viết thẳng `var(--vd-color-primary)`.
 * - Theme Mantine (theme.ts) dựng từ mã màu thật; biến CSS do `cssVariablesResolver` đặt lên :root (phần không phụ
 *   thuộc giao diện) và lên `[data-mantine-color-scheme=light|dark]` (màu).
 *
 * Nguyên tắc phối màu: xám trung tính (zinc) cho nền, chữ, viền; đỏ nhung chỉ cho hành động chính và trạng thái
 * đang chọn (khoảng 10% diện tích); màu trạng thái mỗi loại một bộ nền nhạt / chữ / viền / chấm.
 */

export const lightColor = {
  /** Nút chính, liên kết, mục đang chọn. */
  primary: '#D7263D',
  /** Hover của nút chính, chữ trên nền primarySoft. */
  primaryDark: '#B01F33',
  /** Nền mục đang chọn (menu, thẻ chọn, avatar), nền bước đã xong. */
  primarySoft: '#FDF2F3',
  /** Viền của nút/khối nền primarySoft. */
  primaryBorder: '#F6C9CF',
  /** Viền focus, chữ nhấn trên nền tối. */
  primaryOnDark: '#F28B98',

  /** Chữ chính. */
  text: '#18181B',
  /** Chữ trên biểu đồ. */
  textChart: '#3F3F46',
  /** Chữ phụ: nhãn, mô tả, ngày giờ. */
  muted: '#52525B',
  /** Chữ mờ hơn: bước chưa tới, trạng thái chờ. */
  subtle: '#71717A',
  /** Placeholder, nút phân trang bị khoá. */
  placeholder: '#A1A1AA',
  /** Biểu tượng của nút bị khoá. */
  disabled: '#A1A1AA',

  /** Viền thẻ, đường kẻ đầu trang. */
  border: '#E4E4E7',
  /** Viền ô nhập, nút phụ, khung trống nét đứt. */
  borderStrong: '#D4D4D8',
  /** Đường kẻ giữa các dòng; nền nhóm nút segmented, rãnh thanh tiến độ. */
  divider: '#F1F1F3',
  /** Nền trang. */
  bg: '#F6F6F7',
  /** Nền thẻ, thanh trên cùng, thanh bên. */
  surface: '#FFFFFF',
  /** Nền phụ trong thẻ (ô lời gốc, hàng đang rê chuột). */
  surfaceAlt: '#FAFAFA',

  /** Nhãn trung tính (Đang xếp hàng, Đã huỷ, Sử dụng). */
  neutral: '#3F3F46',
  neutralSoft: '#F1F1F3',

  danger: '#B42318',
  dangerSoft: '#FEF3F2',
  dangerBorder: '#FECDCA',
  /** Viền nút "Huỷ lồng tiếng", "Xoá video" dạng viền. */
  dangerOutline: '#FDA29B',
  dangerDot: '#F04438',

  success: '#067647',
  successSoft: '#ECFDF3',
  successBorder: '#ABEFC6',
  successDot: '#17B26A',
  /** Nền dòng vừa thêm (Vừa nạp). */
  successRow: '#F6FEF9',

  warning: '#B54708',
  warningSoft: '#FFFAEB',
  warningBorder: '#FEDF89',
  warningDot: '#F79009',
  /** Màu "Chờ bạn duyệt" trên biểu đồ. */
  warningChart: '#F79009',

  /** Trạng thái đang chạy (Đang xử lý): xanh dương, tách khỏi màu đỏ thương hiệu và màu lỗi. */
  info: '#175CD3',
  infoSoft: '#EFF8FF',
  infoBorder: '#B2DDFF',
  infoDot: '#2E90FA',

  /** Dòng "Điều chỉnh" trong lịch sử credit (khu quản trị). */
  violet: '#5925DC',
  violetSoft: '#F4F3FF',
  violetBorder: '#D9D6FE',

  /** Nền khung video, ảnh thu nhỏ, dòng thời gian. */
  videoBg: '#0B0B0F',
  /** Lớp phủ sau hộp thoại. */
  overlay: 'rgba(9, 9, 11, 0.5)',
} as const;

export type ColorToken = keyof typeof lightColor;

export const darkColor: Record<ColorToken, string> = {
  primary: '#E5485C',
  primaryDark: '#F27A8A',
  primarySoft: '#3A161C',
  primaryBorder: '#6B2430',
  primaryOnDark: '#F28B98',

  text: '#F4F4F5',
  textChart: '#D4D4D8',
  muted: '#A1A1AA',
  subtle: '#8A8A93',
  placeholder: '#71717A',
  disabled: '#52525B',

  border: '#2E2E33',
  borderStrong: '#3F3F46',
  divider: '#232327',
  bg: '#0F0F12',
  surface: '#18181B',
  surfaceAlt: '#1F1F23',

  neutral: '#D4D4D8',
  neutralSoft: '#27272A',

  danger: '#FDA29B',
  dangerSoft: '#3A1715',
  dangerBorder: '#7A2E27',
  dangerOutline: '#B42318',
  dangerDot: '#F97066',

  success: '#75E0A7',
  successSoft: '#0F2A1E',
  successBorder: '#1D5B3E',
  successDot: '#47CD89',
  successRow: '#0F241B',

  warning: '#FEC84B',
  warningSoft: '#2E2208',
  warningBorder: '#6B4A0E',
  warningDot: '#FDB022',
  warningChart: '#FDB022',

  info: '#84CAFF',
  infoSoft: '#102A4C',
  infoBorder: '#1D4E89',
  infoDot: '#53B1FD',

  violet: '#BDB4FE',
  violetSoft: '#231C47',
  violetBorder: '#3E2E8A',

  videoBg: '#000000',
  overlay: 'rgba(0, 0, 0, 0.62)',
};

function kebab(name: string): string {
  return name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`).replace(/([a-z])(\d)/g, '$1-$2');
}

/** Tham chiếu biến CSS của màu, dùng trong style inline của TS: tự đổi theo giao diện sáng/tối. */
export const color = Object.fromEntries(
  Object.keys(lightColor).map((k) => [k, `var(--vd-color-${kebab(k)})`]),
) as Readonly<Record<ColorToken, string>>;

export const font = {
  body: "'Be Vietnam Pro', system-ui, sans-serif",
  /** Số, mã, thời lượng (5:12), khối "Chi tiết kỹ thuật". */
  mono: "'JetBrains Mono', ui-monospace, monospace",
} as const;

/** Cỡ chữ (px), thân trang 15px; trong JSX viết số trực tiếp, ví dụ `fz={15}`. */
export const fontSize = {
  /** Nhãn rất nhỏ, chú thích biểu đồ, huy hiệu. */
  xs: 12,
  /** Ngày giờ, mô tả phụ, lỗi của ô nhập. */
  sm: 13,
  /** Nhãn ô nhập, menu, nút nhỏ, ô bảng. */
  md14: 14,
  /** Chữ thân trang (mặc định). */
  md: 15,
  /** Tiêu đề thẻ video, nút lớn. */
  lg: 16,
  /** Tiêu đề mục (h2). */
  xl: 19,
  /** Tiêu đề hộp xử lý. */
  dialogTitle: 19,
  /** Tiêu đề trang (h1), dùng clamp(28px, 2.6vw, 39px). */
  h1: 35,
  /** Số lớn ở ô thống kê. */
  stat: 32,
} as const;

export const radius = {
  xs: 6,
  sm: 8,
  md: 12,
  lg: 14,
  xl: 18,
  dialog: 24,
  pill: 999,
} as const;

/** Bóng đổ trung tính, nhiều lớp mỏng (không phát sáng màu); giao diện tối dùng bộ đậm hơn. */
export const shadow = {
  /** Thẻ, khung bảng. */
  card: '0 1px 2px rgba(16, 24, 40, 0.05)',
  /** Mục đang chọn của nhóm nút segmented. */
  raised: '0 1px 2px rgba(16, 24, 40, 0.1), 0 1px 3px rgba(16, 24, 40, 0.06)',
  /** Thẻ khi rê chuột. */
  hover: '0 1px 2px rgba(16, 24, 40, 0.06), 0 12px 28px -8px rgba(16, 24, 40, 0.16)',
  /** Menu thả xuống (Lọc, Sắp xếp). */
  menu: '0 12px 28px -6px rgba(16, 24, 40, 0.16), 0 2px 6px rgba(16, 24, 40, 0.06)',
  /** Hộp xác nhận nổi dưới nút. */
  popover: '0 16px 36px -8px rgba(16, 24, 40, 0.2)',
  /** Hộp thoại giữa màn hình. */
  dialog: '0 24px 56px -12px rgba(16, 24, 40, 0.32)',
  /** Vòng focus của ô nhập, nút thả xuống đang mở. */
  focusRing: '0 0 0 4px color-mix(in oklab, var(--vd-color-primary) 18%, transparent)',
} as const;

const darkShadow: Record<keyof typeof shadow, string> = {
  card: '0 1px 2px rgba(0, 0, 0, 0.4)',
  raised: '0 1px 2px rgba(0, 0, 0, 0.5)',
  hover: '0 1px 2px rgba(0, 0, 0, 0.5), 0 14px 30px -8px rgba(0, 0, 0, 0.6)',
  menu: '0 14px 30px -6px rgba(0, 0, 0, 0.6), 0 0 0 1px rgba(255, 255, 255, 0.06)',
  popover: '0 18px 40px -8px rgba(0, 0, 0, 0.7)',
  dialog: '0 28px 60px -12px rgba(0, 0, 0, 0.75)',
  focusRing: '0 0 0 4px color-mix(in oklab, var(--vd-color-primary) 30%, transparent)',
};

/** Chuyển động: mọi thời lượng nhân với `--vd-motion-k` (1 = chuẩn); `prefers-reduced-motion` tắt hết. */
export const motion = {
  fast: '140ms',
  base: '220ms',
  slow: '360ms',
  ease: 'cubic-bezier(0.2, 0.8, 0.2, 1)',
  spring: 'cubic-bezier(0.34, 1.56, 0.64, 1)',
} as const;

export const layout = {
  /** Bề rộng tối đa nội dung khu người dùng. */
  userMaxWidth: 1400,
  /** Bề rộng tối đa nội dung khu quản trị. */
  adminMaxWidth: 1240,
  /** Thanh bên khu quản trị. */
  sidebarWidth: 280,
  /** Chiều cao tối thiểu thanh trên cùng. */
  topBarHeight: 76,
  /** Lề ngang của trang. */
  gutter: 'clamp(16px, 4vw, 40px)',
  /** Lề ngang khu quản trị. */
  adminGutter: 'clamp(16px, 4vw, 36px)',
} as const;

/** Bộ màu theo sắc thái cho banner, huy hiệu, chấm trạng thái. Giá trị là biến CSS (tự đổi theo giao diện). */
export interface ToneColors {
  /** Chữ và biểu tượng. */
  color: string;
  /** Nền nhạt. */
  bg: string;
  /** Viền banner. */
  border: string;
  /** Chấm trạng thái. */
  dot: string;
}

export const tone = {
  neutral: { color: color.neutral, bg: color.neutralSoft, border: color.border, dot: color.subtle },
  info: { color: color.info, bg: color.infoSoft, border: color.infoBorder, dot: color.infoDot },
  success: { color: color.success, bg: color.successSoft, border: color.successBorder, dot: color.successDot },
  warning: { color: color.warning, bg: color.warningSoft, border: color.warningBorder, dot: color.warningDot },
  danger: { color: color.danger, bg: color.dangerSoft, border: color.dangerBorder, dot: color.dangerDot },
  violet: { color: color.violet, bg: color.violetSoft, border: color.violetBorder, dot: color.violet },
} as const satisfies Record<string, ToneColors>;

export type Tone = keyof typeof tone;

/** Biến màu `--vd-color-*` cho một giao diện (đặt dưới `[data-mantine-color-scheme]`). */
export function colorVariables(scheme: 'light' | 'dark'): Record<string, string> {
  const palette = scheme === 'dark' ? darkColor : lightColor;
  const vars: Record<string, string> = {};
  for (const [name, value] of Object.entries(palette)) vars[`--vd-color-${kebab(name)}`] = value;
  const sh = scheme === 'dark' ? darkShadow : shadow;
  for (const [name, value] of Object.entries(sh)) vars[`--vd-shadow-${kebab(name)}`] = value;
  return vars;
}

/** Biến CSS `--vd-*` không phụ thuộc giao diện, đặt lên :root qua cssVariablesResolver. */
export function cssVariables(): Record<string, string> {
  const vars: Record<string, string> = {};
  for (const [name, value] of Object.entries(radius)) vars[`--vd-radius-${kebab(name)}`] = `${value}px`;
  for (const [name, value] of Object.entries(fontSize)) vars[`--vd-fz-${kebab(name)}`] = `${value}px`;
  for (const [name, value] of Object.entries(tone)) {
    vars[`--vd-tone-${name}-color`] = value.color;
    vars[`--vd-tone-${name}-bg`] = value.bg;
    vars[`--vd-tone-${name}-border`] = value.border;
    vars[`--vd-tone-${name}-dot`] = value.dot;
  }
  for (const [name, value] of Object.entries(motion)) vars[`--vd-motion-${kebab(name)}`] = value;
  vars['--vd-motion-k'] = '1';
  vars['--vd-gradient-brand'] =
    'linear-gradient(180deg, color-mix(in oklab, var(--vd-color-primary) 90%, #fff) 0%, var(--vd-color-primary) 60%, color-mix(in oklab, var(--vd-color-primary) 92%, #000) 100%)';
  vars['--vd-font-body'] = font.body;
  vars['--vd-font-mono'] = font.mono;
  vars['--vd-user-max-width'] = `${layout.userMaxWidth}px`;
  vars['--vd-admin-max-width'] = `${layout.adminMaxWidth}px`;
  vars['--vd-sidebar-width'] = `${layout.sidebarWidth}px`;
  vars['--vd-topbar-height'] = `${layout.topBarHeight}px`;
  vars['--vd-gutter'] = layout.gutter;
  vars['--vd-admin-gutter'] = layout.adminGutter;
  return vars;
}

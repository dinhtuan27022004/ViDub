/**
 * Token thiết kế lấy nguyên từ prototype (docs/prototype/project/*.dc.html, phong cách "Sáng gọn").
 * Đây là nguồn duy nhất: theme Mantine (theme.ts) dựng từ đây và mọi token được đưa thành biến CSS
 * `--vd-*` trên :root (xem cssVariables), nên CSS Modules viết `var(--vd-color-primary)`, còn code TS
 * dùng `color.primary`.
 */

export const color = {
  /** Nút chính, liên kết, mục đang chọn. */
  primary: '#2348C9',
  /** Hover của nút chính, chữ trên nền primarySoft. */
  primaryDark: '#1A3699',
  /** Nền mục đang chọn (menu, thanh bên), nền avatar, nền bước đã xong. */
  primarySoft: '#E8EDFC',
  /** Viền của nút/khối nền primarySoft. */
  primaryBorder: '#C9D4F6',
  /** Viền focus trên nền tối. */
  primaryOnDark: '#8EA6F5',

  /** Chữ chính. */
  text: '#14171C',
  /** Chữ trên biểu đồ. */
  textChart: '#3B4250',
  /** Chữ phụ: nhãn, mô tả, ngày giờ. */
  muted: '#5A6170',
  /** Chữ mờ hơn: bước chưa tới, trạng thái chờ. */
  subtle: '#7A808C',
  /** Placeholder, nút phân trang bị khoá. */
  placeholder: '#9AA1AD',
  /** Biểu tượng của nút bị khoá. */
  disabled: '#A3A9B4',

  /** Viền thẻ, đường kẻ đầu trang. */
  border: '#DDE1E7',
  /** Viền ô nhập, nút phụ, khung trống nét đứt. */
  borderStrong: '#B9C0CA',
  /** Đường kẻ giữa các dòng trong thẻ; nền nhóm nút dạng segmented, rãnh thanh tiến độ. */
  divider: '#EEF0F3',
  /** Nền trang. */
  bg: '#F5F6F8',
  /** Nền thẻ, thanh trên cùng, thanh bên. */
  surface: '#FFFFFF',

  /** Nhãn trung tính (Đang xếp hàng, Đã huỷ, Sử dụng). */
  neutral: '#4A5160',
  neutralSoft: '#EDEFF2',

  danger: '#B42318',
  dangerSoft: '#FDE8E7',
  dangerBorder: '#F5C2BE',
  /** Viền nút "Huỷ lồng tiếng", "Xoá video" dạng viền. */
  dangerOutline: '#E7A39C',
  dangerDot: '#D92D20',

  success: '#146C3A',
  successSoft: '#E3F4EA',
  successBorder: '#B6DEC5',
  successDot: '#1F9D55',
  /** Nền dòng vừa thêm (Vừa nạp). */
  successRow: '#F2FAF5',

  warning: '#8A4B00',
  warningSoft: '#FDF0DC',
  warningBorder: '#F1D29F',
  warningDot: '#B4540A',
  /** Màu "Chờ bạn duyệt" trên biểu đồ. */
  warningChart: '#D98A1F',

  /** Dòng "Điều chỉnh" trong lịch sử credit (khu quản trị). */
  violet: '#5B3CC4',
  violetSoft: '#EFEAFD',

  /** Nền khung video, ảnh thu nhỏ. */
  videoBg: '#111317',
  /** Lớp phủ sau hộp thoại. */
  overlay: 'rgba(20, 23, 28, 0.45)',
} as const;

export type ColorToken = keyof typeof color;

export const font = {
  body: "'Be Vietnam Pro', system-ui, sans-serif",
  /** Số, mã, thời lượng (5:12), khối "Chi tiết kỹ thuật". */
  mono: "'JetBrains Mono', ui-monospace, monospace",
} as const;

/** Cỡ chữ (px) dùng trong prototype; trong JSX viết số trực tiếp, ví dụ `fz={14}`. */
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
  xl: 18,
  /** Tiêu đề hộp xử lý. */
  dialogTitle: 19,
  /** Tiêu đề trang (h1), dùng clamp(22px, 2.2vw, 24px). */
  h1: 24,
  /** Số lớn ở ô thống kê. */
  stat: 28,
} as const;

export const radius = {
  xs: 4,
  sm: 6,
  md: 8,
  lg: 10,
  xl: 12,
  dialog: 16,
  pill: 999,
} as const;

export const shadow = {
  /** Thẻ, khung bảng. */
  card: '0 1px 2px rgba(20, 23, 28, 0.06)',
  /** Mục đang chọn của nhóm nút segmented. */
  raised: '0 1px 2px rgba(20, 23, 28, 0.12)',
  /** Thẻ khi rê chuột. */
  hover: '0 4px 14px rgba(20, 23, 28, 0.10)',
  /** Menu thả xuống (Lọc, Sắp xếp). */
  menu: '0 8px 24px rgba(20, 23, 28, 0.12), 0 1px 2px rgba(20, 23, 28, 0.06)',
  /** Hộp xác nhận nổi dưới nút. */
  popover: '0 12px 32px rgba(20, 23, 28, 0.16)',
  /** Hộp thoại giữa màn hình. */
  dialog: '0 16px 48px rgba(20, 23, 28, 0.24)',
  /** Vòng focus của ô nhập, nút thả xuống đang mở. */
  focusRing: '0 0 0 3px #E8EDFC',
} as const;

export const layout = {
  /** Bề rộng tối đa nội dung khu người dùng. */
  userMaxWidth: 1320,
  /** Bề rộng tối đa nội dung khu quản trị. */
  adminMaxWidth: 1200,
  /** Thanh bên khu quản trị. */
  sidebarWidth: 256,
  /** Chiều cao tối thiểu thanh trên cùng. */
  topBarHeight: 64,
  /** Lề ngang của trang. */
  gutter: 'clamp(16px, 4vw, 24px)',
  /** Lề ngang khu quản trị. */
  adminGutter: 'clamp(16px, 4vw, 32px)',
} as const;

/** Bộ màu theo sắc thái cho banner, huy hiệu, chấm trạng thái (TONE của prototype). */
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
  info: { color: color.primaryDark, bg: color.primarySoft, border: color.primaryBorder, dot: color.primary },
  success: { color: color.success, bg: color.successSoft, border: color.successBorder, dot: color.successDot },
  warning: { color: color.warning, bg: color.warningSoft, border: color.warningBorder, dot: color.warningDot },
  danger: { color: color.danger, bg: color.dangerSoft, border: color.dangerBorder, dot: color.danger },
  violet: { color: color.violet, bg: color.violetSoft, border: '#D5CBF6', dot: color.violet },
} as const satisfies Record<string, ToneColors>;

export type Tone = keyof typeof tone;

function kebab(name: string): string {
  return name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`).replace(/([a-z])(\d)/g, '$1-$2');
}

/** Biến CSS `--vd-*` đưa lên :root qua cssVariablesResolver của MantineProvider. */
export function cssVariables(): Record<string, string> {
  const vars: Record<string, string> = {};
  for (const [name, value] of Object.entries(color)) vars[`--vd-color-${kebab(name)}`] = value;
  for (const [name, value] of Object.entries(radius)) vars[`--vd-radius-${kebab(name)}`] = `${value}px`;
  for (const [name, value] of Object.entries(shadow)) vars[`--vd-shadow-${kebab(name)}`] = value;
  for (const [name, value] of Object.entries(fontSize)) vars[`--vd-fz-${kebab(name)}`] = `${value}px`;
  for (const [name, value] of Object.entries(tone)) {
    vars[`--vd-tone-${name}-color`] = value.color;
    vars[`--vd-tone-${name}-bg`] = value.bg;
    vars[`--vd-tone-${name}-border`] = value.border;
    vars[`--vd-tone-${name}-dot`] = value.dot;
  }
  vars['--vd-font-body'] = font.body;
  vars['--vd-font-mono'] = font.mono;
  vars['--vd-user-max-width'] = `${layout.userMaxWidth}px`;
  vars['--vd-admin-max-width'] = `${layout.adminMaxWidth}px`;
  vars['--vd-sidebar-width'] = `${layout.sidebarWidth}px`;
  vars['--vd-gutter'] = layout.gutter;
  vars['--vd-admin-gutter'] = layout.adminGutter;
  return vars;
}

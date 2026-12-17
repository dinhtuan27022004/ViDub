/**
 * Định dạng hiển thị theo tiếng Việt và giờ Asia/Ho_Chi_Minh, đúng cách prototype ghi:
 * tiền 99.000đ, số 3.120, credit "6 credit" hoặc "+10"/"−6", thời lượng 5:12, ngày 07/10/2026 13:02,
 * "Hôm nay, 14:05", "Còn khoảng 3 phút".
 */

/** Múi giờ hiển thị: "hôm nay", "tháng này" và lọc from/to đều tính theo giờ Việt Nam. */
export const APP_TIME_ZONE = 'Asia/Ho_Chi_Minh';

/** Dấu trừ dùng khi hiển thị số âm (U+2212), như "−6" trong lịch sử credit. */
export const MINUS = '−';

function groupThousands(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

/**
 * Số theo kiểu Việt Nam: nhóm nghìn bằng dấu chấm, phần thập phân bằng dấu phẩy.
 * `formatNumber(3120)` → "3.120", `formatNumber(48.6, 1)` → "48,6".
 */
export function formatNumber(value: number, fractionDigits = 0): string {
  if (!Number.isFinite(value)) return '—';
  const negative = value < 0;
  const fixed = Math.abs(value).toFixed(fractionDigits);
  const [intPart = '0', fracPart] = fixed.split('.');
  const body = fracPart ? `${groupThousands(intPart)},${fracPart}` : groupThousands(intPart);
  return negative && Number(fixed) !== 0 ? `${MINUS}${body}` : body;
}

/** Tiền đồng: `formatMoney(279000)` → "279.000đ". Trường tiền của API kết thúc bằng `_vnd`. */
export function formatMoney(vnd: number): string {
  return `${formatNumber(Math.round(vnd))}đ`;
}

export interface CreditFormatOptions {
  /** Ghi "Miễn phí" khi bằng 0 (chi phí lồng lại, tạo lại video sau khi sửa). */
  freeWhenZero?: boolean;
}

/** Số credit kèm đơn vị: "6 credit", "1.250 credit"; 0 có thể ghi "Miễn phí". */
export function formatCredits(credits: number, options: CreditFormatOptions = {}): string {
  if (credits === 0 && options.freeWhenZero) return 'Miễn phí';
  return `${formatNumber(credits)} credit`;
}

/** Biến động credit có dấu: "+10", "−6", "0" (cột Credit của lịch sử). */
export function formatCreditDelta(credits: number): string {
  if (credits > 0) return `+${formatNumber(credits)}`;
  if (credits < 0) return `${MINUS}${formatNumber(-credits)}`;
  return '0';
}

/**
 * Thời lượng video dạng m:ss (5:12), từ 1 giờ trở lên h:mm:ss. Làm tròn xuống tới giây như prototype.
 */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0) return '0:00';
  const total = Math.floor(seconds + 1e-6);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const ss = String(s).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
}

/** Số phút ước lượng (làm tròn lên, ít nhất 1) như "khoảng 3 phút". */
export function aboutMinutes(seconds: number): number {
  return Math.max(1, Math.ceil(seconds / 60 - 0.2));
}

/** Thời gian còn lại: "Còn chưa tới 1 phút" hoặc "Còn khoảng 3 phút". */
export function formatRemaining(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 60) return 'Còn chưa tới 1 phút';
  return `Còn khoảng ${aboutMinutes(seconds)} phút`;
}

/** Dung lượng file theo đơn vị 1024: "48,6 MB", "512 KB", "46 MB". */
export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${formatNumber(bytes)} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const rounded = Number(value.toFixed(value >= 100 ? 0 : 1));
  return `${formatNumber(rounded, Number.isInteger(rounded) ? 0 : 1)} ${units[unit] ?? 'TB'}`;
}

/** Phần trăm từ tỉ lệ 0–1: `formatPercent(0.62)` → "62%". */
export function formatPercent(fraction: number): string {
  if (!Number.isFinite(fraction)) return '0%';
  return `${Math.round(Math.min(1, Math.max(0, fraction)) * 100)}%`;
}

/* ------------------------------------------------------------------ ngày giờ */

interface ZonedParts {
  year: string;
  month: string;
  day: string;
  hour: string;
  minute: string;
  second: string;
}

const partsFormatter = new Intl.DateTimeFormat('en-GB', {
  timeZone: APP_TIME_ZONE,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
});

function toDate(value: string | number | Date): Date | null {
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

function zonedParts(date: Date): ZonedParts {
  const out: ZonedParts = { year: '', month: '', day: '', hour: '', minute: '', second: '' };
  for (const part of partsFormatter.formatToParts(date)) {
    if (part.type in out) out[part.type as keyof ZonedParts] = part.value;
  }
  return out;
}

/** Ngày theo giờ Việt Nam dạng 2026-10-07 (tham số from/to của API, so "hôm nay"). */
export function toZonedIsoDate(value: string | number | Date): string {
  const date = toDate(value);
  if (!date) return '';
  const p = zonedParts(date);
  return `${p.year}-${p.month}-${p.day}`;
}

/** "07/10/2026" */
export function formatDate(value: string | number | Date): string {
  const date = toDate(value);
  if (!date) return '—';
  const p = zonedParts(date);
  return `${p.day}/${p.month}/${p.year}`;
}

/** "07/10" */
export function formatShortDate(value: string | number | Date): string {
  const date = toDate(value);
  if (!date) return '—';
  const p = zonedParts(date);
  return `${p.day}/${p.month}`;
}

/** "13:02" */
export function formatTime(value: string | number | Date): string {
  const date = toDate(value);
  if (!date) return '—';
  const p = zonedParts(date);
  return `${p.hour}:${p.minute}`;
}

/** "07/10/2026 13:02" */
export function formatDateTime(value: string | number | Date): string {
  const date = toDate(value);
  if (!date) return '—';
  return `${formatDate(date)} ${formatTime(date)}`;
}

/** "07/10 lúc 13:02" (ngày tạo trên thẻ dự án). */
export function formatDayAtTime(value: string | number | Date): string {
  const date = toDate(value);
  if (!date) return '—';
  return `${formatShortDate(date)} lúc ${formatTime(date)}`;
}

function shiftDays(isoDate: string, days: number): string {
  const [y, m, d] = isoDate.split('-').map(Number);
  const utc = new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, (d ?? 1) + days));
  return utc.toISOString().slice(0, 10);
}

/** "Hôm nay, 14:05" / "Hôm qua, 22:40" / "06/10, 15:12" theo giờ Việt Nam. */
export function formatDayTime(value: string | number | Date, now: Date = new Date()): string {
  const date = toDate(value);
  if (!date) return '—';
  const day = toZonedIsoDate(date);
  const today = toZonedIsoDate(now);
  const time = formatTime(date);
  if (day === today) return `Hôm nay, ${time}`;
  if (day === shiftDays(today, -1)) return `Hôm qua, ${time}`;
  return `${formatShortDate(date)}, ${time}`;
}

/**
 * Thời điểm tương đối: "Vừa xong", "15 giây trước", "3 phút trước", "2 giờ trước", quá một ngày thì
 * như {@link formatDayTime}.
 */
export function formatRelativeTime(value: string | number | Date, now: Date = new Date()): string {
  const date = toDate(value);
  if (!date) return '—';
  const diff = Math.floor((now.getTime() - date.getTime()) / 1000);
  if (diff < 5) return 'Vừa xong';
  if (diff < 60) return `${diff} giây trước`;
  if (diff < 3600) return `${Math.floor(diff / 60)} phút trước`;
  if (diff < 24 * 3600) return `${Math.floor(diff / 3600)} giờ trước`;
  return formatDayTime(date, now);
}

/* ------------------------------------------------------------------ chữ */

/**
 * Chữ viết tắt cho avatar: chữ đầu của từ đầu và từ cuối ("Minh Anh" → "MA", "Quản trị viên" → "QV"); bỏ dấu câu
 * ở đầu mỗi từ để "Nhân vật 1 (clip_29m13)" ra "NC", không ra "N(".
 */
export function initials(name: string | null | undefined): string {
  const words = (name ?? '')
    .trim()
    .split(/\s+/)
    .map((w) => w.replace(/^[^\p{L}\p{N}]+/u, ''))
    .filter(Boolean);
  const first = words[0];
  if (!first) return '?';
  const last = words[words.length - 1];
  if (words.length === 1 || !last) return Array.from(first).slice(0, 2).join('').toLocaleUpperCase('vi');
  return `${Array.from(first)[0] ?? ''}${Array.from(last)[0] ?? ''}`.toLocaleUpperCase('vi');
}

/**
 * Bỏ dấu, chữ thường, gộp _ . - thành khoảng trắng để tìm kiếm phía trình duyệt:
 * "phim mau" khớp "Phim mẫu 01" và "phim_mau_01.mp4".
 */
export function foldText(text: string | null | undefined): string {
  return (text ?? '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .replace(/[_.-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .toLowerCase()
    .trim();
}

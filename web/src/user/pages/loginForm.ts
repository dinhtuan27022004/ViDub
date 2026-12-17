/**
 * Logic thuần của trang /login (prototype Login.dc.html): kiểm tra email, độ mạnh mật khẩu, câu báo lỗi của
 * từng ô và thời gian chờ khi bị tạm dừng đăng nhập (429 RATE_LIMITED).
 */
import { ApiError } from '@/api/client';

/** Mật khẩu tối thiểu 8, tối đa 128 ký tự (422 WEAK_PASSWORD). */
export const MIN_PASSWORD = 8;
export const MAX_PASSWORD = 128;
/** Tên hiện trên tài khoản: không rỗng, tối đa 60 ký tự. */
export const MAX_DISPLAY_NAME = 60;
/** Số credit tặng khi đăng ký nếu chưa đọc được cài đặt giá (pricing.signup_bonus). */
export const DEFAULT_SIGNUP_BONUS = 10;
/** Thời gian tạm dừng khi máy chủ không ghi retry_after. */
export const DEFAULT_LOCK_SECONDS = 60;

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function isValidEmail(value: string): boolean {
  return EMAIL_RE.test(value.trim());
}

export const EMAIL_FORMAT_ERROR = 'Email này chưa đúng dạng, ví dụ: ten@example.com.';

/** Lỗi của ô Email; `emptyMessage` theo form ("để đăng nhập", "để tạo tài khoản"). */
export function emailError(value: string, emptyMessage: string): string {
  const trimmed = value.trim();
  if (trimmed === '') return emptyMessage;
  if (!isValidEmail(trimmed)) return EMAIL_FORMAT_ERROR;
  return '';
}

/** Lỗi của ô mật khẩu mới (đăng ký, đặt lại mật khẩu). */
export function newPasswordError(value: string): string {
  if (value.length < MIN_PASSWORD) return 'Mật khẩu cần ít nhất 8 ký tự.';
  if (value.length > MAX_PASSWORD) return 'Mật khẩu dài tối đa 128 ký tự.';
  return '';
}

/**
 * Câu cho 422 WEAK_PASSWORD: máy chủ từ chối khi dưới 8, trên 128 ký tự hoặc trùng email.
 */
export function weakPasswordMessage(password: string): string {
  return newPasswordError(password) || 'Mật khẩu cần khác email của bạn.';
}

export type StrengthLevel = 0 | 1 | 2 | 3;

export interface PasswordStrength {
  /** Số vạch đang sáng (0 khi ô trống). */
  level: StrengthLevel;
  /** "Còn ngắn", "Dùng được", "Mạnh"; rỗng khi ô trống. */
  label: string;
  /** Câu gợi ý cạnh thanh. */
  hint: string;
}

/** Độ mạnh mật khẩu 3 vạch, luôn kèm chữ (chữ cái tiếng Việt có dấu không bị tính là ký hiệu). */
export function passwordStrength(password: string): PasswordStrength {
  const length = Array.from(password).length;
  if (length === 0) return { level: 0, label: '', hint: 'Ít nhất 8 ký tự.' };
  if (length < MIN_PASSWORD) {
    return { level: 1, label: 'Còn ngắn', hint: `Thêm ${MIN_PASSWORD - length} ký tự nữa.` };
  }
  const hasLetter = /\p{L}/u.test(password);
  const hasNumber = /\p{N}/u.test(password);
  const hasSymbol = /[^\p{L}\p{N}]/u.test(password);
  const kinds = [hasLetter, hasNumber, hasSymbol].filter(Boolean).length;
  if (length >= 12 || kinds >= 3) return { level: 3, label: 'Mạnh', hint: 'Mật khẩu tốt.' };
  const hint = hasNumber
    ? 'Thêm một ký hiệu như ! hoặc # để mạnh hơn.'
    : hasSymbol
      ? 'Thêm một chữ số để mạnh hơn.'
      : 'Thêm số hoặc ký hiệu để mạnh hơn.';
  return { level: 2, label: 'Dùng được', hint };
}

/** Số giây phải chờ của lỗi 429 (mặc định 60 giây khi máy chủ không ghi). */
export function lockSeconds(error: unknown): number {
  if (error instanceof ApiError && error.retryAfter !== null && error.retryAfter > 0) {
    return Math.ceil(error.retryAfter);
  }
  return DEFAULT_LOCK_SECONDS;
}

/** "1 phút", "2 phút", "45 giây", "1 phút 30 giây". */
export function formatWait(seconds: number): string {
  const total = Math.max(0, Math.ceil(seconds));
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  if (minutes === 0) return `${rest} giây`;
  return rest === 0 ? `${minutes} phút` : `${minutes} phút ${rest} giây`;
}

/** Số giây còn lại tới `until` (ms), làm tròn lên. */
export function secondsLeft(until: number, now: number): number {
  return Math.max(0, Math.ceil((until - now) / 1000));
}

/** Tham số của link trong thư đặt lại mật khẩu: /login?reset=<token>. */
export const RESET_PARAM = 'reset';
/** /login?tab=signup mở thẳng tab Tạo tài khoản. */
export const TAB_PARAM = 'tab';

/** Trang đăng nhập mở sẵn tab Tạo tài khoản (nút Dùng thử của trang giới thiệu). */
export function signupPath(loginPath: string): string {
  return `${loginPath}?${TAB_PARAM}=signup`;
}

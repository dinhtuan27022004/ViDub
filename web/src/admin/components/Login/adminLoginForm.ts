/**
 * Logic thuần của form Đăng nhập quản trị (prototype AdminLogin.dc.html, hợp đồng POST /api/v1/admin/auth/login):
 * kiểm tra ô, giữ mã xác thực chỉ gồm 6 chữ số, đổi lỗi của máy chủ thành câu của từng ô, đếm số lần thử còn lại
 * trước khi bị tạm dừng 1 phút.
 */
import { ApiError } from '@/api/client';

/** Sai liên tiếp 3 lần (mật khẩu hoặc mã) cùng email thì máy chủ trả 429 và tạm dừng 1 phút. */
export const MAX_TRIES = 3;
/** Số giây tạm dừng khi máy chủ không ghi retry_after. */
export const DEFAULT_LOCK_SECONDS = 60;
export const CODE_LENGTH = 6;

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export type EmailIssue = '' | 'empty' | 'format' | 'not_admin';
export type PasswordIssue = '' | 'empty' | 'wrong';
export type CodeIssue = '' | 'empty' | 'short' | 'wrong';

export interface AdminLoginValues {
  email: string;
  password: string;
  code: string;
}

export interface AdminLoginIssues {
  email: EmailIssue;
  password: PasswordIssue;
  code: CodeIssue;
}

export const NO_ISSUES: AdminLoginIssues = { email: '', password: '', code: '' };

/** Giữ lại chữ số, tối đa 6 (dán "204 816" vẫn được). */
export function sanitizeCode(raw: string): string {
  return raw.replace(/\D/g, '').slice(0, CODE_LENGTH);
}

/** Kiểm tra trước khi gửi: ô trống, email sai dạng, mã chưa đủ 6 số. */
export function validateAdminLogin(values: AdminLoginValues): AdminLoginIssues {
  const email = values.email.trim();
  return {
    email: email === '' ? 'empty' : EMAIL_RE.test(email) ? '' : 'format',
    password: values.password === '' ? 'empty' : '',
    code: values.code === '' ? 'empty' : values.code.length < CODE_LENGTH ? 'short' : '',
  };
}

export function hasIssues(issues: AdminLoginIssues): boolean {
  return issues.email !== '' || issues.password !== '' || issues.code !== '';
}

export function emailMessage(issue: EmailIssue): string {
  switch (issue) {
    case 'empty':
      return 'Bạn nhập email quản trị để đăng nhập nhé.';
    case 'format':
      return 'Email này chưa đúng dạng, ví dụ: ten@example.com.';
    case 'not_admin':
      return 'Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.';
    case '':
      return '';
  }
}

/** Sai mật khẩu: máy chủ trả câu chung cho email hoặc mật khẩu nên không lộ email nào có tài khoản. */
export function passwordMessage(issue: PasswordIssue): string {
  switch (issue) {
    case 'empty':
      return 'Bạn nhập mật khẩu để đăng nhập nhé.';
    case 'wrong':
      return 'Email hoặc mật khẩu chưa đúng. Bạn kiểm tra lại rồi thử lần nữa.';
    case '':
      return '';
  }
}

export function codeMessage(issue: CodeIssue, code: string): string {
  switch (issue) {
    case 'empty':
      return 'Bạn nhập mã xác thực 6 số trong ứng dụng trên điện thoại nhé.';
    case 'short':
      return `Mã còn thiếu ${CODE_LENGTH - code.length} số, bạn nhập đủ 6 số nhé.`;
    case 'wrong':
      return 'Mã xác thực chưa đúng hoặc đã hết hạn. Bạn nhập mã mới đang hiện trong ứng dụng nhé.';
    case '':
      return '';
  }
}

/** Lỗi chung của form (không gắn vào ô nào). */
export interface FormNotice {
  title: string;
  text: string;
}

/** Kết quả đọc một lỗi của POST /admin/auth/login. */
export type LoginFailure =
  | { kind: 'field'; issues: AdminLoginIssues; countsAsFailure: boolean }
  | { kind: 'locked'; seconds: number }
  | { kind: 'notice'; notice: FormNotice };

function lockSeconds(error: ApiError): number {
  if (error.retryAfter !== null && error.retryAfter > 0) return Math.ceil(error.retryAfter);
  const fromDetails = error.details.retry_after;
  if (typeof fromDetails === 'number' && fromDetails > 0) return Math.ceil(fromDetails);
  return DEFAULT_LOCK_SECONDS;
}

/** Trường của 400 VALIDATION_ERROR (details.field hoặc details.fields) đổi sang ô của form. */
function validationIssues(error: ApiError): AdminLoginIssues {
  const fields = new Set([error.field, ...error.fields.map((f) => f.field)].filter((f): f is string => Boolean(f)));
  const has = (name: string) => [...fields].some((f) => f === name || f.endsWith(`.${name}`));
  const issues: AdminLoginIssues = {
    email: has('email') ? 'format' : '',
    password: has('password') ? 'empty' : '',
    code: has('otp_code') ? 'short' : '',
  };
  return hasIssues(issues) ? issues : { ...NO_ISSUES, code: 'short' };
}

/** Đổi lỗi của máy chủ thành việc form cần làm. Không bao giờ hiện mã lỗi hay message thô. */
export function readLoginFailure(error: unknown): LoginFailure {
  if (!(error instanceof ApiError)) {
    return { kind: 'notice', notice: { title: 'Chưa đăng nhập được', text: 'Bạn thử lại sau ít phút nhé.' } };
  }
  switch (error.code) {
    case 'INVALID_CREDENTIALS':
      return { kind: 'field', issues: { ...NO_ISSUES, password: 'wrong' }, countsAsFailure: true };
    case 'TOTP_INVALID':
      return { kind: 'field', issues: { ...NO_ISSUES, code: 'wrong' }, countsAsFailure: true };
    case 'RATE_LIMITED':
      return { kind: 'locked', seconds: lockSeconds(error) };
    case 'VALIDATION_ERROR':
      return { kind: 'field', issues: validationIssues(error), countsAsFailure: false };
    case 'FORBIDDEN':
      return { kind: 'field', issues: { ...NO_ISSUES, email: 'not_admin' }, countsAsFailure: false };
    case 'ACCOUNT_LOCKED':
      return {
        kind: 'notice',
        notice: {
          title: 'Tài khoản quản trị này đang bị khoá',
          text: 'Bạn nhờ trưởng nhóm kiểm tra và mở khoá tài khoản rồi đăng nhập lại nhé.',
        },
      };
    case 'TOTP_REQUIRED':
      return {
        kind: 'notice',
        notice: {
          title: 'Tài khoản này chưa cài mã xác thực',
          text: 'Bạn nhờ trưởng nhóm thiết lập mã xác thực cho tài khoản của bạn, rồi đăng nhập như bình thường.',
        },
      };
    default:
      if (error.status === 0) {
        return {
          kind: 'notice',
          notice: { title: 'Mất kết nối', text: 'Bạn kiểm tra kết nối mạng rồi thử lại nhé.' },
        };
      }
      return {
        kind: 'notice',
        notice: { title: 'Hệ thống đang gặp trục trặc', text: 'Bạn thử lại sau ít phút nhé.' },
      };
  }
}

/** Câu dưới nút "Vào khu quản trị". */
export function loginNote(state: { locked: boolean; checking: boolean; fails: number }): {
  text: string;
  warn: boolean;
} {
  if (state.locked) {
    return {
      text: 'Trong lúc chờ, bạn có thể xem mục “Quên mật khẩu?” hoặc “Không lấy được mã?” ở trên.',
      warn: false,
    };
  }
  if (state.checking) return { text: 'Đang kiểm tra thông tin đăng nhập.', warn: false };
  if (state.fails > 0) {
    const left = Math.max(1, MAX_TRIES - state.fails);
    return {
      text: `Còn ${left} lần thử. Sau 3 lần chưa đúng liên tiếp, đăng nhập tạm dừng 1 phút.`,
      warn: true,
    };
  }
  return { text: 'Phiên đăng nhập quản trị kéo dài 8 giờ, hết giờ bạn đăng nhập lại.', warn: false };
}

/** Số giây còn lại tới `until` (ms), làm tròn lên. */
export function secondsLeft(until: number, now: number): number {
  return Math.max(0, Math.ceil((until - now) / 1000));
}

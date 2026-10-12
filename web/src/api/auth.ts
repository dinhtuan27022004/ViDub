/**
 * Gọi API đăng nhập, đăng ký, đăng xuất của ứng dụng người dùng. Không tự chuyển trang khi 401 vì đây là lỗi
 * của form (INVALID_CREDENTIALS). Phần của khu quản trị nằm ở admin.ts để không vào bundle người dùng.
 */
import { api } from './client';
import type { LoginResponse, Me } from './types';

export interface LoginBody {
  email: string;
  password: string;
  /** Ô "Ghi nhớ tôi trên máy này trong 7 ngày". */
  remember_me: boolean;
}

export interface RegisterBody {
  email: string;
  password: string;
  display_name: string;
  /** Ô "Tôi đồng ý với điều khoản sử dụng". */
  accept_terms: true;
}

export function login(body: LoginBody): Promise<LoginResponse> {
  return api.post<LoginResponse>('/auth/login', body, { skipAuthRedirect: true });
}

export function register(body: RegisterBody): Promise<Omit<Me, 'email_verified'>> {
  return api.post<Omit<Me, 'email_verified'>>('/auth/register', body, { skipAuthRedirect: true });
}

/** 204 kể cả khi phiên đã hết hạn. */
export async function logout(): Promise<void> {
  await api.post<unknown>('/auth/logout', undefined, { skipAuthRedirect: true });
}

/** 202 với cùng một câu dù email có tài khoản hay không. */
export interface PasswordResetRequestResponse {
  message: string;
}

/** Gửi thư đặt lại mật khẩu (link mở /login?reset=<token>, dùng một lần trong 30 phút). */
export function requestPasswordReset(email: string): Promise<PasswordResetRequestResponse> {
  return api.post<PasswordResetRequestResponse>('/auth/password-reset/request', { email }, { skipAuthRedirect: true });
}

/** Đặt mật khẩu mới bằng token trong thư (204); không tự đăng nhập. 410 TOKEN_INVALID, 422 WEAK_PASSWORD. */
export async function confirmPasswordReset(token: string, newPassword: string): Promise<void> {
  await api.post<unknown>(
    '/auth/password-reset/confirm',
    { token, new_password: newPassword },
    { skipAuthRedirect: true },
  );
}

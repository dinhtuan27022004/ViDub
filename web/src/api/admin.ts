/**
 * API riêng của khu quản trị (đăng nhập có mã 6 số, phiên admin_session). Chỉ src/admin import file này nên nó
 * nằm trong chunk "admin", không vào bundle của người dùng.
 */
import { queryOptions } from '@tanstack/react-query';

import { api } from './client';
import { qk } from './queryKeys';
import type { AdminMe } from './types';

export interface AdminLoginBody {
  email: string;
  password: string;
  /** Mã xác thực 6 số. */
  otp_code: string;
}

/** POST /api/v1/admin/auth/login: 401 INVALID_CREDENTIALS, TOTP_REQUIRED, TOTP_INVALID là lỗi của form. */
export function adminLogin(body: AdminLoginBody): Promise<AdminMe> {
  return api.post<AdminMe>('/admin/auth/login', body, { skipAuthRedirect: true });
}

/** POST /api/v1/admin/auth/logout (204 kể cả khi phiên đã hết hạn). */
export async function adminLogout(): Promise<void> {
  await api.post<unknown>('/admin/auth/logout', undefined, { skipAuthRedirect: true });
}

/** Phiên quản trị; 401 hoặc 403 thì guard RequireAdmin đưa sang /admin/login. */
export const adminMeQuery = () =>
  queryOptions({
    queryKey: qk.admin.me(),
    queryFn: ({ signal }) => api.get<AdminMe>('/admin/auth/me', { signal, skipAuthRedirect: true }),
    staleTime: 60_000,
  });

/**
 * API riêng của khu quản trị (đăng nhập có mã 6 số, phiên admin_session). Chỉ src/admin import file này nên nó
 * nằm trong chunk "admin", không vào bundle của người dùng.
 *
 * Kiểu lấy thẳng từ OpenAPI (`ApiSchemas`), tên trường đúng hợp đồng (docs/spec/06-hợp-đồng-api--02-endpoint.md,
 * mục /api/v1/admin/*).
 */
import { keepPreviousData, queryOptions } from '@tanstack/react-query';

import { api, apiPath, request } from './client';
import { qk, type AdminJobListParams, type AdminUserListParams } from './queryKeys';
import type { AdminMe, ApiSchemas, LedgerParams, Paginated } from './types';

/* ------------------------------------------------------------------ đăng nhập */

export interface AdminLoginBody {
  email: string;
  password: string;
  /** Mã xác thực 6 số. */
  otp_code: string;
}

export type AdminLoginResponse = ApiSchemas['AdminLoginResponse'];

/**
 * POST /api/v1/admin/auth/login: 401 INVALID_CREDENTIALS, TOTP_REQUIRED, TOTP_INVALID; 403 FORBIDDEN (not_admin),
 * ACCOUNT_LOCKED; 429 RATE_LIMITED là lỗi của form nên không tự chuyển trang.
 */
export function adminLogin(body: AdminLoginBody): Promise<AdminLoginResponse> {
  return api.post<AdminLoginResponse>('/admin/auth/login', body, { skipAuthRedirect: true });
}

/** POST /api/v1/admin/auth/logout (204 kể cả khi phiên đã hết hạn). */
export async function adminLogout(): Promise<void> {
  await api.post<unknown>('/admin/auth/logout', undefined, { skipAuthRedirect: true });
}

/** Phiên quản trị; 401 thì guard RequireAdmin đưa sang /admin/login, 403 thì báo chưa có quyền. */
export const adminMeQuery = () =>
  queryOptions({
    queryKey: qk.admin.me(),
    queryFn: ({ signal }) => api.get<AdminMe>('/admin/auth/me', { signal, skipAuthRedirect: true }),
    staleTime: 60_000,
  });

/* ------------------------------------------------------------------ Tổng quan */

export type AdminStatsRange = '7d' | '14d' | '30d';
export type AdminStats = ApiSchemas['AdminStatsResponse'];
export type AdminStatsOrder = ApiSchemas['StatsRecentOrder'];
export type AdminStatsIncident = ApiSchemas['StatsIncident'];
export type OrderStatus = AdminStatsOrder['status'];

/** GET /api/v1/admin/stats?range= */
export const adminStatsQuery = (range: AdminStatsRange) =>
  queryOptions({
    queryKey: qk.admin.stats(range),
    queryFn: ({ signal }) => api.get<AdminStats>('/admin/stats', { signal, query: { range } }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });

export type SystemStatus = ApiSchemas['SystemStatusResponse'];

/** GET /api/v1/system/status: Tổng quan chỉ đọc máy xử lý chính đang làm gì; không tự thử lại khi lỗi. */
export const adminSystemStatusQuery = () =>
  queryOptions({
    queryKey: qk.admin.system.status(),
    queryFn: ({ signal }) => api.get<SystemStatus>('/system/status', { signal }),
    refetchInterval: 30_000,
    retry: false,
  });

/* ------------------------------------------------------------------ Người dùng */

export type AdminUserListItem = ApiSchemas['AdminUserListItem'];
export type AdminUserPage = Paginated<AdminUserListItem>;
export type AdminUserDetail = ApiSchemas['AdminUserDetailResponse'];
export type AdminUserLock = ApiSchemas['AdminUserLock'];
export type AdminLedgerItem = ApiSchemas['AdminLedgerItem'];
export type AdminLedgerPage = Paginated<AdminLedgerItem>;
export type AdminJobItem = ApiSchemas['AdminJobItem'];
export type AdminJobPage = Paginated<AdminJobItem>;
export type CreditAdjustResponse = ApiSchemas['CreditAdjustResponse'];
export type UserLockState = ApiSchemas['UserLockStateResponse'];
export type AdminTransactions = ApiSchemas['TransactionsResponse'];
export type AdminTransactionItem = ApiSchemas['TransactionItem'];

/** Cách sắp xếp danh sách người dùng (luôn giảm dần, ADR 0605). */
export type AdminUserSort = 'last_active_at' | 'created_at' | 'balance' | 'jobs';
export type AdminUserStatusFilter = 'active' | 'locked';

export interface AdminUsersParams extends AdminUserListParams {
  status?: AdminUserStatusFilter;
  sort?: AdminUserSort;
}

/** GET /api/v1/admin/users?q=&status=&sort=&page=&page_size= */
export const adminUsersQuery = (params: AdminUsersParams = {}) =>
  queryOptions({
    queryKey: qk.admin.users.list(params),
    queryFn: ({ signal }) =>
      api.get<AdminUserPage>('/admin/users', {
        signal,
        query: {
          q: params.q,
          status: params.status,
          sort: params.sort,
          page: params.page,
          page_size: params.page_size,
        },
      }),
    placeholderData: keepPreviousData,
  });

/** GET /api/v1/admin/users/{user_id} */
export const adminUserQuery = (userId: string) =>
  queryOptions({
    queryKey: qk.admin.users.detail(userId),
    queryFn: ({ signal }) => api.get<AdminUserDetail>(apiPath`/admin/users/${userId}`, { signal }),
  });

/** GET /api/v1/admin/users/{user_id}/ledger (cùng dạng /credits/ledger, thêm actor). */
export const adminUserLedgerQuery = (userId: string, params: LedgerParams = {}) =>
  queryOptions({
    queryKey: qk.admin.users.ledger(userId, params),
    queryFn: ({ signal }) =>
      api.get<AdminLedgerPage>(apiPath`/admin/users/${userId}/ledger`, {
        signal,
        query: {
          category: params.category,
          from: params.from,
          to: params.to,
          page: params.page,
          page_size: params.page_size,
        },
      }),
    placeholderData: keepPreviousData,
  });

/** GET /api/v1/admin/jobs?user_id=&page= (chỉ đọc). */
export const adminJobsQuery = (params: AdminJobListParams = {}) =>
  queryOptions({
    queryKey: qk.admin.jobs(params),
    queryFn: ({ signal }) =>
      api.get<AdminJobPage>('/admin/jobs', {
        signal,
        query: {
          user_id: params.user_id,
          status: params.status,
          page: params.page,
          page_size: params.page_size,
        },
      }),
    placeholderData: keepPreviousData,
  });

/**
 * Giao dịch của một người (GET /api/v1/admin/billing/transactions?user_id=&page_size=1): summary cho ô
 * "Đã thanh toán", items[0] cho "Giao dịch gần nhất". Khoá nằm dưới hồ sơ người dùng nên làm mới cùng hồ sơ.
 */
export const adminUserTransactionsQuery = (userId: string) =>
  queryOptions({
    queryKey: [...qk.admin.users.detail(userId), 'transactions'] as const,
    queryFn: ({ signal }) =>
      api.get<AdminTransactions>('/admin/billing/transactions', {
        signal,
        query: { user_id: userId, page: 1, page_size: 1 },
      }),
  });

export interface CreditAdjustBody {
  /** Dương là cộng, âm là trừ; 1 ≤ |amount| ≤ 500. */
  amount: number;
  /** Ít nhất 10 ký tự, người dùng đọc được trong lịch sử credit. */
  reason: string;
}

/**
 * POST /api/v1/admin/users/{user_id}/credits kèm Idempotency-Key bắt buộc. Gửi lại cùng khoá và body thì máy chủ
 * trả lại response cũ (Idempotent-Replayed: true), nên bấm lại sau lỗi mạng không cộng hai lần.
 */
export async function adjustUserCredits(
  userId: string,
  body: CreditAdjustBody,
  idempotencyKey: string,
): Promise<CreditAdjustResponse> {
  const res = await request<CreditAdjustResponse>(apiPath`/admin/users/${userId}/credits`, {
    method: 'POST',
    json: body,
    idempotencyKey,
  });
  return res.data;
}

/** POST /api/v1/admin/users/{user_id}/lock: reason ít nhất 10 ký tự. */
export function lockUser(userId: string, reason: string): Promise<UserLockState> {
  return api.post<UserLockState>(apiPath`/admin/users/${userId}/lock`, { reason });
}

/** POST /api/v1/admin/users/{user_id}/unlock: reason tuỳ chọn. */
export function unlockUser(userId: string, reason?: string): Promise<UserLockState> {
  return api.post<UserLockState>(apiPath`/admin/users/${userId}/unlock`, reason ? { reason } : {});
}

/** Khoá Idempotency-Key mới cho một lần điều chỉnh (8–64 ký tự). */
export function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return `adj-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

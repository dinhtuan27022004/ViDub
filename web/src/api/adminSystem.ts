/**
 * API trang Hệ thống của khu quản trị (docs/spec/06-hợp-đồng-api--02-endpoint.md, mục Hệ thống; ADR 0643, 0647,
 * 0950): GET /system/status (tự làm mới 5 giây), GET /health, GET /system/capabilities (bộ giọng và công cụ),
 * GET /admin/stats (sự cố gần đây) và POST /system/cleanup.
 */
import { queryOptions } from '@tanstack/react-query';

import { api, request } from './client';
import { qk } from './queryKeys';
import type { ApiSchemas } from './types';

export type SystemStatus = ApiSchemas['SystemStatusResponse'];
export type SystemGpu = ApiSchemas['SystemGpu'];
export type SystemQueueItem = ApiSchemas['SystemQueueItem'];
export type SystemModels = ApiSchemas['SystemModels'];
export type StageKey = NonNullable<SystemGpu['current_stage']>;
export type HealthResponse = ApiSchemas['HealthResponse'];
export type HealthChecks = ApiSchemas['HealthChecks'];
export type Capabilities = ApiSchemas['CapabilitiesResponse'];
export type TtsAdapterCapability = ApiSchemas['TtsAdapterCapability'];
export type TranslateAdapterCapability = ApiSchemas['TranslateAdapterCapability'];
export type AdminStats = ApiSchemas['AdminStatsResponse'];
export type StatsIncident = ApiSchemas['StatsIncident'];
export type CleanupBody = ApiSchemas['CleanupRequest'];
export type CleanupReport = ApiSchemas['CleanupResponse'];

/** Chu kỳ tự làm mới của trang Hệ thống theo hợp đồng ("Trang Hệ thống tự làm mới mỗi 5 giây"). */
export const SYSTEM_REFRESH_MS = 5_000;

/** GET /api/v1/system/status (admin_session). */
export const systemStatusQuery = () =>
  queryOptions({
    queryKey: qk.admin.system.status(),
    queryFn: ({ signal }) => api.get<SystemStatus>('/system/status', { signal }),
  });

/**
 * GET /api/v1/health: 200 ok|degraded, 503 down (cùng dạng body). Cùng khoá với thanh cảnh báo của người dùng;
 * khu quản trị đọc thêm `checks` từng thành phần.
 */
export const adminHealthQuery = () =>
  queryOptions({
    queryKey: qk.system.health(),
    queryFn: async ({ signal }) => {
      const res = await request<HealthResponse>('/health', { signal, skipAuthRedirect: true, okStatuses: [503] });
      return res.data;
    },
    retry: false,
  });

/**
 * GET /api/v1/system/capabilities. Endpoint thuộc router người dùng (cookie session), nên khi trình duyệt chỉ có
 * admin_session thì nhận 401: không chuyển trang đăng nhập, trang Hệ thống chỉ hiện bộ mặc định của từng bước
 * (ADR 0950).
 */
export const adminCapabilitiesQuery = () =>
  queryOptions({
    queryKey: qk.admin.system.capabilities(),
    queryFn: ({ signal }) => api.get<Capabilities>('/system/capabilities', { signal, skipAuthRedirect: true }),
    retry: false,
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: false,
  });

/** Khoảng ngày của GET /admin/stats (mặc định của hợp đồng; cùng khoá với trang Tổng quan). */
const STATS_RANGE = '14d';

/** GET /api/v1/admin/stats: trang Hệ thống đọc `incidents`, trang Credit và giao dịch đọc `credits_used_this_month`. */
export const adminStatsQuery = () =>
  queryOptions({
    queryKey: qk.admin.stats(STATS_RANGE),
    queryFn: ({ signal }) => api.get<AdminStats>('/admin/stats', { signal, query: { range: STATS_RANGE } }),
    staleTime: 60_000,
  });

/** POST /api/v1/system/cleanup. dry_run=true chỉ tính; luôn gửi đủ ba trường (mặc định máy chủ là dry_run). */
export function runCleanup(body: Required<CleanupBody>): Promise<CleanupReport> {
  return api.post<CleanupReport>('/system/cleanup', body);
}

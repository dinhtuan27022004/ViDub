/**
 * Trang chủ: GET /api/v1/me/dashboard (một lần gọi đủ cho cả trang, F72, F77). Cùng khoá cache với
 * `dashboardQuery` trong queries.ts để sự kiện credit.updated và job.status làm mới được; khi còn video đang
 * xếp hàng hoặc đang xử lý thì hỏi lại định kỳ để số liệu và thẻ dự án tự cập nhật.
 */
import { queryOptions } from '@tanstack/react-query';

import { dashboardQuery } from './queries';
import type { Dashboard } from './types';

/** Khoảng hỏi lại khi còn video đang chạy. */
export const DASHBOARD_REFRESH_MS = 10_000;

/** Còn video xếp hàng hoặc đang xử lý trong số liệu Trang chủ. */
export function dashboardHasActiveJobs(data: Dashboard | undefined): boolean {
  if (!data) return false;
  return data.status_counts.queued + data.status_counts.running > 0;
}

export const liveDashboardQuery = () =>
  queryOptions({
    ...dashboardQuery(),
    refetchInterval: (query) => (dashboardHasActiveJobs(query.state.data) ? DASHBOARD_REFRESH_MS : false),
  });

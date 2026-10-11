/**
 * Hỏi GET /api/v1/health mỗi 15 giây (F39). Chỉ báo khi có vấn đề: trang dùng <HealthBanner /> hiện câu
 * "Hệ thống đang chậm…" bằng lời; tên thành phần và lỗi cụ thể chỉ có ở /admin/system.
 */
import { useQuery } from '@tanstack/react-query';

import { fetchHealth } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { HealthStatus } from '@/api/types';

/** Chu kỳ hỏi theo hợp đồng. */
export const HEALTH_POLL_MS = 15_000;

export interface HealthState {
  /** unknown khi chưa hỏi xong lần đầu; down khi API trả 503 hoặc không tới được. */
  status: HealthStatus | 'unknown';
  /** Thời điểm (ms) của lần hỏi gần nhất. */
  checkedAt: number | null;
  /** Thời điểm (ms) dự kiến hỏi lần tới. */
  nextCheckAt: number | null;
  refetch: () => void;
}

export function useHealth(options: { enabled?: boolean } = {}): HealthState {
  const query = useQuery({
    queryKey: qk.system.health(),
    queryFn: ({ signal }) => fetchHealth(signal),
    enabled: options.enabled ?? true,
    refetchInterval: HEALTH_POLL_MS,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    staleTime: HEALTH_POLL_MS - 1000,
    retry: false,
  });

  const lastWasError = query.errorUpdatedAt > query.dataUpdatedAt;
  let status: HealthState['status'] = 'unknown';
  if (lastWasError) status = 'down';
  else if (query.data) status = query.data.status;

  const checkedAt = Math.max(query.dataUpdatedAt, query.errorUpdatedAt) || null;
  return {
    status,
    checkedAt,
    nextCheckAt: checkedAt === null ? null : checkedAt + HEALTH_POLL_MS,
    refetch: () => {
      void query.refetch();
    },
  };
}

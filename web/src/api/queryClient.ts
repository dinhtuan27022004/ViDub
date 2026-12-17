/**
 * QueryClient dùng chung cho cả app. Chính sách:
 * - lỗi 4xx không thử lại (dữ liệu sai hoặc không có quyền, thử lại cũng vậy);
 * - mất mạng hoặc 5xx thử lại tối đa 2 lần, giãn dần;
 * - mutation không tự thử lại (tránh gửi trùng thao tác ghi).
 */
import { QueryClient } from '@tanstack/react-query';

import { ApiError, CLIENT_ERROR } from './client';

/** Số lần thử lại tối đa cho lỗi tạm thời. */
const MAX_RETRIES = 2;

export function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  if (failureCount >= MAX_RETRIES) return false;
  if (!(error instanceof ApiError)) return true;
  if (error.code === CLIENT_ERROR.ABORTED) return false;
  if (error.status === 0) return true;
  return error.status >= 500 && error.status !== 501 && error.status !== 507;
}

export function retryDelay(attempt: number): number {
  return Math.min(1000 * 2 ** attempt, 8000);
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        gcTime: 5 * 60_000,
        retry: shouldRetryQuery,
        retryDelay,
        refetchOnWindowFocus: true,
      },
      mutations: {
        retry: false,
      },
    },
  });
}

/** Bản dùng chung của app (src/main.tsx gắn vào QueryClientProvider). */
export const queryClient = createQueryClient();

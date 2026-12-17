/**
 * Định nghĩa query (khoá + hàm gọi) cho các tài nguyên mà phần nền và hook SSE dùng chung.
 * Trang dùng: `useQuery(jobQuery(jobId))`, `await queryClient.query(segmentsQuery(jobId))`...
 * Dữ liệu lưu trong cache đúng bằng body của API, nên hook SSE vá thẳng vào được.
 */
import { keepPreviousData, queryOptions } from '@tanstack/react-query';

import { api, apiPath, request } from './client';
import { qk } from './queryKeys';
import type {
  AddressMatrix,
  CreditsBalance,
  Dashboard,
  Health,
  Job,
  JobListParams,
  JobListResponse,
  LedgerPage,
  LedgerParams,
  Me,
  SegmentList,
  SegmentListParams,
  SpeakerList,
  Task,
} from './types';

/** GET segments mặc định và tối đa 1000 câu: trình sửa lấy hết trong một lần. */
export const SEGMENT_PAGE_SIZE = 1000;

/** Mặc định page_size của các danh sách phân trang. */
export const DEFAULT_PAGE_SIZE = 20;

/** Phiên người dùng. 401 không tự chuyển trang: guard RequireUser tự đưa sang /login kèm đường quay lại. */
export const meQuery = () =>
  queryOptions({
    queryKey: qk.auth.me(),
    queryFn: ({ signal }) => api.get<Me>('/auth/me', { signal, skipAuthRedirect: true }),
    staleTime: 60_000,
  });

/** Chip số dư; sự kiện credit.updated vá cache này. */
export const balanceQuery = () =>
  queryOptions({
    queryKey: qk.credits.balance(),
    queryFn: ({ signal }) => api.get<CreditsBalance>('/credits/balance', { signal }),
    staleTime: 30_000,
  });

export const dashboardQuery = () =>
  queryOptions({
    queryKey: qk.dashboard(),
    queryFn: ({ signal }) => api.get<Dashboard>('/me/dashboard', { signal }),
  });

export const jobsListQuery = (params: JobListParams = {}) =>
  queryOptions({
    queryKey: qk.jobs.list(params),
    queryFn: ({ signal }) =>
      api.get<JobListResponse>('/jobs', {
        signal,
        query: {
          page: params.page,
          page_size: params.page_size,
          status: params.status,
          q: params.q?.trim() ? params.q.trim() : undefined,
          sort: params.sort,
        },
      }),
    placeholderData: keepPreviousData,
  });

export const jobQuery = (jobId: string) =>
  queryOptions({
    queryKey: qk.jobs.detail(jobId),
    queryFn: ({ signal }) => api.get<Job>(apiPath`/jobs/${jobId}`, { signal }),
  });

export const segmentsQuery = (jobId: string, params?: SegmentListParams) =>
  queryOptions({
    queryKey: qk.jobs.segments(jobId, params),
    queryFn: ({ signal }) =>
      api.get<SegmentList>(apiPath`/jobs/${jobId}/segments`, {
        signal,
        query: {
          page: 1,
          page_size: SEGMENT_PAGE_SIZE,
          speaker: params?.speaker,
          flag: params?.flag,
          stale: params?.stale,
        },
      }),
  });

export const speakersQuery = (jobId: string) =>
  queryOptions({
    queryKey: qk.jobs.speakers(jobId),
    queryFn: ({ signal }) => api.get<SpeakerList>(apiPath`/jobs/${jobId}/speakers`, { signal }),
  });

export const addressMatrixQuery = (jobId: string) =>
  queryOptions({
    queryKey: qk.jobs.addressMatrix(jobId),
    queryFn: ({ signal }) => api.get<AddressMatrix>(apiPath`/jobs/${jobId}/address-matrix`, { signal }),
  });

export const taskQuery = (taskId: string) =>
  queryOptions({
    queryKey: qk.tasks.detail(taskId),
    queryFn: ({ signal }) => api.get<Task>(apiPath`/tasks/${taskId}`, { signal }),
  });

export const ledgerQuery = (params: LedgerParams = {}) =>
  queryOptions({
    queryKey: qk.credits.ledger(params),
    queryFn: ({ signal }) =>
      api.get<LedgerPage>('/credits/ledger', {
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

/**
 * GET /api/v1/health: 200 với status ok hoặc degraded, 503 với status down (cùng dạng body).
 * Không tới được API (mất mạng, proxy 502) thì ném lỗi; useHealth coi đó là down.
 */
export async function fetchHealth(signal?: AbortSignal): Promise<Health> {
  const res = await request<Health>('/health', { signal, skipAuthRedirect: true, okStatuses: [503] });
  return res.data;
}

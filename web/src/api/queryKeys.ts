/**
 * Khoá cache TanStack Query dùng chung. Mọi query phải lấy khoá từ đây để hook SSE (useJobEvents) và các
 * mutation vá hoặc làm mới đúng chỗ.
 *
 * Khoá xếp theo cây để làm mới theo tiền tố: `invalidateQueries({ queryKey: qk.jobs.detail(id) })` làm mới job
 * cùng câu thoại, nhân vật, ma trận của job đó; thêm `exact: true` nếu chỉ muốn làm mới riêng job.
 */
import type { JobListParams, LedgerParams, SegmentListParams } from './types';

/** Tham số danh sách đã chuẩn hoá: bỏ giá trị undefined để hai lần gọi giống nhau dùng chung cache. */
function clean<T extends object>(params: T | undefined): Partial<T> {
  const out: Partial<T> = {};
  if (!params) return out;
  for (const [key, value] of Object.entries(params) as [keyof T, T[keyof T]][]) {
    if (value !== undefined) out[key] = value;
  }
  return out;
}

export interface VoiceListParams {
  q?: string;
  owner?: 'system' | 'mine';
  gender?: string;
  sort?: string;
  page?: number;
  page_size?: number;
}

export interface AdminUserListParams {
  q?: string;
  status?: string;
  sort?: string;
  page?: number;
  page_size?: number;
}

export interface AdminJobListParams {
  user_id?: string;
  status?: string;
  page?: number;
  page_size?: number;
}

export interface AdminTransactionParams {
  status?: string;
  method?: string;
  pack?: string;
  q?: string;
  page?: number;
  page_size?: number;
}

export const qk = {
  auth: {
    /** GET /api/v1/auth/me */
    me: () => ['auth', 'me'] as const,
  },
  /** GET /api/v1/me/dashboard */
  dashboard: () => ['me', 'dashboard'] as const,
  jobs: {
    all: () => ['jobs'] as const,
    /** Tiền tố của mọi danh sách GET /api/v1/jobs. */
    lists: () => ['jobs', 'list'] as const,
    list: (params?: JobListParams) => ['jobs', 'list', clean(params)] as const,
    /** GET /api/v1/jobs/{job_id}; cũng là tiền tố của mọi dữ liệu con của job. */
    detail: (jobId: string) => ['jobs', 'detail', jobId] as const,
    /** Tiền tố của mọi danh sách câu thoại (có hoặc không có bộ lọc). */
    segmentLists: (jobId: string) => ['jobs', 'detail', jobId, 'segments', 'list'] as const,
    /** GET /api/v1/jobs/{job_id}/segments; không lọc = toàn bộ câu (page_size 1000). */
    segments: (jobId: string, params?: SegmentListParams) =>
      ['jobs', 'detail', jobId, 'segments', 'list', clean(params)] as const,
    /** GET /api/v1/jobs/{job_id}/segments/{seg_id} */
    segment: (jobId: string, segmentId: string) => ['jobs', 'detail', jobId, 'segments', 'item', segmentId] as const,
    /** GET /api/v1/jobs/{job_id}/speakers */
    speakers: (jobId: string) => ['jobs', 'detail', jobId, 'speakers'] as const,
    /** GET /api/v1/jobs/{job_id}/address-matrix */
    addressMatrix: (jobId: string) => ['jobs', 'detail', jobId, 'address-matrix'] as const,
    /** GET /api/v1/jobs/{job_id}/outputs */
    outputs: (jobId: string) => ['jobs', 'detail', jobId, 'outputs'] as const,
    /** GET /api/v1/jobs/{job_id}/metrics?run_no= */
    metrics: (jobId: string, runNo?: number) => ['jobs', 'detail', jobId, 'metrics', runNo ?? null] as const,
  },
  tasks: {
    /** GET /api/v1/tasks/{task_id} */
    detail: (taskId: string) => ['tasks', taskId] as const,
  },
  voices: {
    all: () => ['voices'] as const,
    list: (params?: VoiceListParams) => ['voices', 'list', clean(params)] as const,
    detail: (voiceId: string) => ['voices', 'detail', voiceId] as const,
  },
  credits: {
    all: () => ['credits'] as const,
    /** GET /api/v1/credits/balance (chip số dư trên thanh trên cùng). */
    balance: () => ['credits', 'balance'] as const,
    /** Tiền tố của mọi trang lịch sử credit. */
    ledgers: () => ['credits', 'ledger'] as const,
    ledger: (params?: LedgerParams) => ['credits', 'ledger', clean(params)] as const,
    /** GET /api/v1/credits/estimate */
    estimate: (params: { duration?: number; job_id?: string; from_stage?: string; tts_adapter?: string; duration_mode?: number }) =>
      ['credits', 'estimate', clean(params)] as const,
  },
  billing: {
    packs: () => ['billing', 'packs'] as const,
    order: (orderId: string) => ['billing', 'order', orderId] as const,
    invoice: (orderId: string) => ['billing', 'order', orderId, 'invoice'] as const,
  },
  system: {
    /** GET /api/v1/health */
    health: () => ['system', 'health'] as const,
    /** GET /api/v1/system/capabilities */
    capabilities: () => ['system', 'capabilities'] as const,
  },
  eval: {
    /** Link khảo sát công khai GET /api/v1/eval/mos/sets/{set_id}/status. */
    setStatus: (setId: string) => ['eval', 'set-status', setId] as const,
    /** Phiên chấm công khai GET /api/v1/eval/mos/sessions/{session_id}. */
    session: (sessionId: string) => ['eval', 'session', sessionId] as const,
  },
  admin: {
    all: () => ['admin'] as const,
    /** GET /api/v1/admin/auth/me */
    me: () => ['admin', 'me'] as const,
    stats: (range: '7d' | '14d' | '30d') => ['admin', 'stats', range] as const,
    users: {
      lists: () => ['admin', 'users', 'list'] as const,
      list: (params?: AdminUserListParams) => ['admin', 'users', 'list', clean(params)] as const,
      detail: (userId: string) => ['admin', 'users', 'detail', userId] as const,
      ledger: (userId: string, params?: LedgerParams) =>
        ['admin', 'users', 'detail', userId, 'ledger', clean(params)] as const,
    },
    jobs: (params?: AdminJobListParams) => ['admin', 'jobs', clean(params)] as const,
    billing: {
      packs: () => ['admin', 'billing', 'packs'] as const,
      settings: () => ['admin', 'billing', 'settings'] as const,
      transactions: (params?: AdminTransactionParams) => ['admin', 'billing', 'transactions', clean(params)] as const,
      /** Tiền vào ngân hàng SePay báo về (docs/adr/1029). */
      bankTransfers: (params?: { unmatched?: boolean; page?: number; from?: string; to?: string }) =>
        ['admin', 'billing', 'bank-transfers', clean(params)] as const,
    },
    eval: {
      sets: () => ['admin', 'eval', 'sets'] as const,
      results: (setId: string) => ['admin', 'eval', 'results', setId] as const,
    },
    system: {
      status: () => ['admin', 'system', 'status'] as const,
      capabilities: () => ['admin', 'system', 'capabilities'] as const,
    },
  },
} as const;

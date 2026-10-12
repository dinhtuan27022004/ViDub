/**
 * Gọi API nhóm jobs cho Dự án của tôi và trang Tải lên và xử lý (docs/spec/06-hợp-đồng-api--02-endpoint.md):
 * tạo job bằng XHR (POST /jobs), huỷ, chạy lại, xoá, báo giá credit và capabilities của hệ thống.
 * Danh sách và chi tiết job dùng `jobsListQuery`, `jobQuery` trong queries.ts (hook SSE vá thẳng vào đó).
 */
import { queryOptions } from '@tanstack/react-query';

import { api, apiPath, apiUrl, request, upload, type ApiResult, type UploadProgress } from './client';
import { qk } from './queryKeys';
import type { ApiSchemas, Job, JobBilling, JobStatus, Segment, SourceLang, StageName } from './types';

/* ------------------------------------------------------------------ kiểu */

/** GET /api/v1/credits/estimate */
export type CreditEstimate = ApiSchemas['CreditEstimateResponse'];

/** GET /api/v1/system/capabilities */
export type Capabilities = ApiSchemas['CapabilitiesResponse'];

export type TtsAdapterCapability = ApiSchemas['TtsAdapterCapability'];

/** POST /api/v1/jobs/{job_id}/cancel: 200 (huỷ ngay, có billing) hoặc 202 (đang dừng, không có billing). */
export interface CancelResult {
  id: string;
  status: JobStatus;
  cancel_requested: boolean;
  billing?: JobBilling | null;
}

/** Body của POST /api/v1/jobs/{job_id}/rerun (trường nào thiếu thì máy chủ dùng mặc định). */
export interface RerunBody {
  from_stage?: StageName | null;
  only_stale?: boolean;
  keep_manual_edits?: boolean;
  expected_credits?: number | null;
  options?: {
    source_lang?: SourceLang;
    tts?: { adapter?: string };
  };
}

/** 202 của POST /api/v1/jobs/{job_id}/rerun. */
export interface RerunResult {
  id: string;
  status: 'queued';
  from_stage: StageName;
  reset_stages: StageName[];
  stale_segments: number;
  queue_position: number | null;
  run_no: number;
  tts_adapter: string;
  billing: JobBilling | null;
}

/** Tham số báo giá: video mới (`duration`) hoặc lần chạy lại (`job_id` và tuỳ chọn khâu, adapter). */
export type EstimateParams =
  | { duration: number }
  | { job_id: string; from_stage?: StageName | null; tts_adapter?: string | null };

/** Tuỳ chọn mà trang Tải lên gửi kèm video: chỉ ngôn ngữ nguồn (F03). */
export interface CreateJobInput {
  file: File;
  sourceLang: SourceLang;
  /** Số credit trang đã báo (từ GET /credits/estimate); không biết độ dài video thì bỏ trống. */
  expectedCredits: number | null;
}

/* ------------------------------------------------------------------ query */

/** GET /api/v1/credits/estimate (không ghi gì, gọi bao nhiêu lần cũng được). */
export const estimateQuery = (params: EstimateParams) =>
  queryOptions({
    queryKey: qk.credits.estimate(
      'duration' in params
        ? { duration: params.duration }
        : { job_id: params.job_id, from_stage: params.from_stage ?? undefined, tts_adapter: params.tts_adapter ?? undefined },
    ),
    queryFn: ({ signal }) =>
      api.get<CreditEstimate>('/credits/estimate', {
        signal,
        query:
          'duration' in params
            ? { duration: params.duration }
            : { job_id: params.job_id, from_stage: params.from_stage, tts_adapter: params.tts_adapter },
      }),
    staleTime: 15_000,
  });

/** GET /api/v1/system/capabilities: ngôn ngữ nguồn, giới hạn file, adapter TTS cho "Lồng lại bằng giọng khác". */
export const capabilitiesQuery = () =>
  queryOptions({
    queryKey: qk.system.capabilities(),
    queryFn: ({ signal }) => api.get<Capabilities>('/system/capabilities', { signal }),
    staleTime: 5 * 60_000,
  });

/** GET /api/v1/jobs/{job_id}/segments/{seg_id}: câu nơi khâu lồng giọng dừng (thẻ sự cố). */
export const segmentQuery = (jobId: string, segmentId: string) =>
  queryOptions({
    queryKey: qk.jobs.segment(jobId, segmentId),
    queryFn: ({ signal }) => api.get<Segment>(apiPath`/jobs/${jobId}/segments/${segmentId}`, { signal }),
    staleTime: 60_000,
  });

/* ------------------------------------------------------------------ thao tác */

export interface CreateJobCallbacks {
  signal?: AbortSignal;
  onProgress?: (progress: UploadProgress) => void;
  /** Trình duyệt đã gửi xong file, máy chủ đang kiểm tra video. */
  onUploaded?: () => void;
}

/**
 * POST /api/v1/jobs (multipart) bằng XHR: có phần trăm và huỷ được trước khi gửi xong. Trang chỉ gửi file,
 * options.source_lang và expected_credits; máy chủ tự điền adapter, giọng và tách người nói (F03).
 */
export function createJob(input: CreateJobInput, callbacks: CreateJobCallbacks = {}): Promise<ApiResult<Job>> {
  const form = new FormData();
  form.append('file', input.file, input.file.name);
  if (input.expectedCredits !== null) form.append('expected_credits', String(input.expectedCredits));
  form.append('options', JSON.stringify({ source_lang: input.sourceLang }));
  return upload<Job>('/jobs', form, {
    signal: callbacks.signal,
    onProgress: callbacks.onProgress,
    onUploaded: callbacks.onUploaded,
  });
}

/** POST /api/v1/jobs/{job_id}/cancel */
export async function cancelJob(jobId: string): Promise<{ status: number; data: CancelResult }> {
  const res = await request<CancelResult>(apiPath`/jobs/${jobId}/cancel`, { method: 'POST' });
  return { status: res.status, data: res.data };
}

/** POST /api/v1/jobs/{job_id}/rerun */
export function rerunJob(jobId: string, body: RerunBody): Promise<RerunResult> {
  return api.post<RerunResult>(apiPath`/jobs/${jobId}/rerun`, body);
}

/** DELETE /api/v1/jobs/{job_id} (204). */
export function deleteJob(jobId: string): Promise<void> {
  return api.delete(apiPath`/jobs/${jobId}`);
}

/** Đường tải file kết quả (Content-Disposition: attachment cho video). */
export function outputUrl(jobId: string, kind: 'video' | 'thumbnail'): string {
  return apiUrl(apiPath`/jobs/${jobId}/outputs/${kind}`);
}

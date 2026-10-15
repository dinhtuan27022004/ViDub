/**
 * Gọi API của trang Duyệt phụ đề (docs/spec/06-hợp-đồng-api--02-endpoint.md, mục Segments, approve, rerun):
 * sửa lời Việt (PATCH kèm version), tác vụ lẻ dịch giúp, rút gọn một hoặc nhiều câu, tạo giọng một câu, duyệt
 * xong để lồng tiếng và tạo lại video từ khâu tts với các câu đã đổi.
 *
 * Danh sách câu đọc bằng `segmentsQuery` (queries.ts); kết quả PATCH và task được ghi vào cache bằng
 * {@link storeSegment} để mọi danh sách đang mở cùng thấy bản mới.
 */
import { queryOptions, type QueryClient } from '@tanstack/react-query';

import { api, apiPath, apiUrl, request, type ApiResult } from './client';
import { qk } from './queryKeys';
import type { ApiSchemas, Segment, SegmentList } from './types';

export type SegmentTaskAccepted = ApiSchemas['SegmentTaskAccepted'];
export type BatchTaskAccepted = ApiSchemas['BatchTaskAccepted'];
export type ApproveResponse = ApiSchemas['ApproveResponse'];
export type RerunResponse = ApiSchemas['RerunResponse'];
export type CreditEstimate = ApiSchemas['CreditEstimateResponse'];

/** Audio của một câu: giọng Việt đã sinh, đoạn gốc (cắt từ audio gốc) hoặc stem giọng nói. */
export type SegmentAudioKind = 'tts' | 'source' | 'vocals';

/**
 * Đường dẫn audio của một câu. `version` thêm vào để trình duyệt không phát lại bản cũ sau khi câu vừa có giọng
 * mới (máy chủ bỏ qua tham số lạ).
 */
export function segmentAudioUrl(jobId: string, segmentId: string, kind: SegmentAudioKind, version?: number): string {
  return apiUrl(apiPath`/jobs/${jobId}/segments/${segmentId}/audio`, { kind, v: version });
}

/** PATCH /jobs/{job_id}/segments/{seg_id}: chỉ nhận vi và version (khoá lạc quan). */
export function patchSegmentVi(jobId: string, segmentId: string, vi: string, version: number): Promise<Segment> {
  return api.patch<Segment>(apiPath`/jobs/${jobId}/segments/${segmentId}`, { vi, version });
}

/**
 * PATCH keep_original (ADR 0997): true giữ tiếng gốc cho câu không lời (máy chủ xoá vi, câu không lồng tiếng); false
 * đưa câu về dịch bình thường (vi null tới khi dịch lại hoặc người dùng gõ lời).
 */
export function patchSegmentKeepOriginal(
  jobId: string,
  segmentId: string,
  keepOriginal: boolean,
  version: number,
): Promise<Segment> {
  return api.patch<Segment>(apiPath`/jobs/${jobId}/segments/${segmentId}`, { keep_original: keepOriginal, version });
}

/** GET một câu (đọc lại sau task lẻ khi luồng SSE gián đoạn). */
export function fetchSegment(jobId: string, segmentId: string, signal?: AbortSignal): Promise<Segment> {
  return api.get<Segment>(apiPath`/jobs/${jobId}/segments/${segmentId}`, { signal });
}

/** "Dịch giúp tôi": 202 kèm task retranslate. */
export function retranslateSegment(jobId: string, segmentId: string): Promise<SegmentTaskAccepted> {
  return api.post<SegmentTaskAccepted>(apiPath`/jobs/${jobId}/segments/${segmentId}/retranslate`);
}

/** "Rút gọn giúp tôi" cho một câu. */
export function shortenSegment(jobId: string, segmentId: string): Promise<SegmentTaskAccepted> {
  return api.post<SegmentTaskAccepted>(apiPath`/jobs/${jobId}/segments/${segmentId}/shorten`);
}

/** "Rút gọn giúp tôi cả N câu": một task cho cả lô (tối đa 200 câu). */
export function shortenSegments(jobId: string, segmentIds: readonly string[]): Promise<BatchTaskAccepted> {
  return api.post<BatchTaskAccepted>(apiPath`/jobs/${jobId}/segments/shorten`, { segment_ids: segmentIds });
}

/** "Tạo giọng mới và nghe thử": sinh lại giọng Việt của một câu bằng thiết lập giọng của job. */
export function synthesizeSegment(jobId: string, segmentId: string): Promise<SegmentTaskAccepted> {
  return api.post<SegmentTaskAccepted>(apiPath`/jobs/${jobId}/segments/${segmentId}/synthesize`);
}

/**
 * Nút "Tiếp tục" ở Duyệt phụ đề: body rỗng (giao diện không có ô ghi chú). Trả kèm warnings (VI_TOO_LONG).
 */
export function approveReview(jobId: string): Promise<ApiResult<ApproveResponse>> {
  return request<ApproveResponse>(apiPath`/jobs/${jobId}/approve`, { method: 'POST' });
}

/**
 * "Tạo lại video với các thay đổi": rerun từ tts, chỉ sinh lại câu có giọng cũ. `expectedCredits` là số credit đã
 * báo cho người dùng; máy chủ tính cao hơn thì trả 409 PRICE_CHANGED.
 */
export function rerunChangedSegments(jobId: string, expectedCredits: number | null): Promise<RerunResponse> {
  return api.post<RerunResponse>(apiPath`/jobs/${jobId}/rerun`, {
    from_stage: 'tts',
    only_stale: true,
    keep_manual_edits: true,
    ...(expectedCredits === null ? {} : { expected_credits: expectedCredits }),
  });
}

/** Báo giá lần tạo lại video từ tts (mặc định miễn phí theo cài đặt rerun_edited). */
export const rerunEstimateQuery = (jobId: string) =>
  queryOptions({
    queryKey: qk.credits.estimate({ job_id: jobId, from_stage: 'tts' }),
    queryFn: ({ signal }) =>
      api.get<CreditEstimate>('/credits/estimate', { signal, query: { job_id: jobId, from_stage: 'tts' } }),
    staleTime: 30_000,
  });

/**
 * Ghi một câu mới (response PATCH, GET sau task) vào cache: mục riêng của câu và mọi danh sách đang lưu; bỏ qua
 * nếu cache đã có version mới hơn (SSE tới trước). Danh sách có lọc được làm mới vì câu có thể không còn khớp lọc.
 */
export function storeSegment(client: QueryClient, jobId: string, segment: Segment): void {
  const itemKey = qk.jobs.segment(jobId, segment.id);
  const cached = client.getQueryData<Segment>(itemKey);
  if (!cached || cached.version <= segment.version) client.setQueryData<Segment>(itemKey, segment);

  for (const [key, data] of client.getQueriesData<SegmentList>({ queryKey: qk.jobs.segmentLists(jobId) })) {
    if (!data) continue;
    const params = key[5];
    if (typeof params === 'object' && params !== null && Object.keys(params).length > 0) {
      void client.invalidateQueries({ queryKey: key, exact: true });
      continue;
    }
    const index = data.items.findIndex((item) => item.id === segment.id);
    const current = data.items[index];
    if (!current || current.version > segment.version) continue;
    const items = data.items.slice();
    items[index] = segment;
    client.setQueryData<SegmentList>(key, { ...data, items });
  }
}

/* ------------------------------------------------------------------ kết quả task (ADR 0641) */

export interface ShortenItemResult {
  segment_id: string;
  vi: string;
  previous_vi: string;
  still_too_long: boolean;
}

export interface ShortenResult {
  items: ShortenItemResult[];
  /** Id câu lỗi riêng lẻ (giữ lời cũ). */
  failed: string[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** Đọc result của task shorten (một câu hay cả lô cùng dạng `{items, failed?}`); dữ liệu lạ thì bỏ qua mục đó. */
export function readShortenResult(result: Record<string, unknown> | null | undefined): ShortenResult {
  const items: ShortenItemResult[] = [];
  const failed: string[] = [];
  if (!result) return { items, failed };
  const rawItems = result.items;
  if (Array.isArray(rawItems)) {
    for (const raw of rawItems) {
      if (!isRecord(raw)) continue;
      const { segment_id: segmentId, vi, previous_vi: previousVi, still_too_long: stillTooLong } = raw;
      if (typeof segmentId !== 'string' || typeof vi !== 'string') continue;
      items.push({
        segment_id: segmentId,
        vi,
        previous_vi: typeof previousVi === 'string' ? previousVi : '',
        still_too_long: stillTooLong === true,
      });
    }
  }
  const rawFailed = result.failed;
  if (Array.isArray(rawFailed)) {
    for (const raw of rawFailed) {
      if (typeof raw === 'string') failed.push(raw);
      else if (isRecord(raw) && typeof raw.segment_id === 'string') failed.push(raw.segment_id);
    }
  }
  return { items, failed };
}

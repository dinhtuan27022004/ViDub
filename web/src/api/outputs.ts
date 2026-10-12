/**
 * File kết quả của một job (docs/spec/06-hợp-đồng-api--02-endpoint.md, mục Outputs):
 * GET /api/v1/jobs/{job_id}/outputs và GET /api/v1/jobs/{job_id}/outputs/{kind}.
 *
 * Trang Xem và tải về chỉ dùng bản mới nhất (không có chip chọn bản); trang Duyệt phụ đề dùng `source` làm video
 * gốc, `video` làm video đã lồng và `background` cho track Âm thanh nền trên dòng thời gian (F70).
 */
import { queryOptions } from '@tanstack/react-query';

import { api, apiPath, apiUrl } from './client';
import { qk } from './queryKeys';
import type { ApiSchemas } from './types';

export type OutputList = ApiSchemas['OutputList'];
export type OutputItem = ApiSchemas['OutputItem'];
export type OutputKind = ApiSchemas['ApiOutputKind'];

/** Phụ đề của kind=vtt: tiếng Việt, câu gốc hoặc song ngữ. */
export type SubtitleMode = 'vi' | 'source' | 'both';

export const outputsQuery = (jobId: string) =>
  queryOptions({
    queryKey: qk.jobs.outputs(jobId),
    queryFn: ({ signal }) => api.get<OutputList>(apiPath`/jobs/${jobId}/outputs`, { signal }),
  });

/**
 * Đường dẫn phát hoặc tải một file kết quả. Không truyền run_no: máy chủ trả bản mới nhất (run_no chỉ dành cho
 * script đánh giá).
 */
export function outputUrl(jobId: string, kind: OutputKind, query?: { subtitle?: SubtitleMode }): string {
  return apiUrl(apiPath`/jobs/${jobId}/outputs/${kind}`, query);
}

/**
 * Mục mới nhất của một kind: video, dubbed_audio lấy lần mix có run_no lớn nhất; kind khác chỉ có một mục.
 */
export function latestOutput(list: OutputList | null | undefined, kind: OutputKind): OutputItem | null {
  if (!list) return null;
  let best: OutputItem | null = null;
  for (const item of list.items) {
    if (item.kind !== kind) continue;
    if (!best || (item.run_no ?? 0) > (best.run_no ?? 0)) best = item;
  }
  return best;
}

/** Có file của kind này chưa (ví dụ background chỉ có sau khâu separate). */
export function hasOutput(list: OutputList | null | undefined, kind: OutputKind): boolean {
  return latestOutput(list, kind) !== null;
}

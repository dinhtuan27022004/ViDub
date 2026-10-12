/**
 * Ma trận xưng hô của một job (docs/spec/06-hợp-đồng-api--02-endpoint.md, mục Ma trận xưng hô):
 * PUT /address-matrix (lưu kèm version, 409 VERSION_CONFLICT trả bản hiện tại ở details.current) và
 * POST /address-matrix/approve. GET dùng `addressMatrixQuery` có sẵn trong queries.ts.
 */
import type { QueryClient } from '@tanstack/react-query';

import { api, apiPath } from './client';
import { qk } from './queryKeys';
import type { AddressMatrix, ApiSchemas, Job } from './types';

/** Một ô gửi lên: term null nghĩa là "Về gợi ý". */
export interface AddressCellUpdate {
  from: string;
  to: string;
  term: string | null;
}

export interface AddressMatrixUpdate {
  version: number;
  self_terms?: Record<string, string>;
  cells?: AddressCellUpdate[];
}

/** 200 của PUT: ma trận sau khi lưu (không có speakers, suggested_self_terms) và số câu cần dịch lại. */
export type AddressMatrixSaved = ApiSchemas['AddressMatrixSaved'];

/** 202 khi job còn awaiting_speakers: job về queued, khâu kế là translate. */
export type AddressApproveQueued = ApiSchemas['AddressApproveQueued'];
/** 202 khi job đã dịch: gom câu stale vào task retranslate. */
export type AddressApproveRetranslate = ApiSchemas['AddressApproveRetranslate'];
export type AddressApproveResponse = AddressApproveQueued | AddressApproveRetranslate;

/** Từ gọi và từ tự xưng dài tối đa 20 ký tự. */
export const ADDRESS_TERM_MAX = 20;

/** PUT /api/v1/jobs/{job_id}/address-matrix. */
export function saveAddressMatrix(jobId: string, body: AddressMatrixUpdate): Promise<AddressMatrixSaved> {
  return api.put<AddressMatrixSaved>(apiPath`/jobs/${jobId}/address-matrix`, body);
}

/** POST /api/v1/jobs/{job_id}/address-matrix/approve. */
export function approveAddressMatrix(jobId: string, version: number): Promise<AddressApproveResponse> {
  return api.post<AddressApproveResponse>(apiPath`/jobs/${jobId}/address-matrix/approve`, { version });
}

/** approve trả dạng job về queued (job còn awaiting_speakers). */
export function isApproveQueued(res: AddressApproveResponse): res is AddressApproveQueued {
  return res.status === 'queued';
}

/** Ghép response của PUT vào ma trận đang có (giữ speakers và suggested_self_terms của bản GET). */
export function mergeSavedMatrix(current: AddressMatrix, saved: AddressMatrixSaved): AddressMatrix {
  const byPair = new Map(saved.cells.map((cell) => [`${cell.from}\u0000${cell.to}`, cell]));
  const cells = current.cells.map((cell) => byPair.get(`${cell.from}\u0000${cell.to}`) ?? cell);
  return {
    ...current,
    version: saved.version,
    status: saved.status,
    approved_version: saved.approved_version,
    self_terms: { ...current.self_terms, ...saved.self_terms },
    cells,
  };
}

/** Ghi ma trận vừa lưu vào cache và cập nhật tóm tắt ma trận của job. */
export function applySavedMatrixToCache(client: QueryClient, jobId: string, saved: AddressMatrixSaved): void {
  client.setQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId), (old) => (old ? mergeSavedMatrix(old, saved) : old));
  client.setQueryData<Job>(qk.jobs.detail(jobId), (job) =>
    job
      ? {
          ...job,
          address_matrix: { status: saved.status, version: saved.version, approved_version: saved.approved_version },
        }
      : job,
  );
  if (saved.stale_segments > 0) void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
}

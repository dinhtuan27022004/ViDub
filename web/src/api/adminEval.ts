/**
 * API khảo sát MOS của khu quản trị (docs/spec/06-hợp-đồng-api--02-endpoint.md, mục Eval MOS; ADR 0645):
 * danh sách bộ khảo sát, kết quả theo hệ thống (kèm CI 95%), CSV và xoá một lượt trả lời theo mã.
 */
import { queryOptions } from '@tanstack/react-query';

import { downloadFile, type DownloadedFile } from './adminBilling';
import { api, apiPath } from './client';
import { qk } from './queryKeys';
import type { ApiSchemas } from './types';

export type MosSet = ApiSchemas['MosSetOut'];
export type MosSetList = ApiSchemas['ItemList_MosSetOut_'];
export type MosResults = ApiSchemas['MosResults'];
export type MosSystemResult = ApiSchemas['MosSystemResult'];
export type MosScore = ApiSchemas['MosScore'];

/** GET /api/v1/eval/mos/sets: bộ đang mở và đã đóng; chưa có bộ nào thì items rỗng. */
export const mosSetsQuery = () =>
  queryOptions({
    queryKey: qk.admin.eval.sets(),
    queryFn: ({ signal }) => api.get<MosSetList>('/eval/mos/sets', { signal }),
  });

/** GET /api/v1/eval/mos/results?set_id=&format=json */
export const mosResultsQuery = (setId: string) =>
  queryOptions({
    queryKey: qk.admin.eval.results(setId),
    queryFn: ({ signal }) =>
      api.get<MosResults>('/eval/mos/results', { signal, query: { set_id: setId, format: 'json' } }),
  });

/** GET /api/v1/eval/mos/results?format=csv: một dòng mỗi hệ thống, tên file mos_<set_id>.csv. */
export function downloadMosCsv(setId: string): Promise<DownloadedFile> {
  return downloadFile('/eval/mos/results', { set_id: setId, format: 'csv' }, `mos_${setId}.csv`);
}

/** Mã lượt trả lời: 4 ký tự, gạch nối (không bắt buộc), 4 ký tự; không phân biệt hoa thường. */
const RESPONSE_CODE = /^([A-Za-z0-9]{4})-?([A-Za-z0-9]{4})$/;

/** Chuẩn hoá mã người nghe gửi ("5q8w2e3r", " 5Q8W-2E3R ") thành "5Q8W-2E3R"; sai dạng thì null. */
export function normalizeResponseCode(raw: string): string | null {
  const match = RESPONSE_CODE.exec(raw.trim());
  if (!match?.[1] || !match[2]) return null;
  return `${match[1]}-${match[2]}`.toUpperCase();
}

/**
 * DELETE /api/v1/admin/eval/mos/responses/{response_code}: 204; 400 VALIDATION_ERROR (sai dạng),
 * 404 MOS_SESSION_NOT_FOUND (không có hoặc đã xoá).
 */
export async function deleteMosResponse(code: string): Promise<void> {
  await api.delete(apiPath`/admin/eval/mos/responses/${code}`);
}

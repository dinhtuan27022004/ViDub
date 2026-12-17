/**
 * Áp dụng cách xưng hô ngay khi người dùng sửa (docs/adr/1033): lưu ô (PUT kèm version) rồi duyệt luôn (approve), máy
 * sửa phụ đề các câu đổi xưng hô trong một task retranslate. Câu đã sửa tay chỉ được đổi từ gọi, từ tự xưng; các chữ
 * khác giữ nguyên.
 */
import type { QueryClient } from '@tanstack/react-query';

import {
  applySavedMatrixToCache,
  approveAddressMatrix,
  isApproveQueued,
  mergeSavedMatrix,
  saveAddressMatrix,
  type AddressApproveResponse,
} from '@/api/address';
import { addressMatrixQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { AddressMatrix, Segment } from '@/api/types';

import { buildUpdate, cellKey, type PendingEdits } from './addressModel';

/** Từ gợi ý nhanh trong ô "gọi" và ô "tự xưng". */
export const QUICK_CALL_TERMS = ['anh', 'chị', 'em', 'cô', 'chú', 'bác', 'ông', 'bà', 'cậu', 'bạn', 'mày'] as const;
export const QUICK_SELF_TERMS = ['tôi', 'em', 'anh', 'chị', 'con', 'cháu', 'tớ', 'mình', 'tao'] as const;

export interface AddressApplied {
  /** null khi không có gì khác bản đã duyệt. */
  res: AddressApproveResponse | null;
  /** Task retranslate vừa nhận (nếu có) và số câu của nó. */
  taskId: string | null;
  segments: number;
  kept: number;
}

/** Lưu các chỗ sửa (nếu khác bản trên máy chủ) rồi duyệt phiên bản mới nhất nếu chưa duyệt. */
export async function applyAddressEdits(client: QueryClient, jobId: string, edits: PendingEdits): Promise<AddressApplied> {
  let current = client.getQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId)) ?? (await client.query(addressMatrixQuery(jobId)));
  const body = buildUpdate(current, edits);
  if (body) {
    const saved = await saveAddressMatrix(jobId, body);
    applySavedMatrixToCache(client, jobId, saved);
    current = mergeSavedMatrix(current, saved);
  }
  if (current.approved_version === current.version) return { res: null, taskId: null, segments: 0, kept: 0 };
  const res = await approveAddressMatrix(jobId, current.version);
  client.setQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId), (old) => (old ? { ...old, approved_version: res.approved_version } : old));
  void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId) });
  if (isApproveQueued(res)) return { res, taskId: null, segments: 0, kept: 0 };
  void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
  return {
    res,
    taskId: res.tasks[0]?.task_id ?? null,
    segments: res.tasks.reduce((sum, t) => sum + t.segments, 0),
    kept: res.kept_manual_edits,
  };
}

/** Câu bị đổi bởi các chỗ sửa: ô from>to là câu from nói với to, tự xưng là mọi câu của người đó. */
export function affectedSegmentIds(segments: readonly Segment[], edits: PendingEdits): string[] {
  const cells = new Set(Object.keys(edits.cells));
  const selfs = new Set(Object.keys(edits.self));
  return segments
    .filter((s) => {
      if (!s.speaker) return false;
      if (selfs.has(s.speaker)) return true;
      return s.addressee !== null && cells.has(cellKey(s.speaker, s.addressee));
    })
    .map((s) => s.id);
}

/** Câu thông báo sau khi áp dụng. */
export function appliedText(applied: AddressApplied): string {
  if (applied.segments === 0) return 'Không có câu nào cần sửa.';
  const kept = applied.kept > 0 ? ` ${applied.kept} câu bạn đã sửa tay chỉ đổi từ xưng hô, phần còn lại giữ nguyên.` : '';
  return `Đang sửa ${applied.segments} câu theo cách xưng hô mới, phụ đề tự cập nhật khi xong.${kept}`;
}

/**
 * Logic thuần của trang Ma trận xưng hô (prototype Address.dc.html, F73): dòng mô tả quan hệ, giá trị đang hiện
 * của từng ô theo chỗ người dùng vừa sửa, body của PUT /address-matrix và câu "Ví dụ: …".
 *
 * Chỗ sửa chưa lưu giữ nguyên chuỗi người dùng gõ: chuỗi rỗng hoặc trùng gợi ý nghĩa là về gợi ý; null là đã
 * bấm "Về gợi ý".
 */
import type { AddressCellUpdate, AddressMatrixUpdate } from '@/api/address';
import type { AddressCell, AddressMatrix, SpeakerRelation } from '@/api/types';

/** Cột "Cả nhóm" (to là "all"). */
export const GROUP_ID = 'all';
export const GROUP_NAME = 'Cả nhóm';

export interface PendingEdits {
  /** Khoá cellKey(from, to). */
  cells: Readonly<Record<string, string | null>>;
  /** Khoá speaker_id. */
  self: Readonly<Record<string, string | null>>;
}

export const NO_EDITS: PendingEdits = { cells: {}, self: {} };

export function cellKey(from: string, to: string): string {
  return `${from}>${to}`;
}

/** Khoá ô tự xưng (đường chéo) trong focus của banner ví dụ. */
export function selfKey(speakerId: string): string {
  return cellKey(speakerId, speakerId);
}

export function hasPending(edits: PendingEdits): boolean {
  return Object.keys(edits.cells).length > 0 || Object.keys(edits.self).length > 0;
}

/** "Nam · lớn tuổi", "Nam · trẻ hơn", "Chưa rõ · cấp trên". */
export function relationMeta(relation: SpeakerRelation | null): string {
  const gender = relation?.gender === 'male' ? 'Nam' : relation?.gender === 'female' ? 'Nữ' : 'Chưa rõ';
  const parts = [gender];
  if (relation?.age_group === 'older') parts.push('lớn tuổi');
  else if (relation?.age_group === 'younger') parts.push('trẻ hơn');
  else if (relation?.age_group === 'peer') parts.push('ngang tuổi');
  if (relation?.role === 'superior') parts.push('cấp trên');
  else if (relation?.role === 'subordinate') parts.push('cấp dưới');
  else if (relation?.role === 'peer' && relation.age_group !== 'peer') parts.push('ngang hàng');
  return parts.join(' · ');
}

export function findCell(matrix: AddressMatrix, from: string, to: string): AddressCell | undefined {
  return matrix.cells.find((c) => c.from === from && c.to === to);
}

/** Chữ trong ô: chỗ đang sửa, rồi từ đã lưu, rồi gợi ý. */
export function cellValue(cell: AddressCell, edits: PendingEdits): string {
  const key = cellKey(cell.from, cell.to);
  if (key in edits.cells) {
    const pending = edits.cells[key];
    return pending ?? cell.suggested_term ?? '';
  }
  return cell.term ?? cell.suggested_term ?? '';
}

/** Ô khác gợi ý (hiện "Về gợi ý" thay cho nhãn "Gợi ý"). */
export function cellEdited(cell: AddressCell, edits: PendingEdits): boolean {
  const key = cellKey(cell.from, cell.to);
  if (key in edits.cells) {
    const pending = edits.cells[key];
    if (pending === null || pending === undefined) return false;
    const trimmed = pending.trim();
    return trimmed !== '' && trimmed !== (cell.suggested_term ?? '');
  }
  return cell.edited;
}

export function selfValue(matrix: AddressMatrix, speakerId: string, edits: PendingEdits): string {
  const suggested = matrix.suggested_self_terms[speakerId] ?? 'tôi';
  if (speakerId in edits.self) {
    const pending = edits.self[speakerId];
    return pending ?? suggested;
  }
  return matrix.self_terms[speakerId] ?? suggested;
}

export function selfEdited(matrix: AddressMatrix, speakerId: string, edits: PendingEdits): boolean {
  const suggested = matrix.suggested_self_terms[speakerId] ?? 'tôi';
  const value = selfValue(matrix, speakerId, edits).trim();
  return value !== '' && value !== suggested;
}

/**
 * Body của PUT từ các chỗ đang sửa; null khi không có gì khác bản trên máy chủ. Ô trống hoặc trùng gợi ý gửi
 * term null ("Về gợi ý") nếu ô đang là từ đã sửa; tự xưng trống thì về gợi ý.
 */
export function buildUpdate(matrix: AddressMatrix, edits: PendingEdits): AddressMatrixUpdate | null {
  const cells: AddressCellUpdate[] = [];
  for (const [key, pending] of Object.entries(edits.cells)) {
    const [from, to] = key.split('>');
    if (!from || !to) continue;
    const cell = findCell(matrix, from, to);
    if (!cell) continue;
    const trimmed = pending?.trim() ?? '';
    const backToSuggestion = trimmed === '' || trimmed === (cell.suggested_term ?? '');
    if (backToSuggestion) {
      if (cell.edited) cells.push({ from, to, term: null });
    } else if (trimmed !== cell.term || !cell.edited) {
      cells.push({ from, to, term: trimmed });
    }
  }
  const selfTerms: Record<string, string> = {};
  for (const [speakerId, pending] of Object.entries(edits.self)) {
    const suggested = matrix.suggested_self_terms[speakerId] ?? 'tôi';
    const trimmed = pending?.trim() ?? '';
    const next = trimmed === '' ? suggested : trimmed;
    if (next !== (matrix.self_terms[speakerId] ?? suggested)) selfTerms[speakerId] = next;
  }
  if (cells.length === 0 && Object.keys(selfTerms).length === 0) return null;
  const body: AddressMatrixUpdate = { version: matrix.version };
  if (cells.length > 0) body.cells = cells;
  if (Object.keys(selfTerms).length > 0) body.self_terms = selfTerms;
  return body;
}

/** Bỏ các chỗ sửa đã gửi đi mà người dùng chưa gõ thêm (so với lúc gửi). */
export function dropSent(current: PendingEdits, sent: PendingEdits): PendingEdits {
  const cells: Record<string, string | null> = {};
  for (const [key, value] of Object.entries(current.cells)) {
    if (!(key in sent.cells) || sent.cells[key] !== value) cells[key] = value;
  }
  const self: Record<string, string | null> = {};
  for (const [key, value] of Object.entries(current.self)) {
    if (!(key in sent.self) || sent.self[key] !== value) self[key] = value;
  }
  return { cells, self };
}

/** Ô chọn sẵn cho banner ví dụ: cặp nói với nhau nhiều câu nhất. */
export function defaultFocus(matrix: AddressMatrix): string | null {
  const best = matrix.cells
    .filter((c) => c.line_count > 0 && c.to !== GROUP_ID)
    .sort((a, b) => b.line_count - a.line_count)[0];
  if (best) return cellKey(best.from, best.to);
  const first = matrix.speakers[0];
  return first ? selfKey(first.id) : null;
}

export interface ExampleParts {
  from: string;
  /** null với tự xưng. */
  to: string | null;
  verb: 'gọi' | 'tự xưng';
  term: string;
}

/** "Ví dụ: Nhân vật 2 gọi Lão Trương là “ông”." theo ô đang chọn. */
export function exampleParts(matrix: AddressMatrix, focus: string | null, edits: PendingEdits): ExampleParts | null {
  if (!focus) return null;
  const [from, to] = focus.split('>');
  if (!from || !to) return null;
  const nameOf = (id: string) => (id === GROUP_ID ? GROUP_NAME : (matrix.speakers.find((s) => s.id === id)?.name ?? ''));
  if (from === to) {
    return { from: nameOf(from), to: null, verb: 'tự xưng', term: selfValue(matrix, from, edits).trim() || '…' };
  }
  const cell = findCell(matrix, from, to);
  if (!cell) return null;
  return { from: nameOf(from), to: nameOf(to), verb: 'gọi', term: cellValue(cell, edits).trim() || '…' };
}

/**
 * Logic thuần của Cách xưng hô (docs/adr/1033, 1035): dòng mô tả quan hệ, giá trị đang hiện của từng ô theo chỗ
 * người dùng vừa sửa và body của PUT /address-matrix.
 *
 * Chỗ sửa chưa lưu giữ nguyên chuỗi người dùng gõ: chuỗi rỗng hoặc trùng gợi ý nghĩa là về gợi ý; null là đã
 * bấm "Về gợi ý".
 */
import type { AddressCellUpdate, AddressMatrixUpdate, SpeakerGender } from '@/api/address';
import type { AddressCell, AddressMatrix, SpeakerRelation } from '@/api/types';

/** Cột "Cả nhóm" (to là "all"). */
export const GROUP_ID = 'all';
export const GROUP_NAME = 'Cả nhóm';

export interface PendingEdits {
  /** Khoá cellKey(from, to). */
  cells: Readonly<Record<string, string | null>>;
  /** Khoá speaker_id. */
  self: Readonly<Record<string, string | null>>;
  /** Giới tính đang chọn, khoá speaker_id (docs/adr/1036); lưu ngay khi bấm. */
  genders?: Readonly<Record<string, SpeakerGender>>;
}

export const NO_EDITS: PendingEdits = { cells: {}, self: {} };

export function cellKey(from: string, to: string): string {
  return `${from}>${to}`;
}

export function hasPending(edits: PendingEdits): boolean {
  return (
    Object.keys(edits.cells).length > 0 ||
    Object.keys(edits.self).length > 0 ||
    Object.keys(edits.genders ?? {}).length > 0
  );
}

/** Giới tính đang hiện của nhân vật: chỗ vừa bấm, rồi giới tính trên máy chủ. */
export function genderValue(matrix: AddressMatrix, speakerId: string, edits: PendingEdits): SpeakerGender {
  const pending = edits.genders ?? {};
  if (speakerId in pending) return pending[speakerId] ?? null;
  return matrix.speakers.find((s) => s.id === speakerId)?.relation?.gender ?? null;
}

/** Vai vế hiện cạnh tên ("cấp trên", "cấp dưới", "ngang hàng"); rỗng khi chưa rõ. Giới tính sửa bằng nút riêng. */
export function roleLabel(relation: SpeakerRelation | null): string {
  if (relation?.role === 'superior') return 'cấp trên';
  if (relation?.role === 'subordinate') return 'cấp dưới';
  if (relation?.role === 'peer') return 'ngang hàng';
  return '';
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
  const genders: Record<string, SpeakerGender> = {};
  for (const [speakerId, gender] of Object.entries(edits.genders ?? {})) {
    const speaker = matrix.speakers.find((s) => s.id === speakerId);
    if (speaker && (speaker.relation?.gender ?? null) !== gender) genders[speakerId] = gender;
  }
  if (cells.length === 0 && Object.keys(selfTerms).length === 0 && Object.keys(genders).length === 0) return null;
  const body: AddressMatrixUpdate = { version: matrix.version };
  if (Object.keys(genders).length > 0) body.genders = genders;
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
  const sentGenders = sent.genders ?? {};
  const genders: Record<string, SpeakerGender> = {};
  for (const [key, value] of Object.entries(current.genders ?? {})) {
    if (!(key in sentGenders) || sentGenders[key] !== value) genders[key] = value;
  }
  return Object.keys(genders).length > 0 ? { cells, self, genders } : { cells, self };
}

/**
 * Dòng báo sau khi đổi giới tính của một nhân vật (docs/adr/1036): các từ máy chủ vừa đổi theo, ví dụ
 * "Đã đổi theo giới tính mới: Nhân vật 2 gọi “ông” → “bà”, tự xưng “anh” → “chị”."
 */
export function genderChangeNote(before: AddressMatrix, after: AddressMatrix, speakerId: string): string {
  const nameOf = (id: string) =>
    id === GROUP_ID ? GROUP_NAME.toLowerCase() : (after.speakers.find((s) => s.id === id)?.name ?? id);
  const changes: string[] = [];
  for (const cell of after.cells) {
    if (cell.to !== speakerId || cell.line_count === 0) continue;
    const old = findCell(before, cell.from, cell.to)?.term ?? null;
    if (old && cell.term && old !== cell.term) changes.push(`${nameOf(cell.from)} gọi “${old}” → “${cell.term}”`);
  }
  const oldSelf = selfValue(before, speakerId, NO_EDITS);
  const newSelf = selfValue(after, speakerId, NO_EDITS);
  if (oldSelf !== newSelf) changes.push(`tự xưng “${oldSelf}” → “${newSelf}”`);
  return changes.length > 0
    ? `Đã đổi theo giới tính mới: ${changes.join(', ')}.`
    : 'Các từ gọi đang dùng không phân biệt nam nữ nên giữ nguyên.';
}


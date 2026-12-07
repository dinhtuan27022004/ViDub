/**
 * Lời hiển thị cho khối story (máy đọc hiểu kịch bản và vai vế, docs/adr/1011): bối cảnh, hồ sơ nhân vật, quan hệ.
 */
import type { JobStory, StoryRelation } from '@/api/types';

export const ERA: Record<string, string> = {
  ancient: 'Cổ trang',
  early_modern: 'Cận đại',
  modern: 'Hiện đại',
  future: 'Tương lai',
  fantasy: 'Giả tưởng',
};
export const TONE: Record<string, string> = { formal: 'trang trọng', neutral: 'bình thường', informal: 'thân mật' };
const RELATION: Record<string, string> = {
  family: 'gia đình',
  work: 'công việc',
  teacher_student: 'thầy trò',
  friends: 'bạn bè',
  romantic: 'tình cảm',
  hostile: 'đối đầu',
  strangers: 'người lạ',
  other: 'quan hệ khác',
};
const AGE: Record<string, string> = {
  child: 'trẻ em',
  teen: 'thiếu niên',
  young_adult: 'thanh niên',
  adult: 'người lớn',
  middle_aged: 'trung niên',
  elderly: 'cao tuổi',
};
const GENDER: Record<string, string> = { male: 'nam', female: 'nữ' };

/** Một dòng quan hệ: “Lão Trương – Cô Lan: gia đình (bố con). Lão Trương vai trên. Lão Trương gọi “con”, xưng “bố”.” */
export function relationText(rel: StoryRelation, nameOf: (id: string) => string): string {
  const a = nameOf(rel.a);
  const b = nameOf(rel.b);
  const kind = rel.type ? (RELATION[rel.type] ?? rel.type) : null;
  const parts: string[] = [`${a} – ${b}${kind ? `: ${kind}` : ''}${rel.detail ? ` (${rel.detail})` : ''}.`];
  if (rel.senior) parts.push(`${nameOf(rel.senior)} vai trên.`);
  const calls = (who: string, term: string | null, self: string | null) =>
    term || self ? `${who}${term ? ` gọi “${term}”` : ''}${term && self ? ',' : ''}${self ? ` xưng “${self}”` : ''}.` : null;
  const aCalls = calls(a, rel.a_calls_b, rel.a_self);
  const bCalls = calls(b, rel.b_calls_a, rel.b_self);
  if (aCalls) parts.push(aCalls);
  if (bCalls) parts.push(bCalls);
  return parts.join(' ');
}

/** “nam, trung niên, chủ quán” từ hồ sơ nhân vật máy hiểu được. */
export function characterText(info: JobStory['characters'][string]): string {
  return [
    info.gender ? GENDER[info.gender] : null,
    info.age_group ? AGE[info.age_group] : null,
    info.role,
  ]
    .filter((x): x is string => Boolean(x))
    .join(', ');
}

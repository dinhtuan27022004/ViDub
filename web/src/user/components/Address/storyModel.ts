/**
 * Lời hiển thị cho khối story (máy đọc hiểu kịch bản và vai vế, docs/adr/1011) ở đầu ngăn Cách xưng hô (UC08): bối
 * cảnh, hồ sơ nhân vật, quan hệ. Từ gọi và tự xưng chỉ hiện trong ma trận (nguồn duy nhất, người dùng sửa được), nên
 * dòng quan hệ không nhắc lại để khỏi lệch khi ma trận đã đổi.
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
const GENDER: Record<string, string> = { male: 'nam', female: 'nữ' };

/** Một dòng quan hệ: “Lão Trương – Cô Lan: gia đình (bố con). Lão Trương vai trên.” */
export function relationText(rel: StoryRelation, nameOf: (id: string) => string): string {
  const a = nameOf(rel.a);
  const b = nameOf(rel.b);
  const kind = rel.type ? (RELATION[rel.type] ?? rel.type) : null;
  const parts: string[] = [`${a} – ${b}${kind ? `: ${kind}` : ''}${rel.detail ? ` (${rel.detail})` : ''}.`];
  if (rel.senior) parts.push(`${nameOf(rel.senior)} vai trên.`);
  return parts.join(' ');
}

/** “nam, chủ quán” từ hồ sơ nhân vật máy hiểu được (không hiện nhóm tuổi). */
export function characterText(info: JobStory['characters'][string]): string {
  return [info.gender ? GENDER[info.gender] : null, info.role]
    .filter((x): x is string => Boolean(x))
    .join(', ');
}

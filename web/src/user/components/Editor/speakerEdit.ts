/**
 * Đổi người nói của một câu ở Duyệt phụ đề (ADR 1005): chữ trên menu và thông báo sau khi lưu. Prototype chưa có
 * thao tác này nên chữ viết theo giọng văn của màn Thông tin nhân vật ("Gộp nhân vật") và liệt kê trong ADR.
 */

export const SPEAKER_SWITCH_TIP = 'Đổi người nói của câu này';
export const SPEAKER_SWITCH_TITLE = 'Câu này do ai nói?';
export const SPEAKER_SPLIT_ACTION = 'Tách thành nhân vật mới';
export const SPEAKER_SPLIT_HINT = 'Dùng khi câu này là của một người khác chưa có trong danh sách.';
/** Cùng chữ với thông báo giữ tiếng gốc khi video đã có (EditorPage). */
const AFTER_NOTE = 'Video chỉ đổi sau khi bạn bấm “Tạo lại video với các thay đổi”.';

export interface SpeakerEditOutcome {
  kind: 'assign' | 'split';
  /** Tên nhân vật nhận câu (hoặc nhân vật mới). */
  name: string;
  /** Tên các nhân vật bị bỏ vì không còn câu nào. */
  removedNames: readonly string[];
  /** Nhân vật mới chưa có đoạn giọng mẫu và không dùng giọng có sẵn. */
  missingSample: boolean;
  /** Câu đã có lời tiếng Việt (cần dịch lại cho đúng xưng hô của cặp người nói mới). */
  hadVi: boolean;
  /** Video đã có (chế độ sửa sau khi lồng). */
  after: boolean;
}

export function speakerEditMessage(o: SpeakerEditOutcome): string {
  const parts = [
    o.kind === 'assign'
      ? `Đã chuyển câu này sang ${o.name}.`
      : `Đã tách câu này thành ${o.name}. Bạn đặt tên và chọn giọng cho nhân vật này ở Thông tin nhân vật.`,
  ];
  if (o.kind === 'split' && o.missingSample) {
    parts.push(`${o.name} chưa có đoạn giọng mẫu vì lời quá ngắn, bạn hãy chọn một giọng có sẵn.`);
  }
  if (o.removedNames.length > 0) {
    parts.push(`${o.removedNames.join(', ')} không còn câu nào nên đã được bỏ khỏi danh sách nhân vật.`);
  }
  if (o.hadVi) parts.push('Lời tiếng Việt của câu cần dịch lại cho đúng cách xưng hô.');
  if (o.after) parts.push(AFTER_NOTE);
  return parts.join(' ');
}

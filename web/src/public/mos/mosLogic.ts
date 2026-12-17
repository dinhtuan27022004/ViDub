/**
 * Logic thuần của trang khảo sát MOS công khai (prototype MosRate.dc.html, Luồng 4 của kế hoạch): câu hỏi, thang
 * điểm, lưu phiên trên máy, câu còn thiếu, mã lượt trả lời. Không phụ thuộc React để unit test được.
 */
import type { MosCriterion, MosCriterionKey, MosItem, MosRating } from '@/api/mos';

/** Thang điểm 1–5 (nguyên văn kế hoạch). */
export const SCALE = ['Rất kém', 'Kém', 'Tạm được', 'Tốt', 'Rất tốt'] as const;

export interface QuestionDef {
  key: MosCriterionKey;
  n: number;
  question: string;
  /** Tên ngắn trên nút chuyển câu hỏi. */
  short: string;
  tip: string;
  lo: string;
  hi: string;
}

export const QUESTIONS: readonly QuestionDef[] = [
  {
    key: 'naturalness',
    n: 1,
    question: 'Giọng nghe có tự nhiên không?',
    short: 'Tự nhiên',
    tip: 'Để ý ngữ điệu, chỗ ngắt nghỉ và dấu thanh, như khi nghe một người đang nói.',
    lo: 'nghe rõ là máy đọc',
    hi: 'như người thật đang nói',
  },
  {
    key: 'similarity',
    n: 2,
    question: 'Giọng có giống giọng gốc của nhân vật không?',
    short: 'Giống giọng gốc',
    tip: 'Nghe giọng thật của nhân vật (nói tiếng gốc) rồi so với đoạn lồng tiếng. Chỉ so chất giọng, không cần hiểu lời.',
    lo: 'như hai người khác nhau',
    hi: 'như cùng một người',
  },
  {
    key: 'sync',
    n: 3,
    question: 'Lời nói có khớp với khẩu hình và thời gian không?',
    short: 'Khớp khẩu hình',
    tip: 'Xem đoạn phim: lời Việt có bắt đầu và dừng đúng lúc nhân vật mở miệng không?',
    lo: 'lệch rõ so với khẩu hình',
    hi: 'khớp hoàn toàn',
  },
];

/** Câu hỏi của bộ (theo criteria của phiên); câu chữ lấy của máy chủ nếu có. */
export function questionsFor(criteria: readonly MosCriterion[] | undefined): QuestionDef[] {
  if (!criteria?.length) return QUESTIONS.slice();
  const out: QuestionDef[] = [];
  for (const q of QUESTIONS) {
    const c = criteria.find((x) => x.key === q.key);
    if (c) out.push({ ...q, question: c.label || q.question });
  }
  return out;
}

/** Câu hỏi áp dụng cho một bài: câu khớp khẩu hình chỉ hỏi khi bài có đoạn phim. */
export function questionsForItem(questions: readonly QuestionDef[], item: Pick<MosItem, 'video_url'>): QuestionDef[] {
  return questions.filter((q) => q.key !== 'sync' || item.video_url !== null);
}

export interface Answer {
  naturalness?: number;
  similarity?: number;
  sync?: number;
  comment?: string;
}

/** Số thứ tự (1, 2, 3) của câu hỏi còn thiếu ở một bài. */
export function missingQuestions(questions: readonly QuestionDef[], answer: Answer | undefined): number[] {
  return questions.filter((q) => !answer?.[q.key]).map((q) => q.n);
}

export function hasAnyScore(answer: Answer | undefined): boolean {
  return Boolean(answer?.naturalness ?? answer?.similarity ?? answer?.sync);
}

/** Một dòng gửi POST .../ratings: sync null ở bài không có đoạn phim, nhận xét rỗng là null. */
export function toRating(item: MosItem, answer: Answer): MosRating {
  const comment = answer.comment?.trim() ?? '';
  return {
    item_id: item.item_id,
    naturalness: answer.naturalness ?? 0,
    similarity: answer.similarity ?? null,
    sync: item.video_url !== null ? (answer.sync ?? null) : null,
    comment: comment === '' ? null : comment,
  };
}

/** Vị trí bài đầu tiên chưa chấm; đã chấm hết thì trả độ dài danh sách. */
export function firstUnratedIndex(items: readonly Pick<MosItem, 'item_id'>[], rated: ReadonlySet<string>): number {
  const idx = items.findIndex((it) => !rated.has(it.item_id));
  return idx < 0 ? items.length : idx;
}

/** Số câu đã chấm trong danh sách bài. */
export function ratedCount(items: readonly Pick<MosItem, 'item_id'>[], rated: ReadonlySet<string>): number {
  return items.filter((it) => rated.has(it.item_id)).length;
}

/** Khoảng nửa phút mỗi câu: "khoảng 12 phút". */
export function minutesLeft(remaining: number): number {
  return Math.max(1, Math.round(remaining * 0.5));
}

/** Mã đọc to được: "5q8w2e3r" hoặc "5Q8W-2E3R" → "5Q8W-2E3R". */
export function friendlyCode(code: string): string {
  const raw = code.replace(/^mos_/i, '').replace(/[^0-9a-z]/gi, '').toUpperCase();
  return raw.length === 8 ? `${raw.slice(0, 4)}-${raw.slice(4)}` : code.toUpperCase();
}

export function joinVi(items: readonly string[]): string {
  if (items.length < 2) return items.join('');
  return `${items.slice(0, -1).join(', ')} và ${items[items.length - 1] ?? ''}`;
}

/** Độ dài theo ký tự hiển thị. */
export function charLength(text: string): number {
  return Array.from(text).length;
}

/* ------------------------------------------------------------------ lưu trên máy */

/** localStorage giữ phiên đang làm theo từng bộ để mở lại link trên cùng máy thì làm tiếp. */
export function storageKey(setId: string): string {
  return `vidub.mos.${setId}`;
}

export interface StoredSession {
  sessionId: string;
}

export function readStoredSession(setId: string): StoredSession | null {
  try {
    const raw = window.localStorage.getItem(storageKey(setId));
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (parsed && typeof parsed === 'object' && 'sessionId' in parsed && typeof parsed.sessionId === 'string') {
      return { sessionId: parsed.sessionId };
    }
    return null;
  } catch {
    return null;
  }
}

export function writeStoredSession(setId: string, value: StoredSession | null): void {
  try {
    if (value) window.localStorage.setItem(storageKey(setId), JSON.stringify(value));
    else window.localStorage.removeItem(storageKey(setId));
  } catch {
    // Trình duyệt chặn lưu trữ: vẫn làm được, chỉ là không làm tiếp được trên máy này.
  }
}

/* ------------------------------------------------------------------ kiểm tra tai nghe */

export type Ear = 'left' | 'right';

/** Tiếng bíp lần 1 ở tai phải, lần 2 ở tai trái, xen kẽ như prototype. */
export function toneSide(plays: number): Ear {
  return plays % 2 === 0 ? 'right' : 'left';
}

export const EAR_TEXT: Record<Ear, string> = { left: 'tai trái', right: 'tai phải' };

export const TONE_SECONDS = 1.5;
export const TONE_HZ = 1000;

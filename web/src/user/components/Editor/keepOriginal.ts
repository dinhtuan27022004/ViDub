/**
 * Câu giữ tiếng gốc (ADR 0997): câu không lời (tiếng hét, tiếng cười, cảm thán) không dịch, không lồng tiếng; video
 * phát giọng gốc của diễn viên ở khoảng đó. Logic thuần cho trang Duyệt phụ đề: nhãn, phụ đề trên khung, audio của
 * trình trộn track, lọc câu khi kiểm câu thiếu lời. Không phụ thuộc React để unit test.
 */
import type { Segment } from '@/api/types';

/** Nhãn mờ thay ô lời tiếng Việt của câu giữ tiếng gốc. */
export const KEEP_ORIGINAL_CHIP = 'Giữ tiếng gốc (tiếng hét, cảm thán)';
/** Nhãn ngắn ở dòng câu trong danh sách. */
export const KEEP_ORIGINAL_SHORT = 'Giữ tiếng gốc';
/** Lời giải thích dưới nhãn trong câu đang mở. */
export const KEEP_ORIGINAL_HELP = 'Câu này không được dịch và lồng tiếng: video giữ nguyên giọng gốc của diễn viên.';
/** Nút của câu thường: chuyển câu sang giữ tiếng gốc. */
export const KEEP_ORIGINAL_ACTION = 'Giữ tiếng gốc';
export const KEEP_ORIGINAL_ACTION_TIP = 'Không dịch câu này, video giữ giọng gốc (tiếng hét, cảm thán)';
/** Nút của câu giữ tiếng gốc: dịch và lồng tiếng câu này. */
export const TRANSLATE_LINE_ACTION = 'Dịch câu này';
/** Phụ đề trên khung khi câu chưa có lời. */
export const MISSING_VI_SUBTITLE = '[Chưa có lời tiếng Việt]';

export function isKeptOriginal(segment: Pick<Segment, 'keep_original'> | null | undefined): boolean {
  return segment?.keep_original === true;
}

/** Các câu cần lời tiếng Việt (bỏ câu giữ tiếng gốc) để kiểm câu thiếu lời hay quá dài. */
export function dubbedSegments<T extends Pick<Segment, 'keep_original'>>(segments: readonly T[]): T[] {
  return segments.filter((segment) => !isKeptOriginal(segment));
}

/**
 * Dòng tiếng Việt của phụ đề trên khung: câu giữ tiếng gốc không có (chỉ còn câu gốc), câu chưa có lời hiện
 * "[Chưa có lời tiếng Việt]".
 */
export function subtitleVi(segment: Pick<Segment, 'keep_original'>, vi: string | null): string {
  if (isKeptOriginal(segment)) return '';
  return !vi || vi.trim() === '' ? MISSING_VI_SUBTITLE : vi;
}

/**
 * Audio của câu khi trình trộn phát theo track trên video đã lồng tiếng: câu giữ tiếng gốc phát stem giọng gốc,
 * câu có giọng Việt phát giọng Việt, còn lại không có gì để phát.
 */
export function dubbedClipKind(segment: Pick<Segment, 'keep_original' | 'tts'> | undefined): 'vocals' | 'tts' | null {
  if (!segment) return null;
  if (isKeptOriginal(segment)) return 'vocals';
  return segment.tts?.status === 'done' ? 'tts' : null;
}

/**
 * Audio của câu khi nghe video bằng giọng Việt lúc đang duyệt (chưa có video lồng tiếng, ADR 1007): câu có giọng
 * Việt khớp lời hiện tại phát giọng Việt; câu giữ tiếng gốc, câu chưa có giọng hoặc giọng đã cũ (vừa sửa lời) phát
 * giọng gốc để vẫn nghe được người nói.
 */
export function reviewClipKind(segment: Pick<Segment, 'keep_original' | 'tts'> | undefined): 'vocals' | 'tts' | null {
  if (!segment) return null;
  if (isKeptOriginal(segment)) return 'vocals';
  return segment.tts?.status === 'done' && !segment.tts.stale ? 'tts' : 'vocals';
}

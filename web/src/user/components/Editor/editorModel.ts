/**
 * Logic thuần của trang Duyệt phụ đề (prototype Editor.dc.html): độ dài câu so với vi_max_chars, nhãn thân thiện
 * của từng câu, câu đang phát theo thời điểm, cửa sổ dòng thời gian, trạng thái trang theo job. Không phụ thuộc
 * React để unit test.
 */
import type { Job, Segment, Speaker } from '@/api/types';
import type { Tone } from '@/shared/theme/tokens';
import { formatDuration } from '@/shared/format';

/* ------------------------------------------------------------------ độ dài câu */

/** Số ký tự của lời Việt, đếm theo điểm mã như máy chủ (len của Python). */
export function viLength(vi: string | null | undefined): number {
  return vi ? Array.from(vi).length : 0;
}

/** Câu chưa có lời tiếng Việt (null hoặc chỉ có khoảng trắng). */
export function isMissingVi(vi: string | null | undefined): boolean {
  return !vi || vi.trim() === '';
}

export type FitLevel = 'fit' | 'long' | 'too_long';

export interface Fit {
  level: FitLevel;
  /** "Vừa khít", "Hơi dài" (tới 120%), "Quá dài". */
  label: string;
  over: boolean;
  /** "24 / 46 ký tự". */
  text: string;
}

/** Độ dài câu so với số ký tự vừa thời gian nhân vật nói (prototype: fit). */
export function fitOf(length: number, max: number): Fit {
  const ratio = max > 0 ? length / max : length > 0 ? Number.POSITIVE_INFINITY : 0;
  const level: FitLevel = ratio <= 1 ? 'fit' : ratio <= 1.2 ? 'long' : 'too_long';
  const label = level === 'fit' ? 'Vừa khít' : level === 'long' ? 'Hơi dài' : 'Quá dài';
  return { level, label, over: ratio > 1, text: `${length} / ${max} ký tự` };
}

/** Câu dài hơn số ký tự cho phép, theo lời đang hiện (bản nháp nếu đang gõ). */
export function isTooLong(vi: string | null | undefined, max: number): boolean {
  return !isMissingVi(vi) && viLength(vi) > max;
}

/* ------------------------------------------------------------------ nhãn của câu */

/**
 * Nhãn thân thiện (5.11 của prototype). `check` gộp address_mismatch (lệch xưng hô) và low_confidence (có thể nghe
 * nhầm) thành một nhãn "Cần kiểm tra" (ADR 0920).
 */
export type FlagKey = 'missing' | 'too_long' | 'check' | 'overlap' | 'edited' | 'needs_voice' | 'new_voice';

export interface FlagView {
  key: FlagKey;
  label: string;
  tone: Tone;
  tip: string;
  /** Nút chính của nhãn trong câu đang mở. */
  action: string | null;
  /** Nút phụ dạng liên kết ("Đã kiểm tra xong"). */
  action2: string | null;
}

export type EditorMode = 'review' | 'after';

export interface FlagContext {
  /** Lời đang hiện (bản nháp khi đang gõ). */
  vi: string | null;
  mode: EditorMode;
  /** Người dùng đã bấm "Đã kiểm tra xong" ở câu này. */
  checked: boolean;
  /** Câu vừa có giọng mới trong lần xem này (sau khi video đã xong). */
  freshVoice: boolean;
  /** Lời đang hiện khác lời đã lưu (đang chờ tự lưu). */
  dirty: boolean;
}

const VOICE_STALE_TIP = 'Câu này đã đổi nên cần đọc lại giọng. Hệ thống làm việc này khi bạn tạo lại video.';

export function flagView(key: FlagKey, segment: Segment, ctx: FlagContext): FlagView {
  switch (key) {
    case 'missing':
      return {
        key,
        label: 'Chưa có lời Việt',
        tone: 'danger',
        tip: 'Câu này chưa có lời tiếng Việt nên chưa lồng giọng được.',
        action: 'Dịch giúp tôi',
        action2: null,
      };
    case 'too_long': {
      const fit = fitOf(viLength(ctx.vi), segment.vi_max_chars);
      return {
        key,
        // "Hơi dài" thành "Quá dài" khi vượt 120%, khớp thanh độ dài.
        label: fit.over ? fit.label : 'Hơi dài',
        tone: 'danger',
        tip: 'Câu này hơi dài so với thời gian nhân vật nói, giọng đọc sẽ bị nhanh.',
        action: 'Rút gọn giúp tôi',
        action2: null,
      };
    }
    case 'check':
      return {
        key,
        label: 'Cần kiểm tra',
        tone: 'warning',
        tip: segment.flags.address_mismatch
          ? 'Cách xưng hô trong câu này có thể chưa khớp ma trận xưng hô. Bạn nghe đoạn gốc; nếu chưa đúng thì sửa thẳng lời tiếng Việt ở ô phía trên.'
          : 'Có thể nghe nhầm. Bạn nghe đoạn gốc; nếu lời dịch chưa đúng ý thì sửa thẳng lời tiếng Việt ở ô phía trên.',
        action: 'Nghe đoạn gốc',
        action2: 'Đã kiểm tra xong',
      };
    case 'overlap':
      return {
        key,
        label: 'Hai người nói cùng lúc',
        tone: 'violet',
        tip: 'Ở đoạn này hai nhân vật nói chồng lên nhau, bạn nghe lại đoạn gốc để chắc lời dịch đúng.',
        action: 'Nghe đoạn gốc',
        action2: null,
      };
    case 'edited':
      return {
        key,
        label: 'Đã sửa',
        tone: 'info',
        tip: 'Bạn đã sửa câu này. Hệ thống đã tự lưu và sẽ dùng bản mới khi lồng tiếng.',
        action: null,
        action2: null,
      };
    case 'needs_voice':
      return {
        key,
        label: 'Cần đọc lại giọng',
        tone: 'neutral',
        tip: VOICE_STALE_TIP,
        action: 'Nghe giọng mới',
        action2: null,
      };
    case 'new_voice':
      return {
        key,
        label: 'Đã có giọng mới',
        tone: 'success',
        tip: 'Giọng mới của câu này đã sẵn sàng. Video chỉ đổi sau khi bạn tạo lại video.',
        action: 'Nghe lại',
        action2: null,
      };
  }
}

/** Các nhãn của một câu theo thứ tự hiện (prototype: flagKeys). */
export function segmentFlagKeys(segment: Segment, ctx: FlagContext): FlagKey[] {
  const keys: FlagKey[] = [];
  const missing = isMissingVi(ctx.vi);
  if (missing) keys.push('missing');
  // Lời đang sửa thì đo lại theo bản nháp; còn lại tin cờ của máy chủ (dài cả khi giọng vượt khe thời gian).
  const tooLong = !missing && (isTooLong(ctx.vi, segment.vi_max_chars) || (!ctx.dirty && segment.flags.too_long));
  if (tooLong) keys.push('too_long');
  if (!ctx.checked && (segment.flags.address_mismatch || segment.flags.low_confidence)) keys.push('check');
  if (segment.flags.overlap) keys.push('overlap');
  if (ctx.mode === 'review' && (segment.vi_edited || ctx.dirty)) keys.push('edited');
  if (ctx.mode === 'after') {
    if (ctx.freshVoice && segment.tts?.stale !== true) keys.push('new_voice');
    else if (!missing && (segment.tts?.stale === true || ctx.dirty)) keys.push('needs_voice');
  }
  return keys;
}

/* ------------------------------------------------------------------ thời gian */

/** m:ss như prototype (làm tròn xuống tới giây). */
export function clock(seconds: number): string {
  return formatDuration(seconds);
}

/** "1:23–1:26". */
export function rangeLabel(segment: Pick<Segment, 'start' | 'end'>): string {
  return `${clock(segment.start)}–${clock(segment.end)}`;
}

/** Nhãn câu dùng trong lời báo và nút Hoàn tác: "câu lúc 1:23". */
export function segmentLabel(segment: Pick<Segment, 'start'>): string {
  return `câu lúc ${clock(segment.start)}`;
}

const EPS = 1e-6;

/**
 * Câu đang nói tại thời điểm t (danh sách sắp theo start). Khi hai câu chồng nhau, lấy câu bắt đầu sau cùng như
 * prototype (rowAt).
 */
export function segmentAt<T extends Pick<Segment, 'start' | 'end'>>(segments: readonly T[], t: number): T | null {
  // Tìm nhị phân câu cuối cùng có start <= t rồi lùi lại tới khi gặp câu còn phủ t.
  let lo = 0;
  let hi = segments.length - 1;
  let last = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const item = segments[mid];
    if (item && item.start <= t + EPS) {
      last = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  for (let i = last; i >= 0 && i >= last - 8; i -= 1) {
    const item = segments[i];
    if (item && item.start <= t + EPS && t < item.end - EPS) return item;
  }
  return null;
}

export interface TimelineWindow {
  from: number;
  to: number;
}

/** Bề rộng cửa sổ dòng thời gian (giây), gần bằng đoạn 31 giây của prototype. */
export const TIMELINE_SPAN = 30;

/** Cửa sổ dòng thời gian chứa thời điểm t; video ngắn hơn một cửa sổ thì hiện cả video. */
export function timelineWindow(t: number, duration: number, span = TIMELINE_SPAN): TimelineWindow {
  const total = Math.max(0, duration);
  if (total <= span) return { from: 0, to: Math.max(total, 1) };
  const from = Math.min(Math.max(0, Math.floor(Math.max(0, t) / span) * span), Math.max(0, total - span));
  return { from, to: Math.min(total, from + span) };
}

/** Vị trí và bề rộng (phần trăm) của một câu trong cửa sổ; null khi câu nằm ngoài cửa sổ. */
export function blockPlacement(
  segment: Pick<Segment, 'start' | 'end'>,
  view: TimelineWindow,
): { left: number; width: number } | null {
  if (segment.end <= view.from || segment.start >= view.to) return null;
  const span = view.to - view.from;
  const start = Math.max(segment.start, view.from);
  const end = Math.min(segment.end, view.to);
  return { left: ((start - view.from) / span) * 100, width: Math.max(0.4, ((end - start) / span) * 100) };
}

/* ------------------------------------------------------------------ nhân vật */

export interface SpeakerInfo {
  id: string;
  name: string;
  /** Vị trí trong bảng màu nhân vật (0–5, lặp lại khi nhiều hơn). */
  palette: number;
}

export const PALETTE_SIZE = 6;

/** Tên và màu của nhân vật theo thứ tự danh sách nhân vật; câu chưa có nhân vật dùng "Nhân vật chưa rõ". */
export function speakerDirectory(speakers: readonly Pick<Speaker, 'id' | 'name' | 'label'>[]): Map<string, SpeakerInfo> {
  const map = new Map<string, SpeakerInfo>();
  speakers.forEach((speaker, index) => {
    map.set(speaker.id, {
      id: speaker.id,
      name: speaker.name.trim() || speaker.label,
      palette: index % PALETTE_SIZE,
    });
  });
  return map;
}

export const UNKNOWN_SPEAKER: SpeakerInfo = { id: '', name: 'Nhân vật chưa rõ', palette: PALETTE_SIZE - 1 };

export function speakerOf(directory: ReadonlyMap<string, SpeakerInfo>, speakerId: string | null): SpeakerInfo {
  return (speakerId ? directory.get(speakerId) : undefined) ?? UNKNOWN_SPEAKER;
}

/* ------------------------------------------------------------------ ngôn ngữ gốc */

/** Mã ngôn ngữ gốc của job cho thuộc tính lang: ngôn ngữ đã nhận ra, nếu chưa có thì ngôn ngữ đã chọn. */
export function sourceLang(job: Pick<Job, 'detected_lang' | 'options'> | null | undefined): string {
  const detected = job?.detected_lang;
  if (detected) return detected;
  const chosen = job?.options.source_lang;
  return chosen && chosen !== 'auto' ? chosen : 'zh';
}

/** Nhãn ô lời gốc: "Tiếng Trung", "Tiếng Anh". */
export function sourceLangLabel(lang: string): string {
  if (lang.startsWith('zh') || lang === 'yue') return 'Tiếng Trung';
  if (lang.startsWith('en')) return 'Tiếng Anh';
  return 'Lời gốc';
}

/* ------------------------------------------------------------------ trạng thái trang */

/**
 * - review: chờ duyệt, sửa được, nút chính "Tiếp tục";
 * - after: video đã xong, sửa được, nút chính "Tạo lại video với các thay đổi";
 * - dubbing / rerendering: đang lồng tiếng hoặc đang tạo lại video, khoá sửa;
 * - preparing: phụ đề chưa dịch xong (chờ nhân vật, đang dịch);
 * - stopped: video gặp sự cố hoặc đã huỷ sau khi có phụ đề, vẫn sửa được nhưng không có nút lồng tiếng ở đây.
 */
export type EditorPhase = 'review' | 'after' | 'dubbing' | 'rerendering' | 'preparing' | 'stopped';

function stageReached(job: Job, name: 'translate' | 'tts'): boolean {
  const stage = job.stages.find((s) => s.name === name);
  return stage?.status === 'done' || stage?.status === 'skipped';
}

export function editorPhase(job: Job): EditorPhase {
  switch (job.status) {
    case 'awaiting_review':
      return 'review';
    case 'completed':
      return 'after';
    case 'awaiting_speakers':
      return 'preparing';
    case 'failed':
    case 'cancelled':
      return stageReached(job, 'translate') ? 'stopped' : 'preparing';
    case 'queued':
    case 'running': {
      const stage = job.current_stage;
      const dubbing = stage === 'tts' || stage === 'mix' || (stage === null && stageReached(job, 'translate'));
      if (!dubbing) return 'preparing';
      const kind = job.billing?.kind;
      return kind === 'rerender' || kind === 'new_version' ? 'rerendering' : 'dubbing';
    }
  }
}

export function isEditable(phase: EditorPhase): boolean {
  return phase === 'review' || phase === 'after' || phase === 'stopped';
}

/* ------------------------------------------------------------------ danh sách câu theo vấn đề */

export interface SegmentIssue {
  segment: Segment;
  length: number;
  missing: boolean;
}

/** Câu thiếu lời và câu quá dài, theo lời đang hiện (`viOf` trả bản nháp nếu có). */
export function collectIssues(
  segments: readonly Segment[],
  viOf: (segment: Segment) => string | null,
): { missing: SegmentIssue[]; tooLong: SegmentIssue[] } {
  const missing: SegmentIssue[] = [];
  const tooLong: SegmentIssue[] = [];
  for (const segment of segments) {
    const vi = viOf(segment);
    const length = viLength(vi);
    if (isMissingVi(vi)) missing.push({ segment, length, missing: true });
    else if (length > segment.vi_max_chars) tooLong.push({ segment, length, missing: false });
  }
  return { missing, tooLong };
}

/** Nút nhảy tới câu trong lời báo: "1:23 · Lão Trương" kèm ghi chú "chưa có lời" hoặc "52 / 46 ký tự". */
export function jumpNote(issue: SegmentIssue): string {
  return issue.missing ? 'chưa có lời' : `${issue.length} / ${issue.segment.vi_max_chars} ký tự`;
}

/**
 * Logic thuần của trang Duyệt phụ đề (prototype Editor.dc.html): độ dài câu theo âm tiết so với
 * [vi_min_syllables, vi_max_syllables] (ADR 0993, đếm như máy chủ bằng @/shared/syllables), nhãn thân thiện
 * của từng câu, câu đang phát theo thời điểm, cửa sổ dòng thời gian, trạng thái trang theo job. Không phụ thuộc
 * React để unit test.
 */
import type { Job, ReviewCategory, Segment, Speaker } from '@/api/types';
import type { Tone } from '@/shared/theme/tokens';
import { formatDuration } from '@/shared/format';
import { countSyllables } from '@/shared/syllables';

/* ------------------------------------------------------------------ độ dài câu */

/**
 * Số âm tiết đọc ra của lời Việt, đếm như máy chủ: số, đơn vị, viết tắt đọc thành chữ ("19" là 2 âm tiết), dấu câu
 * không tính.
 */
export function viSyllables(vi: string | null | undefined): number {
  return countSyllables(vi);
}

/** Câu chưa có lời tiếng Việt (null hoặc chỉ có khoảng trắng). */
export function isMissingVi(vi: string | null | undefined): boolean {
  return !vi || vi.trim() === '';
}

export type FitLevel = 'fit' | 'short' | 'too_long';

export interface Fit {
  level: FitLevel;
  /** "Vừa khít", "Hơi ngắn" (ít hơn số âm tiết nên có), "Quá dài" (vượt số âm tiết tối đa). */
  label: string;
  over: boolean;
  short: boolean;
  /** "9 / 11 âm tiết". */
  text: string;
}

/**
 * Ngân sách âm tiết của câu (máy chủ tính theo thời gian nhân vật nói, nhịp nói của câu gốc và tốc độ đọc của giọng
 * TTS, ADR 0998).
 */
export type SyllableBudget = Pick<Segment, 'vi_min_syllables' | 'vi_max_syllables'>;

/** Độ dài câu (số âm tiết) so với khoảng âm tiết vừa thời gian nhân vật nói (prototype: fit). */
export function fitOf(length: number, budget: SyllableBudget): Fit {
  const max = budget.vi_max_syllables;
  const min = Math.min(budget.vi_min_syllables, max);
  const over = length > max;
  const short = !over && length < min;
  const level: FitLevel = over ? 'too_long' : short ? 'short' : 'fit';
  const label = over ? 'Quá dài' : short ? 'Hơi ngắn' : 'Vừa khít';
  return { level, label, over, short, text: `${length} / ${max} âm tiết` };
}

/** Khoảng lặng giữa hai từ từ 1 giây trở lên không phải thời gian nói (dubcore.translate.budget.LONG_PAUSE_S). */
const LONG_PAUSE_S = 1;

/**
 * Thời gian nói thật của câu gốc (như dubcore.translate.budget.speech_seconds): các từ cách nhau dưới 1 giây gộp
 * một đoạn, cộng độ dài các đoạn, mốc từ cắt trong khe; không có mốc từ thì là cả khe.
 */
export function speechSeconds(segment: Pick<Segment, 'start' | 'end' | 'words'>): number {
  const slot = Math.max(0, Math.round((segment.end - segment.start) * 100) / 100);
  const spans = segment.words
    .map((w) => [Math.max(segment.start, w.start), Math.min(segment.end, w.end)] as const)
    .filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b) && b > a)
    .sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  const first = spans[0];
  if (!first) return slot;
  let total = 0;
  let [curA, curB] = first;
  for (const [a, b] of spans.slice(1)) {
    if (a - curB < LONG_PAUSE_S) {
      curB = Math.max(curB, b);
    } else {
      total += curB - curA;
      [curA, curB] = [a, b];
    }
  }
  total += curB - curA;
  return Math.min(slot, Math.round(total * 100) / 100);
}

export interface SpeechRates {
  /** Thời gian nhân vật nói (giây). */
  seconds: number;
  /** Nhịp câu gốc: âm tiết câu gốc / thời gian nói. */
  source: number;
  /** Nhịp lời Việt nếu đọc hết trong cùng thời gian đó. */
  vi: number;
}

/**
 * Nhịp nói (âm tiết/giây) của hai ngôn ngữ trên cùng thời gian nhân vật nói (ADR 0998): lời Việt nhanh hơn hẳn
 * câu gốc là dịch dài, giọng sẽ đọc tràn khẩu hình. Câu gốc đếm bằng cùng bộ đếm (từ Latin theo cụm nguyên âm,
 * chữ Hán mỗi chữ một âm tiết).
 */
export function speechRates(segment: Pick<Segment, 'start' | 'end' | 'words' | 'text'>, viLength: number): SpeechRates | null {
  const seconds = speechSeconds(segment);
  if (seconds <= 0) return null;
  return { seconds, source: countSyllables(segment.text) / seconds, vi: viLength / seconds };
}

/** Câu nhiều âm tiết hơn mức tối đa, theo lời đang hiện (bản nháp nếu đang gõ). */
export function isTooLong(vi: string | null | undefined, budget: SyllableBudget): boolean {
  return !isMissingVi(vi) && viSyllables(vi) > budget.vi_max_syllables;
}

/* ------------------------------------------------------------------ nhãn của câu */

/**
 * Nhãn thân thiện (5.11 của prototype), lời nhắc rút gọn một dòng như EditorGold (flagView). `check` gộp
 * address_mismatch (lệch xưng hô) và low_confidence (có thể nghe nhầm) thành một nhãn "Cần kiểm tra" (ADR 0920).
 */
export type FlagKey =
  | 'missing'
  | 'too_long'
  | 'check'
  | 'overlap'
  | 'voice'
  | 'speaker'
  | 'machine_fixed'
  | 'machine_suggests'
  | 'edited'
  | 'needs_voice'
  | 'new_voice';

/** Lý do LLM đề nghị sửa khi soát bản dịch (ADR 1012), viết để ghép vào câu. */
export const REVIEW_CATEGORY_TEXT: Record<ReviewCategory, string> = {
  meaning: 'sai nghĩa',
  address: 'sai xưng hô',
  omission: 'sót ý',
  terminology: 'sai tên riêng hoặc thuật ngữ',
  naturalness: 'chưa tự nhiên',
};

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
  /** Tên nhân vật theo id, để thay {spk_n} trong lý do "Người nói chưa chắc". */
  speakers?: ReadonlyMap<string, Pick<SpeakerInfo, 'name'>>;
}

const VOICE_STALE_TIP = 'Câu này đã đổi nên cần đọc lại giọng. Hệ thống làm việc này khi bạn tạo lại video.';

/** Lời nhắc của nhãn "Người nói chưa chắc" khi máy không ghi lý do (ADR 1017). */
export const SPEAKER_CONFLICT_TIP = 'Giọng nghe giống một người nhưng lời thoại hợp với người khác. Bạn nghe lại rồi chọn đúng người nói.';

const LEGACY_SPEAKER_TAG = /\bP\d+\b/;
const SPEAKER_REF = /\{([^{}]+)\}/g;

/**
 * Lý do của máy cho nhãn "Người nói chưa chắc", nhắc nhân vật bằng {spk_n}: thay bằng tên đang hiện. Job cũ còn
 * nhãn nội bộ P1, P2… của prompt, hoặc nhân vật không còn (đã gộp), thì null để hiện lời nhắc chung.
 */
export function speakerReasonText(
  reason: string | null | undefined,
  speakers: ReadonlyMap<string, Pick<SpeakerInfo, 'name'>> | undefined,
): string | null {
  const text = reason?.trim();
  if (!text || LEGACY_SPEAKER_TAG.test(text)) return null;
  const ids = [...text.matchAll(SPEAKER_REF)].map((m) => m[1] ?? '');
  if (ids.some((id) => !speakers?.get(id)?.name)) return null;
  return text.replace(SPEAKER_REF, (_match, id: string) => speakers?.get(id)?.name ?? '');
}

export function flagView(key: FlagKey, segment: Segment, ctx: FlagContext): FlagView {
  switch (key) {
    case 'missing':
      return {
        key,
        label: 'Chưa có lời Việt',
        tone: 'danger',
        tip: 'Chưa lồng giọng được khi chưa có lời.',
        action: 'Dịch giúp tôi',
        action2: null,
      };
    case 'too_long': {
      const fit = fitOf(viSyllables(ctx.vi), segment);
      return {
        key,
        // Lời vượt số âm tiết tối đa thì "Quá dài" như thanh độ dài; chỉ giọng vượt khe thời gian thì "Hơi dài".
        label: fit.over ? fit.label : 'Hơi dài',
        tone: 'danger',
        tip: 'Dài so với lúc nhân vật nói, giọng sẽ đọc nhanh.',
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
          ? 'Xưng hô có thể chưa khớp ma trận.'
          : 'Có thể nghe nhầm, nghe lại đoạn gốc.',
        action: 'Nghe đoạn gốc',
        action2: 'Đã kiểm tra xong',
      };
    case 'speaker': {
      const reason = speakerReasonText(segment.speaker_reason, ctx.speakers);
      return {
        key,
        label: 'Người nói chưa chắc',
        tone: 'warning',
        tip: reason ? `Máy chưa chắc ai nói câu này: ${reason}` : SPEAKER_CONFLICT_TIP,
        action: 'Nghe đoạn gốc',
        action2: 'Đã kiểm tra xong',
      };
    }
    case 'voice': {
      const heard = segment.tts?.verify?.asr_text;
      return {
        key,
        label: 'Giọng đọc chưa khớp lời',
        tone: 'warning',
        tip: `Máy nghe lại thấy giọng Việt đọc chưa đúng lời${heard ? `, nghe thành “${heard}”` : ''}. Bạn nghe thử, hoặc tạo giọng mới.`,
        action: 'Tạo giọng mới và nghe thử',
        action2: null,
      };
    }
    case 'machine_fixed': {
      const review = segment.translation.review;
      return {
        key,
        label: 'Máy đã sửa',
        tone: 'info',
        tip: `Khi soát lại bản dịch, máy thấy câu này ${review ? REVIEW_CATEGORY_TEXT[review.category] : 'chưa ổn'} nên đã sửa. Bản trước: “${review?.previous_vi ?? ''}”.`,
        action: 'Dùng lại bản trước',
        action2: null,
      };
    }
    case 'machine_suggests': {
      const review = segment.translation.review;
      return {
        key,
        label: 'Máy gợi ý sửa',
        tone: 'warning',
        tip: `Máy thấy câu này ${review ? REVIEW_CATEGORY_TEXT[review.category] : 'chưa ổn'} và gợi ý: “${review?.suggested_vi ?? ''}”.`,
        action: 'Dùng gợi ý',
        action2: null,
      };
    }
    case 'overlap':
      return {
        key,
        label: 'Hai người nói cùng lúc',
        tone: 'violet',
        tip: 'Hai nhân vật nói chồng lên nhau, nghe lại cho chắc.',
        action: 'Nghe đoạn gốc',
        action2: null,
      };
    case 'edited':
      return {
        key,
        label: 'Đã sửa',
        tone: 'info',
        tip: 'Đã lưu, dùng bản mới khi lồng tiếng.',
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
        tip: 'Giọng mới đã sẵn sàng, video đổi sau khi tạo lại.',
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
  const tooLong = !missing && (isTooLong(ctx.vi, segment) || (!ctx.dirty && segment.flags.too_long));
  if (tooLong) keys.push('too_long');
  if (!ctx.checked && (segment.flags.address_mismatch || segment.flags.low_confidence)) keys.push('check');
  if (!ctx.checked && segment.flags.speaker_conflict) keys.push('speaker');
  if (segment.flags.voice_mismatch && !ctx.dirty) keys.push('voice');
  const review = segment.translation.review;
  if (review && !ctx.dirty && !segment.vi_edited) {
    if (review.applied && review.previous_vi) keys.push('machine_fixed');
    else if (!review.applied && review.suggested_vi) keys.push('machine_suggests');
  }
  if (segment.flags.overlap) keys.push('overlap');
  if (ctx.mode === 'review' && (segment.vi_edited || ctx.dirty)) keys.push('edited');
  if (ctx.mode === 'after') {
    if (ctx.freshVoice && segment.tts?.stale !== true) keys.push('new_voice');
    else if (!missing && (segment.tts?.stale === true || ctx.dirty)) keys.push('needs_voice');
  }
  return keys;
}

/* ------------------------------------------------------------------ câu nên xem lại */

/** Lý do máy đánh dấu một câu nên xem lại sau khi lồng tiếng tự động (ADR 1010). */
export type ReviewReason = 'missing' | 'voice' | 'suggestion' | 'address' | 'speaker' | 'hearing' | 'too_long';

/**
 * Lý do một câu nên xem lại: chưa có lời Việt (video đang phát tiếng gốc ở câu này), giọng đọc chưa khớp lời (ADR
 * 1014), máy soát bản dịch có gợi ý sửa mà chưa áp được (ADR 1012), xưng hô có thể chưa khớp, người nói chưa chắc
 * (ADR 1017), có thể nghe nhầm lời gốc, hoặc dài so với lúc nhân vật nói. Câu giữ tiếng gốc không cần xem.
 */
export function reviewReasons(segment: Segment): ReviewReason[] {
  if (segment.keep_original) return [];
  const reasons: ReviewReason[] = [];
  if (isMissingVi(segment.vi)) reasons.push('missing');
  if (segment.flags.voice_mismatch) reasons.push('voice');
  const review = segment.translation.review;
  if (review && !review.applied && review.suggested_vi && !segment.vi_edited) reasons.push('suggestion');
  if (segment.flags.address_mismatch) reasons.push('address');
  if (segment.flags.speaker_conflict) reasons.push('speaker');
  if (segment.flags.low_confidence) reasons.push('hearing');
  if (segment.flags.too_long) reasons.push('too_long');
  return reasons;
}

export function needsReview(segment: Segment): boolean {
  return reviewReasons(segment).length > 0;
}

/** Số câu nên xem lại theo từng lý do (một câu có thể đếm ở nhiều lý do) và tổng số câu. */
export function reviewSummary(segments: readonly Segment[]): Record<ReviewReason, number> & { total: number } {
  const out = { missing: 0, voice: 0, suggestion: 0, address: 0, speaker: 0, hearing: 0, too_long: 0, total: 0 };
  for (const segment of segments) {
    const reasons = reviewReasons(segment);
    if (reasons.length === 0) continue;
    out.total += 1;
    for (const r of reasons) out[r] += 1;
  }
  return out;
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

/**
 * Câu ứng với chỗ bấm trên dòng thời gian: câu đang nói tại t, không có thì câu có mép gần t nhất (khoảng lặng giữa hai
 * câu chọn câu gần hơn). Danh sách rỗng thì null.
 */
export function segmentNear<T extends Pick<Segment, 'start' | 'end'>>(segments: readonly T[], t: number): T | null {
  const at = segmentAt(segments, t);
  if (at) return at;
  let best: T | null = null;
  let gap = Infinity;
  for (const item of segments) {
    const d = t < item.start ? item.start - t : t - item.end;
    if (d < gap) {
      gap = d;
      best = item;
    }
  }
  return best;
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
/**
 * Giai đoạn của trang Sửa phụ đề (docs/adr/1010):
 * - `review`: job dừng chờ sửa trước khi lồng giọng (pause_reason), hoặc job cũ đang chờ duyệt;
 * - `after`: video đã xong, sửa rồi tạo lại video;
 * - `dubbing`, `rerendering`: đang lồng tiếng lần đầu hoặc đang tạo lại, xem được nhưng chưa sửa được;
 * - `preparing`: chưa dịch xong; `stopped`: lỗi hoặc đã huỷ sau khi đã dịch.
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
  /** Số âm tiết của lời đang hiện. */
  length: number;
  missing: boolean;
}

/** Câu thiếu lời và câu quá dài (theo số âm tiết), theo lời đang hiện (`viOf` trả bản nháp nếu có). */
export function collectIssues(
  segments: readonly Segment[],
  viOf: (segment: Segment) => string | null,
): { missing: SegmentIssue[]; tooLong: SegmentIssue[] } {
  const missing: SegmentIssue[] = [];
  const tooLong: SegmentIssue[] = [];
  for (const segment of segments) {
    const vi = viOf(segment);
    const length = viSyllables(vi);
    if (isMissingVi(vi)) missing.push({ segment, length, missing: true });
    else if (length > segment.vi_max_syllables) tooLong.push({ segment, length, missing: false });
  }
  return { missing, tooLong };
}

/** Nút nhảy tới câu trong lời báo: "1:23 · Lão Trương" kèm ghi chú "chưa có lời" hoặc "14 / 11 âm tiết". */
export function jumpNote(issue: SegmentIssue): string {
  return issue.missing ? 'chưa có lời' : `${issue.length} / ${issue.segment.vi_max_syllables} âm tiết`;
}

/** Khoảng cách tối thiểu (px) giữa hai nhãn thời gian trên thước ("0:05" rộng khoảng 32 px). */
const LABEL_MIN_PX = 44;
const LABEL_STEPS = [5, 10, 15, 30, 60, 120, 300] as const;

/** Bước (giây) giữa hai nhãn của thước dòng thời gian sao cho các nhãn không dính nhau khi thước hẹp. */
export function labelStep(spanSeconds: number, widthPx: number): number {
  if (spanSeconds <= 0 || widthPx <= 0) return LABEL_STEPS[0];
  const pxPerSecond = widthPx / spanSeconds;
  return LABEL_STEPS.find((step) => step * pxPerSecond >= LABEL_MIN_PX) ?? 300;
}

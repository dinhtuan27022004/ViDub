/**
 * Logic thuần của trang Thông tin nhân vật (prototype Speakers.dc.html, F18–F22, F25, F75): bản nháp tên và giọng
 * của từng nhân vật, nhãn giọng đang dùng, phần trăm lời thoại, chú thích đoạn mẫu, kiểm tra đoạn mẫu mới và body
 * của speakers/confirm. Không phụ thuộc React để unit test.
 */
import type { SpeakerConfirmItem, Voice } from '@/api/speakers';
import type { Segment, Speaker, VoiceMode } from '@/api/types';
import { formatDuration, formatNumber, initials } from '@/shared/format';

/** Bản nháp trên trang, chỉ gửi khi bấm "Tiếp tục". */
export interface SpeakerDraft {
  name: string;
  voice_mode: VoiceMode;
  voice_id: string | null;
}

/** Tên nhân vật tối đa 40 ký tự (PATCH speaker). */
export const SPEAKER_NAME_MAX = 40;

export interface VoiceModeOption {
  value: VoiceMode;
  title: string;
  badge: string | null;
  description: string;
}

/** Ba chế độ của ô "Giọng Việt" theo prototype. */
export const VOICE_MODES: readonly VoiceModeOption[] = [
  {
    value: 'clone',
    title: 'Giữ giọng gốc của nhân vật',
    badge: 'Khuyên dùng',
    description: 'Giọng Việt giống chất giọng nhân vật trong phim.',
  },
  {
    value: 'clone_per_line',
    title: 'Giọng gốc theo từng câu',
    badge: null,
    description: 'Mỗi câu lấy chính đoạn âm thanh gốc của câu đó làm giọng mẫu, không cố định một đoạn.',
  },
  {
    value: 'voice',
    title: 'Chọn một giọng có sẵn',
    badge: null,
    description: 'Dùng một giọng trong mục Giọng đọc cho nhân vật này.',
  },
];

export function voiceModeTitle(mode: VoiceMode): string {
  return VOICE_MODES.find((m) => m.value === mode)?.title ?? VOICE_MODES[0]?.title ?? '';
}

/** Tên mặc định "Nhân vật n" suy từ nhãn SPK_n (n đếm từ 0). */
export function fallbackName(speaker: Pick<Speaker, 'id' | 'label'>): string {
  const match = /(\d+)$/.exec(speaker.label) ?? /(\d+)$/.exec(speaker.id);
  const n = match?.[1] ? Number(match[1]) + 1 : 1;
  return `Nhân vật ${n}`;
}

export function draftOf(speaker: Speaker): SpeakerDraft {
  return { name: speaker.name, voice_mode: speaker.voice_mode, voice_id: speaker.voice_id };
}

/** Tên sẽ lưu: để trống thì dùng tên mặc định. */
export function effectiveName(draft: SpeakerDraft, speaker: Pick<Speaker, 'id' | 'label'>): string {
  const trimmed = draft.name.trim();
  return trimmed || fallbackName(speaker);
}

/** Bản nháp khác bản đã lưu trên máy chủ. */
export function isDirty(draft: SpeakerDraft, speaker: Speaker): boolean {
  return dirtyParts(draft, speaker).length > 0;
}

/** Phần đã đổi mà chưa lưu: "tên", "giọng". */
export function dirtyParts(draft: SpeakerDraft, speaker: Speaker): string[] {
  const parts: string[] = [];
  if (effectiveName(draft, speaker) !== speaker.name) parts.push('tên');
  if (draft.voice_mode !== speaker.voice_mode || (draft.voice_mode === 'voice' && draft.voice_id !== speaker.voice_id)) {
    parts.push('giọng');
  }
  return parts;
}

/**
 * Màu nhận diện nhân vật theo artboard (SpeakersGold, AddressGold): cố ý giữ nguyên ở cả hai giao diện vì chữ trên
 * vòng tròn luôn trắng. Cột "Cả nhóm" dùng xám.
 */
export const SPEAKER_COLORS = ['#C2410C', '#2563EB', '#0E7C66', '#B4237A', '#6741D9', '#870313', '#0B7285', '#C92A2A'];
const GROUP_COLOR = '#71717A';

/** Màu của nhân vật thứ `index` (0 trở đi); "group" là cột Cả nhóm. */
export function speakerColor(index: number | 'group'): string {
  if (index === 'group') return GROUP_COLOR;
  return SPEAKER_COLORS[index % SPEAKER_COLORS.length] ?? GROUP_COLOR;
}

/** Chữ viết tắt cho vòng tròn của nhân vật; tên trống thì lấy từ tên mặc định ("Nhân vật 2" → "N2"). */
export function speakerInitials(name: string): string {
  const match = /^Nhân vật (\d+)$/.exec(name.trim());
  if (match?.[1]) return `N${match[1]}`;
  return initials(name);
}

export type VoiceUseTone = 'info' | 'success' | 'warning' | 'neutral';

/** Giọng nhân vật đang dùng: nhãn ở Tóm tắt, lời "ai đọc" của câu nghe thử. */
export interface VoiceUse {
  badge: string;
  tone: VoiceUseTone;
  /** "Giọng gốc của Lão Trương", "Giọng Nữ miền Bắc trầm". */
  who: string;
  /** Chế độ voice mà chưa chọn giọng. */
  missing: boolean;
  /** Dùng đoạn mẫu của nhân vật (clone, clone_per_line). */
  usesSample: boolean;
}

export function voiceUse(
  draft: SpeakerDraft,
  name: string,
  voices: readonly Voice[] | undefined,
  standardVoice: boolean,
): VoiceUse {
  if (standardVoice) {
    return { badge: 'Giọng đọc chuẩn', tone: 'neutral', who: 'Giọng đọc chuẩn', missing: false, usesSample: false };
  }
  if (draft.voice_mode === 'clone') {
    return { badge: 'Giữ giọng gốc', tone: 'info', who: `Giọng gốc của ${name}`, missing: false, usesSample: true };
  }
  if (draft.voice_mode === 'clone_per_line') {
    return {
      badge: 'Giọng gốc từng câu',
      tone: 'info',
      who: `Giọng gốc từng câu của ${name}`,
      missing: false,
      usesSample: true,
    };
  }
  const voice = draft.voice_id ? voices?.find((v) => v.id === draft.voice_id) : undefined;
  if (draft.voice_id) {
    const label = voice ? `Giọng ${voice.name}` : 'Giọng có sẵn';
    return { badge: label, tone: 'success', who: label, missing: false, usesSample: false };
  }
  return { badge: 'Chưa chọn giọng', tone: 'warning', who: '', missing: true, usesSample: false };
}

/** Nhân vật đang ở "Chọn một giọng có sẵn" mà chưa chọn giọng. */
export function missingVoiceIds(speakers: readonly Speaker[], drafts: Readonly<Record<string, SpeakerDraft>>): string[] {
  return speakers
    .filter((s) => {
      const d = drafts[s.id] ?? draftOf(s);
      return d.voice_mode === 'voice' && !d.voice_id;
    })
    .map((s) => s.id);
}

/** "A", "A và B", "A, B và C". */
export function joinWords(list: readonly string[]): string {
  if (list.length <= 1) return list.join('');
  return `${list.slice(0, -1).join(', ')} và ${list[list.length - 1] ?? ''}`;
}

/**
 * Phần trăm lời thoại của từng nhân vật theo total_speech (hợp đồng), làm tròn sao cho cộng lại đúng 100
 * (chia phần dư cho nhân vật có phần lẻ lớn nhất). Không ai nói thì mọi người 0.
 */
export function speechShares(speakers: readonly Pick<Speaker, 'id' | 'total_speech'>[]): Record<string, number> {
  const total = speakers.reduce((sum, s) => sum + Math.max(0, s.total_speech), 0);
  const out: Record<string, number> = {};
  if (total <= 0) {
    for (const s of speakers) out[s.id] = 0;
    return out;
  }
  const raw = speakers.map((s) => ({ id: s.id, exact: (Math.max(0, s.total_speech) / total) * 100 }));
  let assigned = 0;
  for (const r of raw) {
    out[r.id] = Math.floor(r.exact);
    assigned += Math.floor(r.exact);
  }
  const order = raw.slice().sort((a, b) => b.exact - Math.floor(b.exact) - (a.exact - Math.floor(a.exact)));
  for (let i = 0; i < 100 - assigned && i < order.length; i += 1) {
    const id = order[i]?.id;
    if (id !== undefined) out[id] = (out[id] ?? 0) + 1;
  }
  return out;
}

/** "41 câu thoại · nói tổng cộng 1:36". */
export function speakerMetaLine(speaker: Pick<Speaker, 'segment_count' | 'total_speech'>): string {
  return `${formatNumber(speaker.segment_count)} câu thoại · nói tổng cộng ${formatDuration(speaker.total_speech)}`;
}

/** "8 giây": làm tròn, ít nhất 1. */
export function secondsLabel(seconds: number): string {
  return `${Math.max(1, Math.round(seconds))} giây`;
}

/** "8,4 giây" (một chữ số thập phân). */
export function secondsDecimal(seconds: number): string {
  return `${formatNumber(Math.round(seconds * 10) / 10, 1)} giây`;
}

/**
 * Chú thích dưới nút nghe giọng gốc: "Đoạn mẫu 8 giây, ghép từ câu lúc 1:23 và 1:35. Chỉ có lời của Lão Trương."
 * Đoạn do người dùng chọn bắt đầu bằng "Đoạn mẫu bạn chọn: ".
 */
export function sampleCaption(ref: Speaker['ref'], name: string): string {
  if (!ref?.audio_url) return `Chưa có đoạn mẫu giọng gốc của ${name}.`;
  const seconds = ref.duration ?? ref.spans.reduce((sum, s) => sum + (s.end - s.start), 0);
  const len = secondsLabel(Math.min(10, seconds));
  if (ref.source === 'upload') return `Đoạn mẫu bạn tải lên, dài ${len}. Chỉ có lời của ${name}.`;
  const times = ref.spans
    .slice()
    .sort((a, b) => a.start - b.start)
    .map((s) => formatDuration(s.start));
  const from = times.length > 1 ? `ghép từ câu lúc ${joinWords(times)}` : times.length === 1 ? `lấy từ câu lúc ${times[0] ?? ''}` : '';
  const head = ref.source === 'manual' ? `Đoạn mẫu bạn chọn: ${len}` : `Đoạn mẫu ${len}`;
  return `${head}${from ? `, ${from}` : ''}. Chỉ có lời của ${name}.`;
}

function overlaps(a: { start: number; end: number }, b: { start: number; end: number }): boolean {
  return a.start < b.end - 0.01 && b.start < a.end - 0.01;
}

/** Câu chưa rõ lời (low_confidence) nằm trong đoạn mẫu hiện tại: thẻ báo "Đoạn mẫu có tiếng ồn, lời chưa rõ". */
export function noisySampleSegments(ref: Speaker['ref'], segments: readonly Segment[]): Segment[] {
  if (!ref || ref.source === 'upload' || ref.spans.length === 0) return [];
  return segments.filter((seg) => seg.flags.low_confidence && ref.spans.some((span) => overlaps(span, seg)));
}

/** Câu của nhân vật có thể dùng làm đoạn mẫu, theo thời gian. */
export function speakerClips(segments: readonly Segment[], speakerId: string): Segment[] {
  return segments.filter((s) => s.speaker === speakerId).sort((a, b) => a.start - b.start);
}

export type PickTone = 'success' | 'warning' | 'neutral';

export interface PickState {
  total: number;
  /** "Đoạn mẫu mới: 2 đoạn · 7,4 giây". */
  summary: string;
  note: string;
  tone: PickTone;
  /** Gửi được (đủ 3 đến 15 giây và khác đoạn đang dùng). */
  ok: boolean;
  /** Câu có hai người nói cùng lúc trong lựa chọn. */
  overlap: Segment | null;
}

/** Tổng 3 đến 15 giây (PUT ref-audio trả 422 ngoài khoảng này). */
export const SAMPLE_MIN_SEC = 3;
export const SAMPLE_MAX_SEC = 15;

function sameSpans(picked: readonly Segment[], ref: Speaker['ref']): boolean {
  if (!ref || ref.source === 'upload' || ref.spans.length !== picked.length) return false;
  const spans = ref.spans.slice().sort((a, b) => a.start - b.start);
  return picked.every((seg, i) => {
    const span = spans[i];
    return span !== undefined && Math.abs(span.start - seg.start) < 0.05 && Math.abs(span.end - seg.end) < 0.05;
  });
}

/** Đánh giá các câu đang chọn làm đoạn mẫu mới (chữ theo prototype, ngưỡng theo hợp đồng). */
export function pickState(picked: readonly Segment[], ref: Speaker['ref']): PickState {
  const sorted = picked.slice().sort((a, b) => a.start - b.start);
  const total = Math.round(sorted.reduce((sum, s) => sum + (s.end - s.start), 0) * 100) / 100;
  const summary = `Đoạn mẫu mới: ${sorted.length} đoạn · ${secondsDecimal(total)}`;
  const overlap = sorted.find((s) => s.flags.overlap) ?? null;
  const noisy = sorted.find((s) => s.flags.low_confidence) ?? null;
  const base = { total, summary, overlap };
  if (sorted.length === 0) return { ...base, note: 'Chọn ít nhất một đoạn.', tone: 'neutral', ok: false };
  if (total < SAMPLE_MIN_SEC) {
    return { ...base, note: 'Đoạn mẫu cần dài ít nhất 3 giây. Bạn chọn thêm câu nhé.', tone: 'warning', ok: false };
  }
  if (total > SAMPLE_MAX_SEC) {
    return { ...base, note: 'Các đoạn đang chọn dài hơn 15 giây. Bạn bỏ bớt câu nhé.', tone: 'warning', ok: false };
  }
  if (sameSpans(sorted, ref)) return { ...base, note: 'Giống đoạn mẫu đang dùng.', tone: 'neutral', ok: false };
  if (overlap) {
    return {
      ...base,
      note: `Đoạn lúc ${formatDuration(overlap.start)} có hai người nói cùng lúc, giọng người khác có thể lẫn vào.`,
      tone: 'warning',
      ok: true,
    };
  }
  if (noisy) {
    return {
      ...base,
      note: `Đoạn lúc ${formatDuration(noisy.start)} chưa rõ lời, giọng có thể bị rè.`,
      tone: 'warning',
      ok: true,
    };
  }
  if (total > 10) return { ...base, note: 'Hệ thống chỉ dùng 10 giây đầu, vẫn ổn.', tone: 'neutral', ok: true };
  if (total < 5) {
    return { ...base, note: 'Dùng được, nhưng từ 5 đến 10 giây thì giọng ổn định hơn.', tone: 'neutral', ok: true };
  }
  return { ...base, note: 'Độ dài vừa đẹp.', tone: 'success', ok: true };
}

/** Body của speakers/confirm: tên (trống thì tên mặc định) và giọng của mọi nhân vật. */
export function confirmPayload(
  speakers: readonly Speaker[],
  drafts: Readonly<Record<string, SpeakerDraft>>,
): SpeakerConfirmItem[] {
  return speakers.map((s) => {
    const d = drafts[s.id] ?? draftOf(s);
    return {
      id: s.id,
      name: effectiveName(d, s),
      voice_mode: d.voice_mode,
      voice_id: d.voice_mode === 'voice' ? d.voice_id : null,
    };
  });
}

/** Body của PATCH cho một nhân vật có thay đổi (chỉ phần đã đổi). */
export function patchPayload(
  draft: SpeakerDraft,
  speaker: Speaker,
): { name?: string; voice_mode?: VoiceMode; voice_id?: string | null } {
  const body: { name?: string; voice_mode?: VoiceMode; voice_id?: string | null } = {};
  const name = effectiveName(draft, speaker);
  if (name !== speaker.name) body.name = name;
  if (draft.voice_mode !== speaker.voice_mode || (draft.voice_mode === 'voice' && draft.voice_id !== speaker.voice_id)) {
    body.voice_mode = draft.voice_mode;
    body.voice_id = draft.voice_mode === 'voice' ? draft.voice_id : null;
  }
  return body;
}

/** Mô tả ngắn của một giọng trong thư viện (hợp đồng không có trường mô tả). */
export function voiceDescription(voice: Voice): string {
  const gender = voice.gender === 'male' ? 'Giọng nam' : voice.gender === 'female' ? 'Giọng nữ' : 'Chưa rõ giới tính';
  return voice.source.type === 'speaker' ? `${gender}, lưu từ một video của bạn.` : `${gender}.`;
}

/** Lời ngắn dưới ô "Nghe Thử" theo giọng đang dùng (artboard rút gọn). */
export function previewHelp(use: VoiceUse, mode: VoiceMode): string {
  if (use.badge === 'Giọng đọc chuẩn') return 'Đọc bằng Giọng đọc chuẩn · chỉ để nghe thử.';
  if (mode === 'voice' && !use.missing) {
    return `Đọc bằng ${use.who.charAt(0).toLowerCase()}${use.who.slice(1)} · chỉ để nghe thử.`;
  }
  return 'Chỉ để nghe thử, không đổi video.';
}

/** Số vạch của sóng âm trong trình phát. */
export const WAVE_BARS = 48;

/**
 * Chiều cao (phần trăm, 18–100) của các vạch sóng âm trang trí, cố định theo khoá nguồn để mỗi đoạn có một hình
 * riêng mà không phải giải mã file âm thanh.
 */
export function waveBars(key: string, count = WAVE_BARS): number[] {
  let seed = 0;
  for (const ch of key) seed = (seed * 31 + (ch.codePointAt(0) ?? 0)) % 9973;
  let x = seed * 7919 + 17;
  const out: number[] = [];
  for (let i = 0; i < count; i += 1) {
    x = (x * 9301 + 49297) % 233280;
    const r = x / 233280;
    const env = 0.35 + 0.65 * Math.abs(Math.sin(i / 4.3 + seed));
    out.push(Math.round(18 + r * 82 * env));
  }
  return out;
}

/** Lý do chưa nghe thử được, null khi được. bad=true là lỗi cần báo đỏ. */
export function previewBlockReason(text: string, use: VoiceUse): { text: string; bad: boolean } | null {
  if (!text.trim()) return { text: 'Bạn gõ một câu tiếng Việt để nghe thử.', bad: false };
  if (text.length > 200) return { text: 'Câu dài hơn 200 ký tự, bạn rút ngắn giúp nhé.', bad: true };
  if (use.missing) return { text: 'Bạn chọn một giọng có sẵn ở trên trước, rồi nghe thử câu này.', bad: false };
  return null;
}

/**
 * Logic thuần của trang Giọng đọc (prototype Voices.dc.html): lọc, sắp xếp, nhãn, kiểm tra file mẫu, lý do nút
 * bị khoá và các cách đọc của phần nghe thử. Không phụ thuộc React để unit test được.
 */
import type { Capabilities, TtsAdapterCapability, Voice, VoiceGender } from '@/api/voices';
import { foldText, formatDate, formatDuration } from '@/shared/format';

/* ------------------------------------------------------------------ nhãn */

export const GENDER_LABEL: Record<VoiceGender, string> = { female: 'Giọng nữ', male: 'Giọng nam' };

export function genderLabel(gender: VoiceGender | null): string {
  return gender ? GENDER_LABEL[gender] : 'Chưa ghi loại giọng';
}

/** Lựa chọn "Loại giọng" của form thêm giọng và đổi tên ('' là Không ghi). */
export const GENDER_OPTIONS: readonly { value: VoiceGender | ''; label: string }[] = [
  { value: 'male', label: 'Giọng nam' },
  { value: 'female', label: 'Giọng nữ' },
  { value: '', label: 'Không ghi' },
];

export type VoiceGroup = 'builtin' | 'own';

export const VOICE_GROUPS: readonly { key: VoiceGroup; title: string; desc: string }[] = [
  { key: 'builtin', title: 'Giọng có sẵn', desc: 'Do nhóm thu âm, người thu âm đã đồng ý cho dùng.' },
  { key: 'own', title: 'Giọng của bạn', desc: 'Giọng bạn tải lên hoặc lưu từ nhân vật trong video.' },
];

export function voiceGroup(voice: Pick<Voice, 'is_builtin'>): VoiceGroup {
  return voice.is_builtin ? 'builtin' : 'own';
}

export const FAST_NOTE = 'Chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu';

/** Số giây làm tròn: "9 giây". */
export function secondsLabel(seconds: number): string {
  return `${Math.round(seconds)} giây`;
}

/** Dòng phụ dưới tên: "Giọng nữ · đoạn mẫu 9 giây". */
export function voiceMeta(voice: Pick<Voice, 'gender' | 'duration'>): string {
  return `${genderLabel(voice.gender)} · đoạn mẫu ${secondsLabel(voice.duration)}`;
}

/** Nguồn của giọng kèm ngày thêm. */
export function voiceSourceLine(voice: Pick<Voice, 'is_builtin' | 'source' | 'created_at'>): string {
  const day = formatDate(voice.created_at);
  if (voice.is_builtin) return `Nhóm thu âm · thêm ngày ${day}`;
  if (voice.source.type === 'speaker') return `Lưu từ trang Thông tin nhân vật · ngày ${day}`;
  return `Bạn tải lên · ngày ${day}`;
}

/** Mô tả ngắn của giọng theo nguồn. */
export function voiceDescription(voice: Pick<Voice, 'is_builtin' | 'source'>): string {
  if (voice.is_builtin) return 'Giọng do nhóm thu âm, dùng được cho mọi video.';
  if (voice.source.type === 'speaker') return 'Lấy từ nhân vật trong video của bạn.';
  return 'Giọng do bạn tải lên.';
}

/* ------------------------------------------------------------------ lọc, sắp xếp */

export type GenderFilter = 'all' | VoiceGender;
export type VoiceSort = 'new' | 'name' | 'dur';

export const GENDER_FILTERS: readonly { key: GenderFilter; label: string }[] = [
  { key: 'all', label: 'Tất cả' },
  { key: 'female', label: 'Giọng nữ' },
  { key: 'male', label: 'Giọng nam' },
];

export const SORT_OPTIONS: readonly { value: VoiceSort; label: string }[] = [
  { value: 'new', label: 'Mới thêm trước' },
  { value: 'name', label: 'Theo tên' },
  { value: 'dur', label: 'Đoạn mẫu dài trước' },
];

export interface VoiceFilter {
  q: string;
  gender: GenderFilter;
}

export function matchesVoice(voice: Pick<Voice, 'name' | 'gender'>, filter: VoiceFilter): boolean {
  if (filter.gender !== 'all' && voice.gender !== filter.gender) return false;
  const q = foldText(filter.q.trim());
  return q === '' || foldText(voice.name).includes(q);
}

const nameCollator = new Intl.Collator('vi', { sensitivity: 'base' });

export function sortVoices<T extends Pick<Voice, 'name' | 'duration' | 'created_at'>>(voices: readonly T[], sort: VoiceSort): T[] {
  const list = voices.slice();
  if (sort === 'name') return list.sort((a, b) => nameCollator.compare(a.name, b.name));
  if (sort === 'dur') return list.sort((a, b) => b.duration - a.duration);
  return list.sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
}

/** Số giọng mỗi trang trong một nhóm. */
export const CARDS_PER_PAGE = 6;

export interface PagedGroup<T> {
  items: T[];
  page: number;
  pageCount: number;
  /** "Giọng 1 đến 6 trong 9 giọng". */
  range: string;
}

export function pageOf<T>(list: readonly T[], page: number, perPage = CARDS_PER_PAGE): PagedGroup<T> {
  const pageCount = Math.max(1, Math.ceil(list.length / perPage));
  const current = Math.min(Math.max(1, page), pageCount);
  const from = (current - 1) * perPage;
  const to = Math.min(from + perPage, list.length);
  return {
    items: list.slice(from, to),
    page: current,
    pageCount,
    range: list.length ? `Giọng ${from + 1} đến ${to} trong ${list.length} giọng` : '',
  };
}

/** Câu tóm tắt cạnh tiêu đề "Danh sách giọng". */
export function librarySummary(builtin: number, own: number): string {
  return own > 0
    ? `${builtin + own} giọng: ${builtin} giọng có sẵn và ${own} giọng của bạn.`
    : `${builtin} giọng có sẵn. Bạn chưa có giọng riêng.`;
}

/** Trạng thái xem của tab Danh sách giọng (giữ ở trang để tab Thêm giọng mở thẳng nhóm Giọng của bạn). */
export interface LibraryView {
  group: VoiceGroup;
  q: string;
  gender: GenderFilter;
  sort: VoiceSort;
  page: number;
}

export const DEFAULT_LIBRARY_VIEW: LibraryView = { group: 'builtin', q: '', gender: 'all', sort: 'new', page: 1 };

/* ------------------------------------------------------------------ hình sóng trang trí */

const BAR_COUNT = 36;

/** Chiều cao cột (4–28 px) cố định theo id để mỗi giọng giữ một hình riêng (chỉ trang trí, aria-hidden). */
export function waveformBars(seedText: string, count = BAR_COUNT): number[] {
  let seed = 17;
  for (const ch of seedText) seed = (seed * 31 + ch.charCodeAt(0)) % 233280;
  const out: number[] = [];
  let x = seed * 7919 + 17;
  for (let i = 0; i < count; i += 1) {
    x = (x * 9301 + 49297) % 233280;
    const r = x / 233280;
    const env = 0.35 + 0.65 * Math.abs(Math.sin(i / 4.3 + (seed % 13)));
    out.push(Math.round(4 + r * 24 * env));
  }
  return out;
}

/* ------------------------------------------------------------------ file mẫu */

export const SAMPLE_EXTENSIONS = ['wav', 'mp3', 'flac', 'm4a'] as const;
export const SAMPLE_ACCEPT = '.wav,.mp3,.flac,.m4a,audio/wav,audio/x-wav,audio/mpeg,audio/flac,audio/mp4,audio/x-m4a';
export const SAMPLE_MAX_BYTES = 10 * 1024 * 1024;
/** Mẫu không có lời bị cắt còn tối đa 10 giây sau khi bỏ lặng. */
export const SAMPLE_KEEP_SECONDS = 10;
export const DEFAULT_SAMPLE_SECONDS: readonly [number, number] = [5, 15];

export function sampleSecondsRange(caps: Capabilities | undefined): readonly [number, number] {
  const range = caps?.limits.voice_sample_seconds;
  return range ? [range[0], range[1]] : DEFAULT_SAMPLE_SECONDS;
}

export interface SampleProblem {
  title: string;
  text: string;
}

function extensionOf(name: string): string {
  const idx = name.lastIndexOf('.');
  return idx >= 0 ? name.slice(idx + 1).toLowerCase() : '';
}

/**
 * Kiểm tra file trước khi gửi: định dạng, dung lượng, độ dài (null khi trình duyệt không đọc được độ dài, để máy
 * chủ kiểm). Trả null khi dùng được.
 */
export function checkSampleFile(
  file: { name: string; size: number },
  durationSec: number | null,
  range: readonly [number, number] = DEFAULT_SAMPLE_SECONDS,
): SampleProblem | null {
  const [min, max] = range;
  const rule = `Bạn chọn đoạn dài ${min} đến ${max} giây, chỉ một người nói, không có nhạc nền nhé.`;
  if (!(SAMPLE_EXTENSIONS as readonly string[]).includes(extensionOf(file.name))) {
    return { title: 'Chưa đọc được file này', text: 'Bạn chọn file WAV, MP3, FLAC hoặc M4A nhé.' };
  }
  if (file.size > SAMPLE_MAX_BYTES) {
    return { title: 'File lớn hơn 10 MB', text: `File ${file.name} lớn quá. ${rule}` };
  }
  if (durationSec !== null && durationSec < min) {
    return {
      title: 'Đoạn ghi âm quá ngắn',
      text: `File ${file.name} chỉ dài ${Math.round(durationSec)} giây, chưa đủ để giữ chất giọng. ${rule}`,
    };
  }
  if (durationSec !== null && durationSec > max) {
    return {
      title: 'Đoạn ghi âm quá dài',
      text: `File ${file.name} dài ${Math.round(durationSec)} giây. ${rule}`,
    };
  }
  return null;
}

/** Ghi chú dưới file hợp lệ: hệ thống giữ 10 giây đầu khi mẫu dài hơn và không có lời của đoạn mẫu. */
export function sampleNote(durationSec: number | null, hasRefText: boolean): string {
  if (durationSec !== null && durationSec > SAMPLE_KEEP_SECONDS && !hasRefText) {
    return `Đoạn dài ${formatDuration(durationSec)}. Hệ thống tự bỏ khoảng lặng và giữ 10 giây đầu.`;
  }
  return 'Độ dài vừa đẹp.';
}

/** Câu xác nhận quyền dùng giọng (ô đánh dấu ở bước 3). */
export const CONSENT_SENTENCE =
  'Tôi xác nhận đây là giọng của tôi, hoặc người có giọng này đã đồng ý cho tôi dùng nó để lồng tiếng.';

/** consent_note gửi API = câu xác nhận + ghi chú (nếu có). */
export function buildConsentNote(note: string): string {
  const extra = note.trim();
  return extra ? `${CONSENT_SENTENCE} Ghi chú: ${extra}` : CONSENT_SENTENCE;
}

function joinVi(items: readonly string[]): string {
  if (items.length < 2) return items.join('');
  return `${items.slice(0, -1).join(', ')} và ${items[items.length - 1] ?? ''}`;
}

export interface UploadReadiness {
  can: boolean;
  reason: string;
  /** Câu báo lỗi (chữ đỏ). */
  isError: boolean;
}

/** Lý do nút "Lưu giọng" bị khoá, hoặc câu "Sẵn sàng". */
export function uploadReadiness(input: {
  hasFile: boolean;
  fileProblem: boolean;
  name: string;
  consent: boolean;
  busy: boolean;
  range?: readonly [number, number];
}): UploadReadiness {
  const [min, max] = input.range ?? DEFAULT_SAMPLE_SECONDS;
  if (input.busy) return { can: false, reason: 'Đang tải lên, bạn đợi một chút nhé.', isError: false };
  if (input.hasFile && input.fileProblem) {
    return {
      can: false,
      reason: `Đoạn ghi âm đang chọn chưa dùng được. Bạn chọn file khác dài ${min} đến ${max} giây rồi lưu nhé.`,
      isError: true,
    };
  }
  const missing: string[] = [];
  if (!input.hasFile) missing.push('chọn đoạn ghi âm');
  if (input.name.trim() === '') missing.push('đặt tên giọng');
  if (!input.consent) missing.push('đánh dấu ô xác nhận quyền dùng giọng');
  if (missing.length) return { can: false, reason: `Để lưu giọng, bạn cần ${joinVi(missing)}.`, isError: false };
  return { can: true, reason: 'Sẵn sàng. Bấm “Lưu giọng” để thêm vào mục Giọng của bạn.', isError: false };
}

/** Câu báo sau khi lưu: mẫu có bị cắt không (so độ dài file gốc với độ dài máy chủ giữ lại). */
export function uploadDoneText(fileSeconds: number | null, keptSeconds: number): string {
  const base = 'Giọng đã có trong mục Giọng của bạn.';
  if (fileSeconds === null) return base;
  if (fileSeconds - keptSeconds > 0.5) {
    return `${base} Đoạn ghi âm dài ${formatDuration(fileSeconds)}, hệ thống giữ ${Math.round(keptSeconds)} giây đầu sau khi bỏ khoảng lặng.`;
  }
  return `${base} Đoạn ghi âm dài ${formatDuration(fileSeconds)}, giữ nguyên.`;
}

/* ------------------------------------------------------------------ nghe thử */

/** Câu mẫu mặc định và giới hạn độ dài câu nghe thử. */
export const PREVIEW_DEFAULT_TEXT = 'Sao giờ anh mới tới?';
export const PREVIEW_MAX_CHARS = 200;

export type ReaderKey = 'giu_giong' | 'giu_giong_nhanh' | 'giong_chuan' | 'giong_moi';

export interface ReaderDef {
  key: ReaderKey;
  /** Tên trong ô chọn. */
  label: string;
  /** Tên ngắn trong câu ("đọc bằng …"). */
  title: string;
  help: string;
  /** Adapter TTS; null = adapter mặc định của hệ thống. */
  adapter: string | null;
}

const DEFAULT_READER: ReaderDef = {
  key: 'giu_giong',
  label: 'Giữ giọng nhân vật (khuyên dùng)',
  title: 'Giữ giọng nhân vật',
  help: 'Đọc bằng chất giọng của giọng bạn chọn, giống khi lồng tiếng thật.',
  adapter: null,
};

export const READERS: readonly ReaderDef[] = [
  DEFAULT_READER,

  {
    key: 'giu_giong_nhanh',
    label: 'Giữ giọng nhân vật · bản nhanh',
    title: 'Giữ giọng nhân vật · bản nhanh',
    help: 'Nhanh hơn, chỉ dùng được với giọng có lời của đoạn mẫu.',
    adapter: 'f5tts_vi',
  },
  {
    key: 'giong_chuan',
    label: 'Giọng đọc chuẩn',
    title: 'Giọng đọc chuẩn',
    help: 'Một giọng chung cho mọi nhân vật, nhanh, không giữ chất giọng.',
    adapter: 'mms_tts_vie',
  },
  {
    key: 'giong_moi',
    label: 'Giọng mới của nhóm',
    title: 'Giọng mới của nhóm',
    help: 'Bản giọng mới nhóm tự huấn luyện cho tiếng Việt.',
    adapter: 'indextts25_vi',
  },
];

export function readerDef(key: ReaderKey): ReaderDef {
  return READERS.find((r) => r.key === key) ?? DEFAULT_READER;
}

/** Adapter TTS thật của một cách đọc theo capabilities (giu_giong = adapter mặc định có clone). */
export function readerAdapter(reader: ReaderDef, caps: Capabilities | undefined): TtsAdapterCapability | null {
  const list = caps?.adapters.tts ?? [];
  if (reader.adapter === null) {
    return list.find((a) => a.default && a.clone) ?? list.find((a) => a.name === caps?.tts.engine) ?? null;
  }
  return list.find((a) => a.name === reader.adapter) ?? null;
}

export interface ReaderOption {
  key: ReaderKey;
  label: string;
  disabled: boolean;
}

/**
 * Lựa chọn của ô "Đọc bằng". Cách đọc chưa có adapter (Giọng mới của nhóm trước khi có checkpoint) ghi "(sắp có)";
 * adapter có mà tạm chưa chạy được ghi "(tạm chưa dùng được)". Khi chưa đọc được capabilities thì chỉ mở cách
 * mặc định.
 */
export function readerOptions(caps: Capabilities | undefined): ReaderOption[] {
  return READERS.map((reader) => {
    if (!caps) return { key: reader.key, label: reader.label, disabled: reader.key !== 'giu_giong' };
    const adapter = readerAdapter(reader, caps);
    if (!adapter) {
      return { key: reader.key, label: `${reader.label} (sắp có)`, disabled: reader.key !== 'giu_giong' };
    }
    if (!adapter.available) {
      return { key: reader.key, label: `${reader.label} (tạm chưa dùng được)`, disabled: true };
    }
    return { key: reader.key, label: reader.label, disabled: false };
  });
}

/** Cách đọc có giữ chất giọng hay đọc bằng giọng chung. */
export function readerClones(reader: ReaderDef, caps: Capabilities | undefined): boolean {
  const adapter = readerAdapter(reader, caps);
  return adapter ? adapter.clone : reader.key !== 'giong_chuan';
}

export function readerNeedsRefText(reader: ReaderDef, caps: Capabilities | undefined): boolean {
  const adapter = readerAdapter(reader, caps);
  return adapter ? adapter.needs_ref_text : reader.key === 'giu_giong_nhanh';
}

export interface PreviewCheck {
  can: boolean;
  reason: string;
  /** Câu quá dài: chữ đỏ, viền ô đỏ. */
  tooLong: boolean;
  /** Giọng thiếu lời của đoạn mẫu cho bản nhanh: hiện nút đổi cách đọc. */
  needsFix: boolean;
}

/** Kiểm tra trước khi bấm "Nghe thử". */
export function previewCheck(input: {
  hasVoice: boolean;
  text: string;
  maxChars: number;
  needsRefText: boolean;
  voiceHasRefText: boolean;
  busy: boolean;
}): PreviewCheck {
  const len = Array.from(input.text.trim()).length;
  const base = { tooLong: false, needsFix: false };
  if (!input.hasVoice) return { ...base, can: false, reason: 'Chưa có giọng nào để nghe thử.' };
  if (input.text.trim() === '') return { ...base, can: false, reason: 'Bạn gõ một câu tiếng Việt để nghe thử nhé.' };
  if (len > input.maxChars) {
    return {
      ...base,
      can: false,
      tooLong: true,
      reason: `Câu dài ${len} ký tự, tối đa ${input.maxChars}. Bạn rút gọn bớt nhé.`,
    };
  }
  if (input.needsRefText && !input.voiceHasRefText) {
    return { ...base, can: false, needsFix: true, reason: 'Chọn giọng khác hoặc đổi cách đọc để nghe thử.' };
  }
  if (input.busy) return { ...base, can: false, reason: 'Đang đọc câu trước, bạn đợi một chút nhé.' };
  return { ...base, can: true, reason: 'Miễn phí, không trừ credit. Kết quả hiện ở mục Bạn vừa nghe sau vài giây.' };
}

/** Độ dài câu đếm theo ký tự hiển thị. */
export function charCount(text: string): number {
  return Array.from(text).length;
}

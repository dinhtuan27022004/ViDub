/**
 * Logic thuần của trang Khảo sát chất lượng (prototype Eval.dc.html): tên giọng dễ hiểu theo khoá
 * <adapter>_m<mức>, thang 1–5 bằng lời, giọng cao nhất, câu "Đọc nhanh" (chưa đủ chắc khi hai khoảng CI 95% chồng
 * nhau), mô tả khảo sát và lời mời.
 */
import type { MosScore, MosSet, MosSystemResult } from '@/api/adminEval';
import type { Tone } from '@/shared/theme/tokens';
import { formatDate, formatNumber } from '@/shared/format';

export type CriterionKey = 'naturalness' | 'similarity' | 'sync';

export interface Criterion {
  key: CriterionKey;
  label: string;
  question: string;
  /** Tên chỉ số, chỉ cho Chi tiết kỹ thuật. */
  tech: string;
}

export const CRITERIA: readonly Criterion[] = [
  { key: 'naturalness', label: 'Độ tự nhiên', question: 'Giọng nghe có tự nhiên không?', tech: 'MOS' },
  { key: 'similarity', label: 'Giống giọng gốc', question: 'Giọng có giống giọng gốc của nhân vật không?', tech: 'SMOS' },
  { key: 'sync', label: 'Khớp thời gian', question: 'Lời nói có khớp với khẩu hình và thời gian không?', tech: 'sync' },
];

/** Vì sao một ô là null: similarity của bản người thật, sync của giọng không kèm video. */
export const NULL_INFO: Record<Exclude<CriterionKey, 'naturalness'>, { label: string; why: string }> = {
  similarity: { label: 'Không tính', why: 'Người đọc khác người trong phim nên không so giọng.' },
  sync: { label: 'Không đo', why: 'Đoạn nghe của giọng này không kèm video.' },
};

export function nullInfo(key: CriterionKey): { label: string; why: string } {
  return key === 'naturalness' ? { label: 'Chưa có điểm', why: 'Chưa có ai chấm giọng này.' } : NULL_INFO[key];
}

export const SCALE = ['Rất kém', 'Kém', 'Tạm được', 'Tốt', 'Rất tốt'] as const;
export type ScaleWord = (typeof SCALE)[number];

export const SCALE_TONE: Record<ScaleWord, Tone> = {
  'Rất tốt': 'success',
  Tốt: 'info',
  'Tạm được': 'warning',
  Kém: 'danger',
  'Rất kém': 'danger',
};

/** Mức gần nhất trên thang chấm: 3,48 → "Tạm được", 3,52 → "Tốt". */
export function scaleWord(value: number): ScaleWord {
  const index = Math.min(5, Math.max(1, Math.round(value))) - 1;
  return SCALE[index] ?? 'Tạm được';
}

/** "3,61" */
export function score2(value: number): string {
  return formatNumber(value, 2);
}

/* ------------------------------------------------------------------ tên giọng */

export const HUMAN_REF = 'human_ref';

export type VoiceBadge = 'ref' | 'live' | 'trial' | 'low';

export const BADGE_LABEL: Record<VoiceBadge, { label: string; tone: Tone }> = {
  ref: { label: 'Bản tham chiếu', tone: 'neutral' },
  live: { label: 'Đang dùng', tone: 'info' },
  trial: { label: 'Đang thử nghiệm', tone: 'warning' },
  low: { label: 'Mốc thấp', tone: 'neutral' },
};

interface AdapterInfo {
  name: string;
  desc: string;
  badges: VoiceBadge[];
}

const ADAPTERS: Record<string, AdapterInfo> = {
  indextts2_vi: {
    name: 'Giữ giọng nhân vật',
    desc: 'Giọng người dùng đang dùng mặc định, ưu tiên khớp khẩu hình.',
    badges: ['live'],
  },
  indextts25_vi: {
    name: 'Giọng mới của nhóm',
    desc: 'Giọng nhóm luyện thêm cho tiếng Việt. Người dùng đang thấy là “Sắp có”.',
    badges: ['trial'],
  },
  indextts25_base: {
    name: 'Bản gốc chưa học tiếng Việt',
    desc: 'Bản gốc chưa luyện thêm tiếng Việt, dùng để so sánh.',
    badges: ['trial'],
  },
  f5tts_vi: { name: 'Giữ giọng nhân vật · bản nhanh', desc: 'Nhanh hơn, cần đoạn thoại mẫu rõ lời.', badges: ['live'] },
  mms_tts_vie: {
    name: 'Giọng đọc chuẩn',
    desc: 'Một giọng chung cho mọi nhân vật, không giữ chất giọng. Là mốc thấp để so sánh.',
    badges: ['live', 'low'],
  },
  vixtts: {
    name: 'Bản thử nghiệm giữ chất giọng',
    desc: 'Bản thử nghiệm, chưa khớp khẩu hình.',
    badges: ['trial'],
  },
};

/** Hậu tố theo mức điều khiển thời lượng; mức 2 là mức mặc định nên không ghi. */
const LEVEL_SUFFIX: Record<string, string> = {
  '1': ' · co giãn tốc độ',
  '3': ' · khớp chính xác',
};

const SINGLE_LEVEL = new Set(['mms_tts_vie']);

export interface VoiceInfo {
  key: string;
  name: string;
  desc: string;
  badges: VoiceBadge[];
  /** Bản đọc của người thật (mốc so sánh, không tính giống giọng gốc). */
  ref: boolean;
}

/** Tên dễ hiểu của một khoá hệ thống ("indextts25_vi_m3" → "Giọng mới của nhóm · khớp chính xác"). */
export function voiceInfo(key: string): VoiceInfo {
  if (key === HUMAN_REF) {
    return {
      key,
      name: 'Giọng người thật (bản tham chiếu)',
      desc: 'Người Việt đọc bản dịch, đã đồng ý cho dùng giọng. Là mốc cao nhất để so sánh.',
      badges: ['ref'],
      ref: true,
    };
  }
  const match = /^(.+)_m(\d)$/.exec(key);
  const adapter = match?.[1] ?? key;
  const level = match?.[2] ?? null;
  const info = ADAPTERS[adapter];
  if (!info) return { key, name: `Giọng ${key}`, desc: 'Giọng chưa có mô tả.', badges: [], ref: false };
  const suffix = level && !SINGLE_LEVEL.has(adapter) ? (LEVEL_SUFFIX[level] ?? '') : '';
  const desc =
    level === '3' && !SINGLE_LEVEL.has(adapter)
      ? 'Cùng giọng này, chỉnh độ dài từng câu khớp đúng lúc nhân vật nói.'
      : info.desc;
  return { key, name: `${info.name}${suffix}`, desc, badges: info.badges, ref: false };
}

/* ------------------------------------------------------------------ kết quả */

export function scoreOf(r: MosSystemResult, key: CriterionKey): MosScore | null {
  return r[key] ?? null;
}

/** Giọng lồng tiếng có điểm cao nhất ở một câu hỏi (không tính bản người thật). */
export function bestSystem(results: readonly MosSystemResult[], key: CriterionKey): string | null {
  let top: { system: string; mean: number } | null = null;
  for (const r of results) {
    const s = scoreOf(r, key);
    if (r.system === HUMAN_REF || !s) continue;
    if (!top || s.mean > top.mean) top = { system: r.system, mean: s.mean };
  }
  return top?.system ?? null;
}

/** Thứ tự hiện: theo khảo sát, hoặc điểm cao đến thấp (ô null xuống cuối, giữ thứ tự khảo sát khi bằng nhau). */
export function sortResults(
  results: readonly MosSystemResult[],
  key: CriterionKey,
  sort: 'order' | 'score',
): MosSystemResult[] {
  const indexed = results.map((r, idx) => ({ r, idx }));
  if (sort === 'score') {
    indexed.sort((a, b) => {
      const va = scoreOf(a.r, key)?.mean ?? null;
      const vb = scoreOf(b.r, key)?.mean ?? null;
      if (va === null && vb === null) return a.idx - b.idx;
      if (va === null) return 1;
      if (vb === null) return -1;
      return vb - va || a.idx - b.idx;
    });
  }
  return indexed.map((x) => x.r);
}

export interface QuickLine {
  criterion: string;
  text: string;
}

/** "Đọc nhanh": hai giọng lồng tiếng cao nhất mỗi câu hỏi; hai khoảng CI 95% chồng nhau thì "chưa đủ chắc". */
export function quickSummary(results: readonly MosSystemResult[]): QuickLine[] {
  const out: QuickLine[] = [];
  for (const c of CRITERIA) {
    const cand = results
      .filter((r) => r.system !== HUMAN_REF && scoreOf(r, c.key))
      .sort((a, b) => (scoreOf(b, c.key)?.mean ?? 0) - (scoreOf(a, c.key)?.mean ?? 0));
    const first = cand[0];
    const second = cand[1];
    const a = first ? scoreOf(first, c.key) : null;
    const b = second ? scoreOf(second, c.key) : null;
    if (!first || !second || !a || !b) continue;
    const overlap = a.mean - a.ci95 <= b.mean + b.ci95;
    out.push({
      criterion: c.label,
      text:
        `“${voiceInfo(first.system).name}” cao nhất (${score2(a.mean)}), tiếp theo là “${voiceInfo(second.system).name}” (${score2(b.mean)}). ` +
        (overlap
          ? 'Hai giọng chênh nhau ít, chưa đủ chắc để nói giọng nào hơn.'
          : 'Cách biệt đủ rõ để nói giọng đầu hơn.'),
    });
  }
  return out;
}

/* ------------------------------------------------------------------ khảo sát */

/** Số đoạn của mỗi giọng trong một phiên (chia đều) hoặc null khi không chia hết. */
export function clipsPerVoice(set: MosSet): number | null {
  const n = set.systems.length;
  return n > 0 && set.items_per_session % n === 0 ? set.items_per_session / n : null;
}

/** "30 câu thoại, mỗi câu có 6 giọng đọc. Mỗi người nghe 30 đoạn theo thứ tự xáo trộn riêng, ..." */
export function surveyDescription(set: MosSet): string {
  const perVoice = clipsPerVoice(set);
  return (
    `${set.sentences} câu thoại, mỗi câu có ${set.systems.length} giọng đọc. Mỗi người nghe ${set.items_per_session} đoạn ` +
    `theo thứ tự xáo trộn riêng, mỗi câu một lần${perVoice ? ` và mỗi giọng ${perVoice} đoạn` : ''}. ` +
    `Tạo ngày ${formatDate(set.created_at)}.`
  );
}

/** Ghi chú dưới thẻ khảo sát: cần thêm bao nhiêu người, hoặc bộ đã đóng. */
export function surveyNote(set: MosSet): string {
  if (set.status === 'closed') {
    return set.main ? 'Khảo sát đã đóng, không nhận người nghe mới.' : 'Dùng để thử trang khảo sát, không đưa vào báo cáo.';
  }
  if (set.min_raters === null) return 'Khảo sát không đặt số người tối thiểu.';
  const need = Math.max(0, set.min_raters - set.raters);
  return need > 0
    ? `Cần thêm ${need} người để đủ mức tối thiểu ${set.min_raters} người.`
    : 'Đã đủ số người tối thiểu.';
}

/** Mỗi đoạn nghe mất khoảng nửa phút (30 đoạn khoảng 15 phút). */
const MINUTES_PER_CLIP = 0.5;

export function inviteText(set: MosSet, link: string): string {
  const minutes = Math.max(1, Math.round(set.items_per_session * MINUTES_PER_CLIP));
  return (
    `Chào bạn, nhóm mình đang khảo sát chất lượng giọng lồng tiếng Việt. Bạn đeo tai nghe, nghe ${set.items_per_session} ` +
    `đoạn ngắn và chấm mỗi đoạn từ 1 đến 5 nhé, mất khoảng ${minutes} phút. Không cần tạo tài khoản, nếu bỏ dở thì mở ` +
    `lại link là làm tiếp được. Link khảo sát: ${link}`
  );
}

/** Bộ chọn sẵn khi mở trang: bộ chính đang mở, rồi bộ đang mở, rồi bộ đầu tiên. */
export function defaultSet(sets: readonly MosSet[]): MosSet | null {
  return sets.find((s) => s.main && s.status === 'open') ?? sets.find((s) => s.status === 'open') ?? sets[0] ?? null;
}

/** Địa chỉ đầy đủ của trang khảo sát công khai (link của API là đường dẫn tương đối /eval/{set_id}). */
export function surveyUrl(set: Pick<MosSet, 'link'>, origin: string = window.location.origin): string {
  return new URL(set.link, origin).toString();
}

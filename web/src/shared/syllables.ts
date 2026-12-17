/**
 * Đếm âm tiết lời Việt như máy chủ (bản TypeScript của dubcore.tts.vi_normalize.normalize_vi và
 * dubcore.translate.budget.count_syllables, ADR 0993).
 *
 * Ngân sách độ dài của một câu dịch tính bằng âm tiết đọc ra: số, ngày giờ, đơn vị, tiền, chữ viết tắt được đọc
 * thành chữ trước khi đếm ("19" là "mười chín" = 2 âm tiết), dấu câu không tính, mỗi tiếng tiếng Việt là một âm
 * tiết, từ nước ngoài đếm theo cụm nguyên âm. Hai bên cùng kiểm bằng schemas/fixtures/text/vi_syllables.json (sinh
 * từ bộ đếm Python bằng scripts/gen_vi_syllables.py), nên số trên trang Duyệt phụ đề khớp cờ too_long/too_short
 * của máy chủ. Sửa luật ở đây thì sửa cả bản Python và sinh lại fixture.
 */

const DIGITS = ['không', 'một', 'hai', 'ba', 'bốn', 'năm', 'sáu', 'bảy', 'tám', 'chín'] as const;
const BILLION = 1_000_000_000n;
const MAX_GROUPED_DIGITS = 15;
const LETTER = 'A-Za-z\\u00c0-\\u00d6\\u00d8-\\u00f6\\u00f8-\\u024f\\u1e00-\\u1eff';
const NOT_LETTER_BEFORE = `(?<![${LETTER}])`;
const NOT_LETTER_AFTER = `(?![${LETTER}])`;
/** \b của Python (từ Unicode): đầu và cuối một chuỗi chữ/số. */
const WB_BEFORE = '(?<![\\p{L}\\p{N}_])';
const WB_AFTER = '(?![\\p{L}\\p{N}_])';

/* ------------------------------------------------------------------ đọc số */

function digit(n: number): string {
  return DIGITS[n] ?? '';
}

function readTriple(n: number, leading: boolean): string {
  const hundreds = Math.floor(n / 100);
  const tens = Math.floor(n / 10) % 10;
  const units = n % 10;
  const parts: string[] = [];
  if (hundreds || !leading) parts.push(digit(hundreds), 'trăm');
  if (tens === 0) {
    if (units) {
      if (parts.length) parts.push('linh');
      parts.push(digit(units));
    }
  } else if (tens === 1) {
    parts.push('mười');
    if (units === 5) parts.push('lăm');
    else if (units) parts.push(digit(units));
  } else {
    parts.push(digit(tens), 'mươi');
    if (units === 1) parts.push('mốt');
    else if (units === 4) parts.push('tư');
    else if (units === 5) parts.push('lăm');
    else if (units) parts.push(digit(units));
  }
  return parts.join(' ');
}

function readBelowBillion(n: number, leading: boolean): string {
  const parts: string[] = [];
  let first = leading;
  const groups: [number, string][] = [
    [Math.floor(n / 1_000_000), 'triệu'],
    [Math.floor(n / 1000) % 1000, 'nghìn'],
    [n % 1000, ''],
  ];
  for (const [value, unit] of groups) {
    if (value) {
      parts.push(readTriple(value, first));
      if (unit) parts.push(unit);
      first = false;
    }
  }
  return parts.join(' ');
}

/** Số nguyên -> chữ (tới hàng tỷ và hơn): 21 "hai mươi mốt", 2024 "hai nghìn không trăm hai mươi tư". */
export function readNumber(value: number | bigint): string {
  const n = typeof value === 'bigint' ? value : BigInt(value);
  if (n < 0n) return `âm ${readNumber(-n)}`;
  if (n === 0n) return DIGITS[0];
  const high = n / BILLION;
  const low = Number(n % BILLION);
  if (high > 0n) {
    const text = `${readNumber(high)} tỷ`;
    return low ? `${text} ${readBelowBillion(low, false)}` : text;
  }
  return readBelowBillion(low, true);
}

/** Đọc từng chữ số: "0912" -> "không chín một hai". */
export function readDigits(digits: string): string {
  return Array.from(digits)
    .filter((c) => c >= '0' && c <= '9')
    .map((c) => digit(Number(c)))
    .join(' ');
}

function readOrdinal(n: number): string {
  if (n === 1) return 'nhất';
  if (n === 4) return 'tư';
  return readNumber(n);
}

function readMonth(m: number): string {
  return m === 4 ? 'tư' : readNumber(m);
}

function readIntStr(digits: string): string {
  if ((digits.length > 1 && digits.startsWith('0')) || digits.length > MAX_GROUPED_DIGITS) return readDigits(digits);
  return readNumber(BigInt(digits));
}

function readFraction(digits: string): string {
  if (digits.startsWith('0') || digits.length > 2) return readDigits(digits);
  return readNumber(Number(digits));
}

const VI_GROUPED = '\\d{1,3}(?:\\.\\d{3})+(?:,\\d+)?';
const EN_GROUPED = '\\d{1,3}(?:,\\d{3})+(?:\\.\\d+)?';
const NUM = `(?:${VI_GROUPED}|${EN_GROUPED}|\\d+(?:[.,]\\d+)?)`;
const VI_GROUPED_FULL = new RegExp(`^${VI_GROUPED}$`);
const EN_GROUPED_FULL = new RegExp(`^${EN_GROUPED}$`);
const DECIMAL_FULL = /^(\d+)[.,](\d+)$/;

function partition(token: string, sep: string): [string, string] {
  const at = token.indexOf(sep);
  return at < 0 ? [token, ''] : [token.slice(0, at), token.slice(at + 1)];
}

/** Một số viết bằng chữ số (có thể có dấu nghìn, phần thập phân) -> chữ. */
export function readNumeral(token: string): string {
  if (VI_GROUPED_FULL.test(token)) {
    const [intPart, frac] = partition(token, ',');
    const text = readNumber(BigInt(intPart.replaceAll('.', '')));
    return frac ? `${text} phẩy ${readFraction(frac)}` : text;
  }
  if (EN_GROUPED_FULL.test(token)) {
    const [intPart, frac] = partition(token, '.');
    const text = readNumber(BigInt(intPart.replaceAll(',', '')));
    return frac ? `${text} phẩy ${readFraction(frac)}` : text;
  }
  const m = DECIMAL_FULL.exec(token);
  if (m) return `${readIntStr(m[1] ?? '')} phẩy ${readFraction(m[2] ?? '')}`;
  return readIntStr(token);
}

/* ------------------------------------------------------------------ đơn vị, tiền, viết tắt */

/** Đơn vị/tiền đứng sau số, đúng thứ tự của bản Python (khoá dài thử trước). */
const UNITS_AFTER: [string, string][] = [
  ['km/h', 'ki lô mét trên giờ'],
  ['m/s', 'mét trên giây'],
  ['km²', 'ki lô mét vuông'],
  ['km2', 'ki lô mét vuông'],
  ['m²', 'mét vuông'],
  ['m2', 'mét vuông'],
  ['m³', 'mét khối'],
  ['m3', 'mét khối'],
  ['cm', 'xăng ti mét'],
  ['mm', 'mi li mét'],
  ['km', 'ki lô mét'],
  ['m', 'mét'],
  ['kg', 'ki lô gam'],
  ['mg', 'mi li gam'],
  ['g', 'gam'],
  ['ml', 'mi li lít'],
  ['l', 'lít'],
  ['°C', 'độ C'],
  ['°F', 'độ F'],
  ['°', 'độ'],
  ['%', 'phần trăm'],
  ['VNĐ', 'đồng'],
  ['VND', 'đồng'],
  ['vnđ', 'đồng'],
  ['vnd', 'đồng'],
  ['đồng', 'đồng'],
  ['đ', 'đồng'],
  ['USD', 'đô la'],
  ['usd', 'đô la'],
  ['$', 'đô la'],
  ['€', 'ơ rô'],
  ['EUR', 'ơ rô'],
  ['£', 'bảng'],
  ['¥', 'yên'],
  ['k', 'nghìn'],
  ['K', 'nghìn'],
  ['tr', 'triệu'],
  ['h', 'giờ'],
  ['ph', 'phút'],
];
const UNIT_WORDS = new Map(UNITS_AFTER);
const CURRENCY_BEFORE = new Map([
  ['$', 'đô la'],
  ['€', 'ơ rô'],
  ['£', 'bảng'],
  ['¥', 'yên'],
]);

function escapeRe(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&');
}

const UNIT_RE = UNITS_AFTER.map(([k], i) => ({ k, i }))
  .sort((a, b) => b.k.length - a.k.length || a.i - b.i)
  .map(({ k }) => escapeRe(k))
  .join('|');

const UPPER_VI = 'A-ZĐ\\u00c0-\\u00dd\\u1ea0-\\u1ef8';
const LOWER_VI = 'a-zđ\\u00e0-\\u00fd\\u1ea1-\\u1ef9';

const ABBREVIATIONS: [RegExp, string][] = [
  [new RegExp(`${WB_BEFORE}TP\\.?\\s*HCM${WB_AFTER}`, 'gu'), 'thành phố Hồ Chí Minh'],
  [new RegExp(`${WB_BEFORE}TP\\.\\s*(?=[${UPPER_VI}])`, 'gu'), 'thành phố '],
  [new RegExp(`${WB_BEFORE}TP\\s+(?=[${UPPER_VI}][${LOWER_VI}])`, 'gu'), 'thành phố '],
  [new RegExp(`${WB_BEFORE}HCM${WB_AFTER}`, 'gu'), 'Hồ Chí Minh'],
  [new RegExp(`${WB_BEFORE}VN${WB_AFTER}`, 'gu'), 'Việt Nam'],
  [new RegExp(`${WB_BEFORE}v\\.v\\.?(?=[^\\p{L}\\p{N}_]|$)`, 'gu'), 'vân vân'],
  [new RegExp(`${WB_BEFORE}PGS\\.?\\s*TS\\.?(?=\\s)`, 'gu'), 'phó giáo sư tiến sĩ'],
  [new RegExp(`${WB_BEFORE}GS\\.?\\s*TS\\.?(?=\\s)`, 'gu'), 'giáo sư tiến sĩ'],
  [new RegExp(`${WB_BEFORE}PGS\\.(?=\\s)`, 'gu'), 'phó giáo sư'],
  [new RegExp(`${WB_BEFORE}GS\\.(?=\\s)`, 'gu'), 'giáo sư'],
  [new RegExp(`${WB_BEFORE}ThS\\.(?=\\s)`, 'gu'), 'thạc sĩ'],
  [new RegExp(`${WB_BEFORE}TS\\.(?=\\s)`, 'gu'), 'tiến sĩ'],
  [new RegExp(`${WB_BEFORE}BS\\.(?=\\s)`, 'gu'), 'bác sĩ'],
  [new RegExp(`${NOT_LETTER_BEFORE}[Kk]o${NOT_LETTER_AFTER}`, 'gu'), 'không'],
  [new RegExp(`${NOT_LETTER_BEFORE}[Đđ]c${NOT_LETTER_AFTER}`, 'gu'), 'được'],
  [new RegExp(`${NOT_LETTER_BEFORE}(?:OK|Ok|ok|okay|Okay)${NOT_LETTER_AFTER}`, 'gu'), 'ô kê'],
];

function isUpperChar(c: string): boolean {
  return c.toUpperCase() === c && c.toLowerCase() !== c;
}

function isLowerChar(c: string): boolean {
  return c.toLowerCase() === c && c.toUpperCase() !== c;
}

/** str.isupper() của Python: có chữ phân biệt hoa thường và mọi chữ đó đều hoa. */
function isUpperString(s: string): boolean {
  return s.toUpperCase() === s && s.toLowerCase() !== s;
}

function keepCase(original: string, expansion: string): string {
  const first = original.slice(0, 1);
  if (
    Array.from(original).length > 1 &&
    isUpperChar(first) &&
    !isUpperString(original) &&
    isLowerChar(expansion.slice(0, 1))
  ) {
    return expansion.slice(0, 1).toUpperCase() + expansion.slice(1);
  }
  return expansion;
}

/* ------------------------------------------------------------------ số La Mã */

const ROMAN: Record<string, number> = { I: 1, V: 5, X: 10, L: 50, C: 100, D: 500, M: 1000 };
const ROMAN_TABLE: [number, string][] = [
  [1000, 'M'],
  [900, 'CM'],
  [500, 'D'],
  [400, 'CD'],
  [100, 'C'],
  [90, 'XC'],
  [50, 'L'],
  [40, 'XL'],
  [10, 'X'],
  [9, 'IX'],
  [5, 'V'],
  [4, 'IV'],
  [1, 'I'],
];

function intToRoman(value: number): string {
  let n = value;
  let out = '';
  for (const [v, sym] of ROMAN_TABLE) {
    while (n >= v) {
      out += sym;
      n -= v;
    }
  }
  return out;
}

function romanToInt(s: string): number | null {
  if (!s || Array.from(s).some((c) => !(c in ROMAN))) return null;
  let total = 0;
  let prev = 0;
  for (const c of Array.from(s).reverse()) {
    const v = ROMAN[c] ?? 0;
    total += v < prev ? -v : v;
    prev = Math.max(prev, v);
  }
  return total > 0 && total < 4000 && intToRoman(total) === s ? total : null;
}

/* ------------------------------------------------------------------ các bước thay thế */

const SPACES = /[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000\t\r\n\f\v]+/gu;
const ZERO_WIDTH = /[\u200b-\u200d\u2060\ufeff\u00ad]/gu;
const PREV_WORD = new RegExp(`([${LETTER}]+)\\s*$`, 'u');

function precedingWord(text: string, pos: number): string {
  const m = PREV_WORD.exec(text.slice(Math.max(0, pos - 40), pos));
  return m?.[1]?.toLowerCase() ?? '';
}

const DATE_WORDS_IMPLIED = ['ngày', 'mùng', 'mồng', 'hôm', 'sáng', 'trưa', 'chiều', 'tối', 'đêm', 'lễ'];
const DATE_WORDS = [...DATE_WORDS_IMPLIED, 'từ', 'đến', 'tới', 'trước', 'sau'];

const FULL_DATE = /(?<![\d.,/])(0?[1-9]|[12]\d|3[01])([/.-])(0?[1-9]|1[0-2])\2(\d{4})(?![\d/])/gu;
const MONTH_YEAR = /(?<![\d.,/])(0?[1-9]|1[0-2])\/(\d{4})(?![\d/])/gu;
const DAY_MONTH = /(?<![\d.,/])(0?[1-9]|[12]\d|3[01])\/(0?[1-9]|1[0-2])(?![\d/])/gu;

type Replacer = (match: string, ...rest: unknown[]) => string;

/** Bọc hàm thay thế: trả nhóm (string | undefined), vị trí và chuỗi gốc như m.group/m.start/m.string của Python. */
function withMatch(fn: (groups: (string | undefined)[], offset: number, whole: string, match: string) => string): Replacer {
  return (match: string, ...rest: unknown[]) => {
    const tail = rest[rest.length - 1];
    const hasNamed = typeof tail === 'object' && tail !== null;
    const end = hasNamed ? rest.length - 1 : rest.length;
    const whole = rest[end - 1] as string;
    const offset = rest[end - 2] as number;
    const groups = rest.slice(0, end - 2) as (string | undefined)[];
    return fn(groups, offset, whole, match);
  };
}

function subDates(input: string): string {
  let text = input.replace(
    FULL_DATE,
    withMatch((g, offset, whole) => {
      const d = Number(g[0]);
      const mo = Number(g[2]);
      const y = Number(g[3]);
      const prefix = DATE_WORDS_IMPLIED.includes(precedingWord(whole, offset)) ? '' : 'ngày ';
      return `${prefix}${readNumber(d)} tháng ${readMonth(mo)} năm ${readNumber(y)}`;
    }),
  );
  text = text.replace(
    MONTH_YEAR,
    withMatch((g, offset, whole) => {
      const prefix = precedingWord(whole, offset) === 'tháng' ? '' : 'tháng ';
      return `${prefix}${readMonth(Number(g[0]))} năm ${readNumber(Number(g[1]))}`;
    }),
  );
  return text.replace(
    DAY_MONTH,
    withMatch((g, offset, whole) => {
      const a = Number(g[0]);
      const b = Number(g[1]);
      const word = precedingWord(whole, offset);
      if (!DATE_WORDS.includes(word) && a < b) return `${readNumber(a)} phần ${readNumber(b)}`;
      const prefix = DATE_WORDS_IMPLIED.includes(word) ? '' : 'ngày ';
      return `${prefix}${readNumber(a)} tháng ${readMonth(b)}`;
    }),
  );
}

const CLOCK = /(?<![\d:.,])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?![\d:])/gu;
const HOUR_H = new RegExp(`(?<![\\d.,])([01]?\\d|2[0-3])h([0-5]\\d)?(?![${LETTER}\\d])`, 'gu');

function subTimes(text: string): string {
  const clocked = text.replace(
    CLOCK,
    withMatch((g) => {
      const h = Number(g[0]);
      const mi = Number(g[1]);
      const s = g[2];
      let out = `${readNumber(h)} giờ`;
      if (mi) out += ` ${readNumber(mi)} phút`;
      if (s !== undefined && Number(s)) out += ` ${readNumber(Number(s))} giây`;
      return out;
    }),
  );
  return clocked.replace(
    HOUR_H,
    withMatch((g) => {
      const mi = g[1];
      return `${readNumber(Number(g[0]))} giờ` + (mi && Number(mi) ? ` ${readNumber(Number(mi))}` : '');
    }),
  );
}

const ROMAN_AFTER = new RegExp(
  `${WB_BEFORE}(thế kỷ|thế kỉ|Thế kỷ|Thế kỉ|thứ|Thứ|chương|Chương|phần|Phần|tập|Tập|hồi|Hồi|khoá|Khoá|khóa|Khóa)` +
    `\\s+([IVXLCDM]+)${WB_AFTER}`,
  'gu',
);
const ORDINAL = new RegExp(`${WB_BEFORE}([Tt]hứ)\\s+(\\d{1,3})(?!\\d|[.,/:]\\d)`, 'gu');

function subRoman(text: string): string {
  return text.replace(
    ROMAN_AFTER,
    withMatch((g, _offset, _whole, match) => {
      const value = romanToInt(g[1] ?? '');
      if (value === null) return match;
      const word = g[0] ?? '';
      return `${word} ${word.toLowerCase() === 'thứ' ? readOrdinal(value) : readNumber(value)}`;
    }),
  );
}

function subOrdinals(text: string): string {
  return text.replace(
    ORDINAL,
    withMatch((g) => `${g[0] ?? ''} ${readOrdinal(Number(g[1]))}`),
  );
}

const END = `(?![${LETTER}\\d²³])`;
const RANGE = new RegExp(
  `(?<![\\d.,\\-–—])((?!0\\d)${NUM})\\s?[-–—]\\s?((?!0\\d)${NUM})(?![\\d.,])(?:\\s?(${UNIT_RE})${END})?`,
  'gu',
);
const METER_CM = new RegExp(`(?<![\\d.,])(\\d)m(\\d{1,2})(?![\\d${LETTER}])`, 'gu');
const CURRENCY_FIRST = new RegExp(`([$€£¥])\\s?(${NUM})(?!\\d)`, 'gu');
const NEGATIVE = new RegExp(`(^|[\\s(\\[:=])[-−](${NUM})(?!\\d)`, 'gu');
const NUM_UNIT = new RegExp(`(${NUM})\\s?(${UNIT_RE})${END}`, 'gu');
const PLAIN_NUM = new RegExp(NUM, 'gu');
const LETTER_CHAR = new RegExp(`[${LETTER}]`, 'u');

/** Chèn dấu cách khi số dính vào chữ (U23 -> "U hai mươi ba", 5người -> "năm người"). */
function spaced(whole: string, start: number, end: number, words: string): string {
  const before = start > 0 && LETTER_CHAR.test(whole.charAt(start - 1)) ? ' ' : '';
  const after = end < whole.length && LETTER_CHAR.test(whole.charAt(end)) ? ' ' : '';
  return `${before}${words}${after}`;
}

function numericValue(token: string): number | null {
  let value: number;
  if (VI_GROUPED_FULL.test(token)) value = Number(token.replaceAll('.', '').replace(',', '.'));
  else if (EN_GROUPED_FULL.test(token)) value = Number(token.replaceAll(',', ''));
  else value = Number(token.replace(',', '.'));
  return Number.isNaN(value) ? null : value;
}

function subNumbers(input: string): string {
  let text = input.replace(
    METER_CM,
    withMatch((g) => `${readNumber(Number(g[0]))} mét ${readNumber(Number(g[1]))}`),
  );
  text = text.replace(
    RANGE,
    withMatch((g) => {
      const a = g[0] ?? '';
      const b = g[1] ?? '';
      const unit = g[2];
      const va = numericValue(a);
      const vb = numericValue(b);
      const joiner = va !== null && vb !== null && va < vb ? ' đến ' : ' ';
      const out = `${readNumeral(a)}${joiner}${readNumeral(b)}`;
      return unit ? `${out} ${UNIT_WORDS.get(unit) ?? ''}` : out;
    }),
  );
  text = text.replace(
    CURRENCY_FIRST,
    withMatch((g, offset, whole, match) =>
      spaced(whole, offset, offset + match.length, `${readNumeral(g[1] ?? '')} ${CURRENCY_BEFORE.get(g[0] ?? '') ?? ''}`),
    ),
  );
  text = text.replace(
    NEGATIVE,
    withMatch((g) => `${g[0] ?? ''}âm ${readNumeral(g[1] ?? '')}`),
  );
  text = text.replace(
    NUM_UNIT,
    withMatch((g, offset, whole, match) =>
      spaced(whole, offset, offset + match.length, `${readNumeral(g[0] ?? '')} ${UNIT_WORDS.get(g[1] ?? '') ?? ''}`),
    ),
  );
  return text.replace(
    PLAIN_NUM,
    withMatch((_g, offset, whole, match) => spaced(whole, offset, offset + match.length, readNumeral(match))),
  );
}

function subSymbols(input: string): string {
  let text = input.replace(/\s*&\s*/gu, ' và ');
  text = text.replace(/(?<=[\p{L}\p{N}_])@(?=[\p{L}\p{N}_])/gu, ' a còng ');
  text = text.replace(/(?<=\s)\+(?=\s)/gu, 'cộng');
  text = text.replace(/(?<=\s)=(?=\s)/gu, 'bằng');
  text = text.replace(/(?<=\s)[x×](?=\s)/gu, 'nhân');
  text = text.replaceAll('%', ' phần trăm ');
  return text.replaceAll('°', ' độ ');
}

function cleanup(input: string): string {
  return input
    .replace(/ {2,}/gu, ' ')
    .replace(/ +([,.;:!?…)\]}”’])/gu, '$1')
    .replace(/([([{“‘]) +/gu, '$1')
    .trim();
}

/** Chuẩn hoá câu tiếng Việt như khâu TTS: NFC, viết tắt, ngày giờ, số, đơn vị và ký hiệu thành chữ. */
export function normalizeVi(text: string | null | undefined): string {
  if (!text) return '';
  let t = text.normalize('NFC');
  t = t.replace(ZERO_WIDTH, '');
  t = t.replace(SPACES, ' ');
  for (const [pattern, expansion] of ABBREVIATIONS) {
    t = t.replace(pattern, (match) => keepCase(match, expansion));
  }
  t = subRoman(t);
  t = subDates(t);
  t = subTimes(t);
  t = subOrdinals(t);
  t = subNumbers(t);
  t = subSymbols(t);
  return cleanup(t.normalize('NFC'));
}

/* ------------------------------------------------------------------ đếm âm tiết */

const TOKEN = /[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)*/gu;
const VOWEL_GROUP = /[aeiouy]+/g;
const CJK =
  /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af\u{20000}-\u{2ebef}\u{30000}-\u{3134f}]/gu;
const TONE_MARKS = /[\u0300\u0301\u0303\u0309\u0323]/gu;
const VI_SYLLABLE = /^(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdđghklmnpqrstvx])?[aăâeêioôơuưy]{1,3}(?:ch|ng|nh|[cmnpt])?$/u;
const SILENT_E = /[^aeiouy]e$/;
const SILENT_ES = /[^aeiouyszxcgh]es$/;
const LE_END = /[^aeiouy]le$/;

/** Từ có hình dạng một âm tiết tiếng Việt (bỏ dấu thanh): "người", "khuya", "quốc", "gì". */
export function isVietnameseSyllable(word: string): boolean {
  const stripped = word.toLowerCase().normalize('NFD').replace(TONE_MARKS, '').normalize('NFC');
  return VI_SYLLABLE.test(stripped);
}

function asciiBase(word: string): string {
  return word.replaceAll('đ', 'd').replaceAll('Đ', 'D').normalize('NFD').replace(/\p{M}/gu, '');
}

function wordSyllables(word: string): number {
  if (!word) return 0;
  const cjk = word.match(CJK)?.length ?? 0;
  if (cjk) {
    const rest = word.replace(CJK, ' ');
    return cjk + (rest.match(TOKEN) ?? []).reduce((sum, w) => sum + wordSyllables(w), 0);
  }
  if (/^\p{N}+$/u.test(word)) return Array.from(word).length;
  const letters = Array.from(word).filter((c) => /\p{L}/u.test(c));
  const upper = letters.length >= 2 && letters.every(isUpperChar);
  if (upper && letters.length <= 3 && !isVietnameseSyllable(word)) return letters.length;
  const base = asciiBase(word.toLowerCase()).replaceAll("'", '').replaceAll('’', '');
  let groups = base.match(VOWEL_GROUP)?.length ?? 0;
  if (groups === 0) return upper ? letters.length : 1;
  if (groups > 1 && ((SILENT_E.test(base) && !LE_END.test(base)) || SILENT_ES.test(base))) groups -= 1;
  return groups;
}

/** Số âm tiết đọc ra của lời Việt (đếm sau normalizeVi; dấu câu không tính). */
export function countSyllables(text: string | null | undefined): number {
  if (!text) return 0;
  return (normalizeVi(text).match(TOKEN) ?? []).reduce((sum, w) => sum + wordSyllables(w), 0);
}

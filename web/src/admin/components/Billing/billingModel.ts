/**
 * Logic thuần của trang Credit và giao dịch (prototype AdminBilling.dc.html): nhãn bằng lời, kiểm tra ô nhập của
 * bảng giá và gói credit, danh sách thay đổi trước khi lưu, ví dụ "Người dùng sẽ trả bao nhiêu".
 */
import type {
  AdminPack,
  CreditExpiry,
  ExtraVersion,
  OrderStatus,
  PaymentMethod,
  PricingSettings,
  PricingSettingsBody,
  RerunEdited,
  TransactionItem,
} from '@/api/adminBilling';
import type { FriendlyError } from '@/shared/errors';
import type { Tone } from '@/shared/theme/tokens';
import { formatCredits, formatMoney, formatNumber, toZonedIsoDate } from '@/shared/format';

/* ------------------------------------------------------------------ nhãn */

export const ORDER_STATUS_LABEL: Record<OrderStatus, string> = {
  succeeded: 'Thành công',
  pending: 'Đang chờ',
  failed: 'Thất bại',
  expired: 'Hết hạn',
  refunded: 'Đã hoàn tiền',
};

export const ORDER_STATUS_TONE: Record<OrderStatus, Tone> = {
  succeeded: 'success',
  pending: 'warning',
  failed: 'danger',
  expired: 'neutral',
  refunded: 'neutral',
};

/** Thứ tự nút lọc trạng thái (prototype có 5 nút; "Hết hạn" thêm theo Hợp đồng API, ADR 0951). */
export const STATUS_FILTERS: readonly ('all' | OrderStatus)[] = [
  'all',
  'succeeded',
  'pending',
  'failed',
  'expired',
  'refunded',
];

export const METHOD_LABEL: Record<PaymentMethod, string> = {
  bank_qr: 'Quét mã QR ngân hàng',
  e_wallet: 'Ví điện tử',
  card: 'Thẻ quốc tế',
};

/** Cổng của đơn (docs/adr/1029): đơn thanh toán thử không có tiền thật, không tính vào doanh thu khi đã bật SePay. */
export const PROVIDER_LABEL: Record<TransactionItem['provider'], string> = {
  simulated: 'Thanh toán thử',
  sandbox: 'Cổng sandbox',
  sepay: 'SePay',
};

export const EXTRA_LABEL: Record<ExtraVersion, string> = {
  same_as_new: 'Tính như lồng mới',
  half_price: 'Giảm một nửa',
  free: 'Miễn phí',
};

/** Nhãn của ô chọn (có "khuyên dùng") và nhãn khi xem (prototype RERUN_OPTS). */
export const RERUN_OPTION_LABEL: Record<RerunEdited, string> = {
  free: 'Miễn phí (khuyên dùng)',
  full_price: 'Tính như lồng mới',
};
export const RERUN_LABEL: Record<RerunEdited, string> = {
  free: 'Miễn phí',
  full_price: 'Tính như lồng mới',
};

export const EXPIRY_LABEL: Record<CreditExpiry, string> = {
  none: 'Không hết hạn',
  '12_months': 'Hết hạn sau 12 tháng',
  '6_months': 'Hết hạn sau 6 tháng',
};

/* ------------------------------------------------------------------ số */

/**
 * Số nguyên từ ô chữ: nhận "149000", "149.000", "149 000đ"; "1.5" hay "1,5" là không hợp lệ (NaN) thay vì
 * lặng lẽ thành 15.
 */
export function parseWholeNumber(raw: string): number {
  const text = raw.replace(/[\sđ]/g, '');
  if (/^\d+$/.test(text) || /^\d{1,3}(\.\d{3})+$/.test(text)) return Number(text.replace(/\./g, ''));
  return Number.NaN;
}

/** "3.000đ / credit" hoặc "Khoảng 2.800đ / credit" (làm tròn tới 100đ). */
export function perCreditLabel(priceVnd: number, credits: number): string {
  const value = priceVnd / credits;
  return Number.isInteger(value)
    ? `${formatNumber(value)}đ / credit`
    : `Khoảng ${formatNumber(Math.round(value / 100) * 100)}đ / credit`;
}

/** Credit của "thêm một bản giọng khác" theo cài đặt extra_version. */
export function extraCredits(extra: ExtraVersion, cost: number): number {
  if (extra === 'free') return 0;
  if (extra === 'half_price') return Math.ceil(cost / 2);
  return cost;
}

/** Video mẫu 5:12 tính là 6 phút (làm tròn lên theo phút). */
export const SAMPLE_MINUTES = 6;
export const SAMPLE_DURATION_LABEL = '5:12';

/* ------------------------------------------------------------------ tháng hiện tại */

export interface MonthRange {
  /** Ngày đầu tháng theo giờ Việt Nam, dạng 2026-10-01. */
  from: string;
  /** Hôm nay theo giờ Việt Nam. */
  to: string;
  /** Số tháng 1–12 để ghi "tháng 10". */
  month: number;
}

/** Khoảng from/to của "tháng này" theo giờ Asia/Ho_Chi_Minh. */
export function currentMonth(now: Date = new Date()): MonthRange {
  const today = toZonedIsoDate(now);
  return { from: `${today.slice(0, 8)}01`, to: today, month: Number(today.slice(5, 7)) };
}

/** Tháng (1–12) của một thời điểm theo giờ Việt Nam. */
export function monthOf(iso: string): number {
  return Number(toZonedIsoDate(iso).slice(5, 7));
}

/* ------------------------------------------------------------------ bảng giá */

/** Bản nháp của form Bảng giá: số để dạng chữ vì lấy từ ô nhập. */
export interface PricingDraft {
  perMinute: string;
  bonus: string;
  extra: ExtraVersion;
  rerun: RerunEdited;
  expiry: CreditExpiry;
  refundFailed: boolean;
  refundCancelled: boolean;
}

export function draftFromSettings(s: PricingSettings): PricingDraft {
  return {
    perMinute: String(s.credits_per_minute),
    bonus: String(s.signup_bonus),
    extra: s.extra_version,
    rerun: s.rerun_edited,
    expiry: s.credit_expiry,
    refundFailed: s.auto_refund_failed,
    refundCancelled: s.auto_refund_cancelled,
  };
}

export interface PricingErrors {
  perMinute: string;
  bonus: string;
}

export function pricingErrors(d: PricingDraft): PricingErrors {
  const per = parseWholeNumber(d.perMinute);
  const bonus = parseWholeNumber(d.bonus);
  return {
    perMinute: Number.isInteger(per) && per >= 1 && per <= 20 ? '' : 'Bạn nhập một số nguyên từ 1 đến 20.',
    bonus: Number.isInteger(bonus) && bonus >= 0 && bonus <= 500 ? '' : 'Bạn nhập một số nguyên từ 0 đến 500.',
  };
}

export function pricingErrorCount(e: PricingErrors): number {
  return (e.perMinute ? 1 : 0) + (e.bonus ? 1 : 0);
}

interface PricingField {
  key: keyof PricingDraft;
  label: string;
  show: (d: PricingDraft) => string;
}

function showNumber(raw: string, unit: string): string {
  const n = parseWholeNumber(raw);
  return Number.isNaN(n) ? 'chưa hợp lệ' : `${n} ${unit}`;
}

const PRICING_FIELDS: readonly PricingField[] = [
  { key: 'perMinute', label: 'Credit cho mỗi phút video', show: (d) => showNumber(d.perMinute, 'credit / phút') },
  { key: 'bonus', label: 'Tặng khi đăng ký', show: (d) => showNumber(d.bonus, 'credit') },
  { key: 'extra', label: 'Tạo thêm một bản giọng khác', show: (d) => EXTRA_LABEL[d.extra] },
  { key: 'rerun', label: 'Sửa phụ đề rồi tạo lại video', show: (d) => RERUN_LABEL[d.rerun] },
  { key: 'refundFailed', label: 'Tự hoàn khi video gặp sự cố', show: (d) => (d.refundFailed ? 'Bật' : 'Tắt') },
  { key: 'refundCancelled', label: 'Tự hoàn khi người dùng huỷ', show: (d) => (d.refundCancelled ? 'Bật' : 'Tắt') },
  { key: 'expiry', label: 'Hạn dùng credit', show: (d) => EXPIRY_LABEL[d.expiry] },
];

function normalized(d: PricingDraft, key: keyof PricingDraft): string {
  if (key === 'perMinute' || key === 'bonus') {
    const n = parseWholeNumber(d[key]);
    return Number.isNaN(n) ? d[key] : String(n);
  }
  return String(d[key]);
}

/** Các dòng "Credit cho mỗi phút video: 1 credit / phút → 2 credit / phút" giữa hai bản. */
export function pricingChanges(from: PricingDraft, to: PricingDraft): string[] {
  return PRICING_FIELDS.filter((f) => normalized(from, f.key) !== normalized(to, f.key)).map(
    (f) => `${f.label}: ${f.show(from)} → ${f.show(to)}`,
  );
}

/** Body PUT /admin/billing/settings: giữ nguyên hai trường trang không sửa (ngưỡng số dư thấp, hạn đơn). */
export function pricingBody(current: PricingSettings, d: PricingDraft): PricingSettingsBody {
  return {
    version: current.version,
    credits_per_minute: parseWholeNumber(d.perMinute),
    signup_bonus: parseWholeNumber(d.bonus),
    extra_version: d.extra,
    rerun_edited: d.rerun,
    credit_expiry: d.expiry,
    auto_refund_failed: d.refundFailed,
    auto_refund_cancelled: d.refundCancelled,
    low_balance_threshold: current.low_balance_threshold,
    order_expiry_minutes: current.order_expiry_minutes,
  };
}

export interface LabelValue {
  label: string;
  value: string;
  note?: string;
}

function holdText(refundFailed: boolean, refundCancelled: boolean): string {
  const tail =
    refundFailed && refundCancelled
      ? ', tự hoàn khi gặp sự cố hoặc bị huỷ'
      : refundFailed
        ? ', tự hoàn khi gặp sự cố'
        : refundCancelled
          ? ', tự hoàn khi bị huỷ'
          : ', không tự hoàn';
  return `Giữ tạm khi bắt đầu, trừ khi xong${tail}`;
}

/** Các dòng của bảng giá đang áp dụng (chế độ xem). */
export function pricingRows(s: PricingSettings): LabelValue[] {
  const per = s.credits_per_minute;
  const cost = SAMPLE_MINUTES * per;
  return [
    {
      label: 'Credit cho mỗi phút video',
      value: `${per} credit / phút, làm tròn lên`,
      note: `Video ${SAMPLE_DURATION_LABEL} tính là ${SAMPLE_MINUTES} phút, cần ${cost} credit.`,
    },
    {
      label: 'Tặng khi đăng ký',
      value: `${s.signup_bonus} credit`,
      note:
        s.signup_bonus > 0
          ? `Đủ lồng khoảng ${Math.floor(s.signup_bonus / per)} phút video.`
          : 'Tài khoản mới không được tặng credit.',
    },
    {
      label: 'Tạo thêm một bản giọng khác',
      value: EXTRA_LABEL[s.extra_version],
      note: `Bản thêm của video ${SAMPLE_DURATION_LABEL}: ${formatCredits(extraCredits(s.extra_version, cost), { freeWhenZero: true })}.`,
    },
    {
      label: 'Sửa phụ đề rồi tạo lại video',
      value: RERUN_LABEL[s.rerun_edited],
      note:
        s.rerun_edited === 'free'
          ? 'Chỉ những câu đã sửa được đọc lại giọng.'
          : `Video ${SAMPLE_DURATION_LABEL} tạo lại cần ${cost} credit.`,
    },
    {
      label: 'Giữ tạm và hoàn credit',
      value: holdText(s.auto_refund_failed, s.auto_refund_cancelled),
      note:
        s.auto_refund_failed && s.auto_refund_cancelled
          ? 'Người dùng không mất credit khi video gặp sự cố hoặc bị huỷ.'
          : 'Trường hợp hệ thống không tự hoàn, bạn cộng lại credit cho người dùng ở trang Người dùng.',
    },
    {
      label: 'Hạn dùng credit',
      value: EXPIRY_LABEL[s.credit_expiry],
      note:
        s.credit_expiry === 'none'
          ? 'Credit đã mua hoặc được tặng dùng được mãi.'
          : 'Tính từ ngày credit được cộng vào tài khoản.',
    },
  ];
}

/**
 * "Người dùng sẽ trả bao nhiêu" theo bản nháp; ô nào chưa hợp lệ thì lấy số đang áp dụng. Thêm dòng gói
 * `popular` (gói có nhãn hoặc gói thứ hai) nếu có.
 */
export function pricingExamples(saved: PricingSettings, d: PricingDraft, popular: AdminPack | null): LabelValue[] {
  const errors = pricingErrors(d);
  const per = errors.perMinute ? saved.credits_per_minute : parseWholeNumber(d.perMinute);
  const bonus = errors.bonus ? saved.signup_bonus : parseWholeNumber(d.bonus);
  const cost = SAMPLE_MINUTES * per;
  const credit = (n: number) => formatCredits(n, { freeWhenZero: true });
  const rows: LabelValue[] = [
    { label: `Lồng tiếng video ${SAMPLE_DURATION_LABEL}`, value: credit(cost) },
    { label: 'Thêm một bản giọng khác', value: credit(extraCredits(d.extra, cost)) },
    { label: 'Sửa phụ đề rồi tạo lại video', value: d.rerun === 'free' ? 'Miễn phí' : credit(cost) },
    { label: 'Nếu video gặp sự cố', value: d.refundFailed ? `Tự hoàn ${cost} credit` : 'Không tự hoàn' },
    { label: 'Nếu người dùng huỷ video', value: d.refundCancelled ? `Tự hoàn ${cost} credit` : 'Không tự hoàn' },
    {
      label: 'Tài khoản mới được tặng',
      value: bonus > 0 ? `${bonus} credit, khoảng ${Math.floor(bonus / per)} phút video` : 'Không tặng',
    },
  ];
  if (popular) {
    rows.push({
      label: `${popular.name} ${formatNumber(popular.credits)} credit`,
      value: `Khoảng ${formatNumber(Math.floor(popular.credits / per))} phút video`,
    });
  }
  return rows;
}

/* ------------------------------------------------------------------ gói credit */

export interface PackDraft {
  name: string;
  credits: string;
  price: string;
  badge: string;
  isActive: boolean;
}

export const BLANK_PACK: PackDraft = { name: '', credits: '', price: '', badge: '', isActive: true };

/** Nhãn trên thẻ gói tối đa 24 ký tự để hiện gọn (prototype; API cho tới 40). */
export const BADGE_MAX = 24;

export function draftFromPack(p: AdminPack): PackDraft {
  return {
    name: p.name,
    credits: String(p.credits),
    price: String(p.price_vnd),
    badge: p.badge ?? '',
    isActive: p.is_active,
  };
}

export interface PackErrors {
  name: string;
  credits: string;
  price: string;
  badge: string;
}

/** Kiểm tra form gói; `editingId` là id gói đang sửa (null khi thêm) để không tự báo trùng tên. */
export function packErrors(d: PackDraft, packs: readonly AdminPack[], editingId: string | null): PackErrors {
  const name = d.name.trim();
  const credits = parseWholeNumber(d.credits);
  const price = parseWholeNumber(d.price);
  const duplicate = packs.some(
    (p) => p.id !== editingId && p.name.trim().toLocaleLowerCase('vi') === name.toLocaleLowerCase('vi'),
  );
  return {
    name: !name
      ? 'Bạn đặt tên cho gói, ví dụ: Gói Sinh viên.'
      : name.length > 60
        ? 'Tên gói tối đa 60 ký tự.'
        : duplicate
          ? 'Đã có gói tên này, bạn chọn tên khác nhé.'
          : '',
    credits: Number.isInteger(credits) && credits >= 1 && credits <= 10000 ? '' : 'Số credit là số nguyên từ 1 đến 10.000.',
    price: Number.isInteger(price) && price >= 1000 ? '' : 'Giá bán từ 1.000đ trở lên.',
    badge: d.badge.trim().length > BADGE_MAX ? `Nhãn tối đa ${BADGE_MAX} ký tự để hiện gọn trên thẻ gói.` : '',
  };
}

export function packErrorCount(e: PackErrors): number {
  return [e.name, e.credits, e.price, e.badge].filter(Boolean).length;
}

export interface PackComparison {
  text: string;
  tone: 'neutral' | 'success' | 'warning';
  /** Nhãn gợi ý "Tiết kiệm 15%" khi gói rẻ hơn gói mốc và nhãn hiện tại khác. */
  suggestBadge: string | null;
}

/**
 * So giá mỗi credit với gói mốc (gói đầu tiên, thường là Gói Dùng thử). Gói mốc chính là gói đang sửa thì chỉ
 * nói giá mỗi credit.
 */
export function comparePack(d: PackDraft, base: AdminPack | null, editingId: string | null): PackComparison {
  const credits = parseWholeNumber(d.credits);
  const price = parseWholeNumber(d.price);
  if (!(Number.isInteger(credits) && credits >= 1 && Number.isInteger(price) && price >= 1000)) {
    return { text: 'Nhập số credit và giá bán, hệ thống tính giá mỗi credit cho bạn.', tone: 'neutral', suggestBadge: null };
  }
  const pc = perCreditLabel(price, credits);
  if (!base || base.id === editingId) {
    return { text: `${pc}. Giá mỗi credit của gói này là mốc để so sánh các gói khác.`, tone: 'neutral', suggestBadge: null };
  }
  const save = Math.round((1 - price / credits / (base.price_vnd / base.credits)) * 100);
  if (save > 0) {
    const label = `Tiết kiệm ${save}%`;
    return {
      text: `${pc}, rẻ hơn ${save}% mỗi credit so với ${base.name}.`,
      tone: 'success',
      suggestBadge: d.badge.trim() === label ? null : label,
    };
  }
  if (save < 0) {
    return {
      text: `${pc}, đắt hơn ${base.name} tính theo mỗi credit. Bạn kiểm tra lại giá nhé.`,
      tone: 'warning',
      suggestBadge: null,
    };
  }
  return { text: `${pc}, bằng giá mỗi credit của ${base.name}.`, tone: 'neutral', suggestBadge: null };
}

/** Giá trị đã kiểm của form gói (gọi sau khi packErrors không còn lỗi). */
export function packValues(d: PackDraft): { name: string; credits: number; price_vnd: number; badge: string | null; is_active: boolean } {
  const badge = d.badge.trim();
  return {
    name: d.name.trim(),
    credits: parseWholeNumber(d.credits),
    price_vnd: parseWholeNumber(d.price),
    badge: badge ? badge : null,
    is_active: d.isActive,
  };
}

/** "Người dùng thấy: 149.000đ." cho ô giá. */
export function moneyHint(raw: string): string | null {
  const n = parseWholeNumber(raw);
  return Number.isInteger(n) && n >= 1000 ? `Người dùng thấy: ${formatMoney(n)}.` : null;
}

/** Câu báo lỗi khi lưu gói (POST/PATCH /admin/billing/packs). */
export const PACK_ERRORS: Record<string, FriendlyError> = {
  PACK_NOT_FOUND: {
    title: 'Không tìm thấy gói này',
    text: 'Gói có thể vừa được sửa ở nơi khác. Bạn tải lại trang để xem danh sách mới nhất.',
  },
  VALIDATION_ERROR: {
    title: 'Thông tin gói chưa hợp lệ',
    text: 'Tên gói có thể đã trùng với một gói khác, hoặc số credit, giá bán nằm ngoài giới hạn. Bạn kiểm tra lại nhé.',
  },
};

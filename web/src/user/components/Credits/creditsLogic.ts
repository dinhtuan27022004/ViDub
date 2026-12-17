/**
 * Logic thuần của trang Credit và thanh toán (prototype Credits.dc.html): tóm tắt lịch sử, giá mỗi credit,
 * cách thanh toán, các bước nạp, mã QR minh hoạ và câu ghi chú. Không phụ thuộc React để unit test được.
 */
import type { PaymentMethod } from '@/api/billing';
import type { ApiSchemas, LedgerCategory, LedgerItem } from '@/api/types';
import { formatCredits, formatMoney, formatNumber } from '@/shared/format';

/* ------------------------------------------------------------------ tóm tắt lịch sử */

export interface LedgerSummary {
  /** Tổng nạp (tặng khi đăng ký + mua gói). */
  totalIn: number;
  signupBonus: number;
  /** Tổng đã trừ (khoản giữ đã chốt). */
  charged: number;
  chargedCount: number;
  /** Khoản đang giữ tạm, mới nhất trước. */
  heldRows: LedgerItem[];
  heldFromLedger: number;
  /** Tổng đã hoàn (dòng release). */
  refunded: number;
  refundCount: number;
  /** Tổng điều chỉnh có dấu (adjust, purchase_reversal, expire). */
  adjustments: number;
  counts: Record<LedgerCategory | 'all', number>;
}

/** Tính từ toàn bộ lịch sử (GET /credits/ledger, mọi trang). */
export function summarizeLedger(items: readonly LedgerItem[]): LedgerSummary {
  const s: LedgerSummary = {
    totalIn: 0,
    signupBonus: 0,
    charged: 0,
    chargedCount: 0,
    heldRows: [],
    heldFromLedger: 0,
    refunded: 0,
    refundCount: 0,
    adjustments: 0,
    counts: { all: items.length, topup: 0, usage: 0, refund: 0, adjustment: 0 },
  };
  for (const item of items) {
    s.counts[item.category] += 1;
    switch (item.category) {
      case 'topup':
        s.totalIn += item.amount;
        if (item.type === 'signup_bonus') s.signupBonus += item.amount;
        break;
      case 'usage':
        if (item.hold_status === 'charged') {
          s.charged += Math.abs(item.amount);
          s.chargedCount += 1;
        } else if (item.hold_status === 'held') {
          s.heldRows.push(item);
          s.heldFromLedger += Math.abs(item.amount);
        }
        break;
      case 'refund':
        s.refunded += item.amount;
        s.refundCount += 1;
        break;
      case 'adjustment':
        s.adjustments += item.amount;
        break;
    }
  }
  return s;
}

/**
 * Câu "40 đã nạp − 23 đã dùng − 5 đang giữ tạm = 12 credit bạn dùng được." Chỉ trả câu khi phép tính khớp số dư
 * (lịch sử đọc đủ); điều chỉnh khác 0 thì thêm một vế "± N điều chỉnh".
 */
export function balanceFormula(summary: LedgerSummary, balance: number, held: number): string | null {
  const total = summary.totalIn - summary.charged - held + summary.adjustments;
  if (total !== balance) return null;
  const adjust =
    summary.adjustments > 0
      ? ` + ${formatNumber(summary.adjustments)} điều chỉnh`
      : summary.adjustments < 0
        ? ` − ${formatNumber(-summary.adjustments)} điều chỉnh`
        : '';
  return `${formatNumber(summary.totalIn)} đã nạp − ${formatNumber(summary.charged)} đã dùng − ${formatNumber(held)} đang giữ tạm${adjust} = ${formatNumber(balance)} credit bạn dùng được.`;
}

/** Bộ lọc của tab Lịch sử. */
export type LedgerFilter = 'all' | 'topup' | 'usage' | 'refund';

/** Câu tóm tắt trên bảng lịch sử theo bộ lọc. */
export function ledgerNote(filter: LedgerFilter, s: LedgerSummary, balance: number, held: number): string {
  switch (filter) {
    case 'topup':
      return `${s.counts.topup} lần nạp, tổng cộng +${formatNumber(s.totalIn)} credit${
        s.signupBonus > 0 ? ` (gồm ${formatNumber(s.signupBonus)} credit tặng khi đăng ký)` : ''
      }.`;
    case 'usage':
      return `${s.counts.usage} lần sử dụng: ${formatNumber(s.charged)} credit đã trừ, ${formatNumber(held)} credit đang giữ tạm, ${formatNumber(s.refunded)} credit đã hoàn lại.`;
    case 'refund':
      return `${s.counts.refund} lần hoàn, tổng cộng +${formatNumber(s.refunded)} credit. Credit được hoàn tự động khi video gặp sự cố hoặc bị huỷ.`;
    case 'all':
      return `${s.counts.all} lần nạp, sử dụng và hoàn credit. Số dư hiện tại: ${formatNumber(balance)} credit.`;
  }
}

/* ------------------------------------------------------------------ giá và gói */

/** Số credit cho một video theo độ dài: làm tròn lên theo phút. */
export function creditsForDuration(seconds: number, creditsPerMinute: number): number {
  return Math.max(1, Math.ceil(seconds / 60 - 1e-9)) * creditsPerMinute;
}

/** "3.300đ / credit"; giá không chia hết thì "Khoảng 2.500đ / credit" (làm tròn tới 100đ). */
export function perCreditLabel(priceVnd: number, credits: number): string {
  if (credits <= 0) return '';
  if (priceVnd % credits === 0) return `${formatMoney(priceVnd / credits)} / credit`;
  return `Khoảng ${formatMoney(Math.round(priceVnd / credits / 100) * 100)} / credit`;
}

/** "Khoảng 100 phút video". */
export function packMinutesLabel(credits: number, creditsPerMinute: number): string {
  return `Khoảng ${formatNumber(Math.floor(credits / Math.max(1, creditsPerMinute)))} phút video`;
}

export const METHOD_META: Record<PaymentMethod, { label: string; desc: string }> = {
  bank_qr: { label: 'Quét mã QR ngân hàng', desc: 'Mở ứng dụng ngân hàng bất kỳ và quét mã.' },
  e_wallet: { label: 'Ví điện tử', desc: 'Thanh toán bằng ví điện tử trên điện thoại.' },
  card: { label: 'Thẻ quốc tế', desc: 'Thẻ ghi nợ hoặc thẻ tín dụng quốc tế.' },
};

export function methodLabel(method: PaymentMethod): string {
  return METHOD_META[method].label;
}

/** Câu hướng dẫn quét mã theo cách thanh toán. */
export function payHowto(
  method: PaymentMethod,
  price: string,
  transferNote: string | null,
  /** Chuyển khoản thật (SePay): ngân hàng tự báo về, không có nút "Tôi đã thanh toán". */
  auto = false,
): string[] {
  if (auto) {
    return [
      'Mở ứng dụng ngân hàng bất kỳ trên điện thoại và quét mã.',
      transferNote
        ? `Giữ nguyên số tiền ${price} và nội dung ${transferNote}, đừng sửa nội dung.`
        : `Giữ nguyên số tiền ${price}.`,
      'Xác nhận chuyển tiền. Khi ngân hàng báo tiền về, trang này tự cộng credit, thường trong vòng một phút.',
    ];
  }
  if (method === 'e_wallet') {
    return [
      'Mở ví điện tử trên điện thoại và chọn quét mã.',
      `Kiểm tra số tiền ${price} rồi xác nhận thanh toán.`,
      'Quay lại đây và bấm “Tôi đã thanh toán”.',
    ];
  }
  return [
    'Mở ứng dụng ngân hàng bất kỳ trên điện thoại và quét mã.',
    transferNote
      ? `Kiểm tra số tiền ${price} và nội dung chuyển khoản ${transferNote}.`
      : `Kiểm tra số tiền ${price}.`,
    'Xác nhận chuyển tiền rồi bấm “Tôi đã thanh toán”.',
  ];
}

/* ------------------------------------------------------------------ các bước nạp */

export type CheckoutStep = 'pick' | 'method' | 'pay' | 'checking' | 'failed' | 'done';

export const CHECKOUT_STEP_LABELS = ['Chọn gói', 'Chọn cách thanh toán', 'Thanh toán', 'Xong'] as const;

const STEP_INDEX: Record<CheckoutStep, number> = { pick: 1, method: 2, pay: 3, checking: 3, failed: 3, done: 4 };

export type StepMark = 'done' | 'current' | 'failed' | 'todo';

/** Trạng thái của 4 bước trên thanh "Các bước nạp credit". */
export function checkoutMarks(step: CheckoutStep): StepMark[] {
  const at = STEP_INDEX[step];
  return CHECKOUT_STEP_LABELS.map((_, i) => {
    const n = i + 1;
    if (step === 'failed' && n === 3) return 'failed';
    if (step === 'done' && n === 4) return 'done';
    if (n < at) return 'done';
    if (n === at) return 'current';
    return 'todo';
  });
}

export const STEP_MARK_SR: Record<StepMark, string> = {
  done: ' (đã xong)',
  current: ' (bước hiện tại)',
  failed: ' (chưa thành công)',
  todo: ' (chưa tới)',
};

export function panelTitle(step: CheckoutStep): string {
  switch (step) {
    case 'done':
      return 'Thanh toán thành công';
    case 'pay':
      return 'Thanh toán';
    case 'checking':
      return 'Đang xác nhận';
    case 'pick':
    case 'method':
    case 'failed':
      return 'Đơn nạp của bạn';
  }
}

/* ------------------------------------------------------------------ mã QR minh hoạ */

const QR_SIZE = 21;

/**
 * Lưới 21 × 21 có ba ô định vị ở góc và phần còn lại tô giả ngẫu nhiên theo nội dung (qr_payload). Đây là mã QR
 * minh hoạ của thanh toán thử, không quét được.
 */
export function illustrativeQr(payload: string): boolean[] {
  const corners: readonly (readonly [number, number])[] = [
    [0, 0],
    [0, QR_SIZE - 7],
    [QR_SIZE - 7, 0],
  ];
  const finder = (r: number, c: number): number => {
    for (const [r0, c0] of corners) {
      if (r >= r0 - 1 && r <= r0 + 7 && c >= c0 - 1 && c <= c0 + 7) {
        const rr = r - r0;
        const cc = c - c0;
        if (rr < 0 || rr > 6 || cc < 0 || cc > 6) return 0;
        return Math.max(Math.abs(rr - 3), Math.abs(cc - 3)) === 2 ? 0 : 1;
      }
    }
    return -1;
  };
  let x = 10567;
  for (const ch of payload) x = (x * 31 + ch.charCodeAt(0)) | 0;
  if (x === 0) x = 10567;
  const cells: boolean[] = [];
  for (let r = 0; r < QR_SIZE; r += 1) {
    for (let c = 0; c < QR_SIZE; c += 1) {
      let on = finder(r, c);
      if (on < 0) {
        if (r === 6 || c === 6) on = (r + c) % 2 === 0 ? 1 : 0;
        else {
          x ^= x << 13;
          x ^= x >>> 17;
          x ^= x << 5;
          on = (x >>> 0) % 100 < 48 ? 1 : 0;
        }
      }
      cells.push(on === 1);
    }
  }
  return cells;
}

export const QR_GRID_SIZE = QR_SIZE;

/* ------------------------------------------------------------------ chữ của tab Số dư */

type BillingCaps = ApiSchemas['CapabilitiesBilling'];

/** Câu về hạn dùng credit theo cài đặt giá. */
export function expiryText(billing: BillingCaps | undefined): string {
  if (billing?.credit_expiry === '12_months') return 'Credit có hạn dùng 12 tháng.';
  if (billing?.credit_expiry === '6_months') return 'Credit có hạn dùng 6 tháng.';
  return 'Credit không hết hạn.';
}

/** Mục thứ ba của "Credit hoạt động thế nào" theo cài đặt giá hiện hành. */
export function pricingRulesText(billing: BillingCaps | undefined): { title: string; text: string } {
  const rerun = billing?.rerun_edited === 'full_price' ? 'tính như lồng mới' : 'miễn phí';
  const extra =
    billing?.extra_version === 'half_price'
      ? 'tính nửa giá'
      : billing?.extra_version === 'free'
        ? 'miễn phí'
        : 'tính như lồng mới';
  const expiry = expiryText(billing);
  const noExpiry = billing?.credit_expiry === undefined || billing.credit_expiry === 'none';
  return {
    title: `Sửa phụ đề ${rerun}${noExpiry ? ', credit không hết hạn' : ''}`,
    text: `Sửa phụ đề rồi tạo lại video: ${rerun}. Tạo thêm một bản với giọng khác: ${extra}. ${expiry}`,
  };
}

/** Câu dưới số dư: phần đang giữ tạm. */
export function heldLine(held: number, heldJobs: number, expiryNote = 'Credit không hết hạn.'): string {
  if (held <= 0) return expiryNote;
  return heldJobs > 0
    ? `Đang giữ tạm ${formatNumber(held)} credit cho ${heldJobs} video chưa xong. ${expiryNote}`
    : `Đang giữ tạm ${formatNumber(held)} credit cho video chưa xong. ${expiryNote}`;
}

/** Banner "Số dư sắp hết". */
export function lowBalanceText(balance: number, minutes: number): string {
  return `Bạn còn ${formatCredits(balance)}, chỉ đủ lồng khoảng ${formatNumber(minutes)} phút video. Bạn nạp thêm để lồng video tiếp theo nhé.`;
}

/**
 * Logic thuần của trang Người dùng (prototype AdminUsers.dc.html; F61–F63): sắp xếp, câu chân bảng, kiểm tra form
 * điều chỉnh credit và lý do khoá theo hợp đồng (1 ≤ |amount| ≤ 500, lý do ít nhất 10 ký tự), số dư xem trước,
 * tóm tắt credit và chữ của từng video.
 */
import type {
  AdminJobItem,
  AdminLedgerItem,
  AdminTransactionItem,
  AdminUserDetail,
  AdminUserSort,
  AdminUserStatusFilter,
} from '@/api/admin';
import { ApiError } from '@/api/client';
import type { LedgerItem } from '@/api/types';
import { formatMoney, formatNumber, MINUS } from '@/shared/format';
import type { Tone } from '@/shared/theme/tokens';

/** Mỗi lần cộng hoặc trừ tối đa 500 credit. */
export const MAX_ADJUST = 500;
/** Lý do điều chỉnh và lý do khoá: ít nhất 10 ký tự. */
export const MIN_REASON = 10;

export const SORT_OPTIONS: readonly { value: AdminUserSort; label: string; phrase: string }[] = [
  { value: 'last_active_at', label: 'Hoạt động gần đây', phrase: 'hoạt động gần đây' },
  { value: 'created_at', label: 'Mới tham gia', phrase: 'ngày tham gia mới nhất' },
  { value: 'balance', label: 'Số dư nhiều nhất', phrase: 'số dư nhiều nhất' },
  { value: 'jobs', label: 'Nhiều video nhất', phrase: 'số video nhiều nhất' },
];

export function isSort(value: string | null): value is AdminUserSort {
  return SORT_OPTIONS.some((o) => o.value === value);
}

/** Năm tab của chi tiết người dùng (?tab= trên URL). */
export const DETAIL_TABS = [
  { value: 'so_du', label: 'Số dư' },
  { value: 'dieu_chinh', label: 'Điều chỉnh credit' },
  { value: 'lich_su', label: 'Lịch sử credit' },
  { value: 'video', label: 'Video' },
  { value: 'trang_thai', label: 'Trạng thái tài khoản' },
] as const;
export type DetailTab = (typeof DETAIL_TABS)[number]['value'];

export function isDetailTab(value: string | null): value is DetailTab {
  return DETAIL_TABS.some((t) => t.value === value);
}

export type StatusFilter = AdminUserStatusFilter | 'all';

export function isStatusFilter(value: string | null): value is StatusFilter {
  return value === 'all' || value === 'active' || value === 'locked';
}

export const USER_STATUS_META: Record<AdminUserStatusFilter, { label: string; tone: Tone }> = {
  active: { label: 'Hoạt động', tone: 'success' },
  locked: { label: 'Đã khoá', tone: 'danger' },
};

/** Câu dưới bảng người dùng. */
export function listFoot(args: {
  query: string;
  shown: number;
  total: number;
  filter: StatusFilter;
  sort: AdminUserSort;
}): string {
  const phrase = SORT_OPTIONS.find((o) => o.value === args.sort)?.phrase ?? '';
  if (args.query) {
    return args.total
      ? `Tìm thấy ${formatNumber(args.total)} người khớp với “${args.query}”, sắp xếp theo ${phrase}.`
      : '';
  }
  const word =
    args.filter === 'active' ? 'tài khoản đang hoạt động' : args.filter === 'locked' ? 'tài khoản đã khoá' : 'người dùng';
  return `Đang hiện ${formatNumber(args.shown)} trong ${formatNumber(args.total)} ${word}, sắp xếp theo ${phrase}. Gõ tên hoặc email để tìm người khác.`;
}

/** Khung trống khi danh sách không có ai. */
export function noResult(query: string, filter: StatusFilter): { title: string; text: string; button: string } {
  const filtering = filter !== 'all';
  if (query) {
    return {
      title: `Không tìm thấy ai khớp với “${query}”`,
      text:
        'Bạn thử gõ một phần tên hoặc email.' +
        (filtering ? ` Bộ lọc “${USER_STATUS_META[filter].label}” cũng có thể đang ẩn người bạn tìm.` : ''),
      button: filtering ? 'Xoá tìm kiếm và bộ lọc' : 'Xoá tìm kiếm',
    };
  }
  return {
    title: 'Không có tài khoản nào trong mục này',
    text: 'Bạn chọn “Tất cả” để xem lại toàn bộ danh sách.',
    button: 'Xem tất cả người dùng',
  };
}

/* ------------------------------------------------------------------ điều chỉnh credit */

export type AdjustOp = 'add' | 'subtract';

export interface AdjustCheck {
  /** Số credit (dương) đọc được, NaN khi ô trống hoặc sai. */
  amount: number;
  amountError: string;
  reasonError: string;
  ok: boolean;
}

/** Đọc số nguyên dương từ ô nhập ("5", " 12 "); còn lại là NaN. */
export function parseAmount(raw: string): number {
  const text = raw.trim();
  return /^\d+$/.test(text) ? Number.parseInt(text, 10) : Number.NaN;
}

export function checkAdjust(op: AdjustOp, rawAmount: string, reason: string, balance: number): AdjustCheck {
  const amount = parseAmount(rawAmount);
  let amountError = '';
  if (!rawAmount.trim()) amountError = 'Nhập số credit cần cộng hoặc trừ.';
  else if (Number.isNaN(amount) || amount <= 0) amountError = 'Số credit là số nguyên lớn hơn 0.';
  else if (amount > MAX_ADJUST) amountError = `Mỗi lần chỉ điều chỉnh tối đa ${MAX_ADJUST} credit.`;
  else if (op === 'subtract' && amount > balance) amountError = subtractLimitMessage(balance);
  const length = Array.from(reason.trim()).length;
  const reasonError =
    length === 0
      ? 'Ghi lý do để người dùng và cả nhóm hiểu vì sao số dư thay đổi.'
      : length < MIN_REASON
        ? `Lý do hơi ngắn, bạn ghi rõ hơn một chút (ít nhất ${MIN_REASON} ký tự).`
        : '';
  return { amount, amountError, reasonError, ok: !amountError && !reasonError };
}

export function subtractLimitMessage(balance: number): string {
  return balance > 0
    ? `Chỉ trừ được tối đa ${formatNumber(balance)} credit, bằng số dư hiện có.`
    : 'Số dư đang là 0 credit nên chưa trừ được.';
}

/** Gợi ý dưới ô số credit khi chưa có lỗi. */
export function amountHint(op: AdjustOp, balance: number): string {
  if (op === 'subtract') {
    return balance > 0
      ? `Trừ tối đa ${formatNumber(Math.min(balance, MAX_ADJUST))} credit, không quá số dư hiện có.`
      : 'Số dư đang là 0 credit nên chưa trừ được.';
  }
  return `Tối đa ${MAX_ADJUST} credit mỗi lần. 1 credit lồng được 1 phút video.`;
}

/** "12 → 17 credit" hoặc "12 credit, chưa đổi". */
export function adjustPreview(op: AdjustOp, check: AdjustCheck, balance: number): { text: string; changed: boolean } {
  if (check.amountError || Number.isNaN(check.amount)) {
    return { text: `${formatNumber(balance)} credit, chưa đổi`, changed: false };
  }
  const after = balance + (op === 'subtract' ? -check.amount : check.amount);
  return { text: `${formatNumber(balance)} → ${formatNumber(after)} credit`, changed: true };
}

export function confirmTitle(op: AdjustOp, amount: number, name: string): string {
  return op === 'subtract'
    ? `Trừ ${formatNumber(amount)} credit của ${name}?`
    : `Cộng ${formatNumber(amount)} credit cho ${name}?`;
}

export function confirmText(balance: number, after: number): string {
  return `Số dư sẽ đổi từ ${formatNumber(balance)} thành ${formatNumber(after)} credit. Thay đổi này hiện ngay trong lịch sử credit của người dùng.`;
}

export function doneText(amount: number, name: string, balance: number): string {
  return amount < 0
    ? `Đã trừ ${formatNumber(-amount)} credit của ${name}. Số dư mới: ${formatNumber(balance)} credit.`
    : `Đã cộng ${formatNumber(amount)} credit cho ${name}. Số dư mới: ${formatNumber(balance)} credit.`;
}

/** Lỗi của POST /admin/users/{id}/credits đổi thành lỗi của ô hoặc câu chung. */
export function readAdjustError(error: unknown, balance: number): { amountError?: string; reasonError?: string; notice?: string } {
  if (!(error instanceof ApiError)) return { notice: 'Chưa lưu được điều chỉnh. Bạn thử lại nhé.' };
  switch (error.code) {
    case 'ADJUSTMENT_EXCEEDS_BALANCE': {
      const available = typeof error.details.balance === 'number' ? error.details.balance : balance;
      return { amountError: subtractLimitMessage(available) };
    }
    case 'VALIDATION_ERROR': {
      const fields = [error.field, ...error.fields.map((f) => f.field)];
      if (fields.some((f) => f?.endsWith('reason'))) {
        return { reasonError: `Lý do hơi ngắn, bạn ghi rõ hơn một chút (ít nhất ${MIN_REASON} ký tự).` };
      }
      if (fields.some((f) => f?.endsWith('amount'))) {
        return { amountError: `Số credit từ 1 đến ${MAX_ADJUST} mỗi lần.` };
      }
      return { notice: 'Thông tin điều chỉnh chưa hợp lệ. Bạn kiểm tra lại rồi thử lần nữa.' };
    }
    case 'FORBIDDEN':
      return { notice: 'Tài khoản này không điều chỉnh credit được (tài khoản quản trị hoặc tài khoản hệ thống).' };
    case 'USER_NOT_FOUND':
      return { notice: 'Không tìm thấy tài khoản này nữa. Bạn quay lại danh sách nhé.' };
    case 'IDEMPOTENCY_KEY_MISMATCH':
      return { notice: 'Lần lưu trước chưa xong. Bạn bấm “Sửa lại” rồi xem lại trước khi lưu lần nữa.' };
    default:
      return {
        notice:
          error.status === 0
            ? 'Mất kết nối khi đang lưu. Bạn bấm “Lưu điều chỉnh” lần nữa, credit không bị cộng hai lần.'
            : 'Chưa lưu được điều chỉnh. Bạn thử lại sau ít phút nhé.',
      };
  }
}

/** Lý do khoá: bắt buộc, ít nhất 10 ký tự. */
export function lockReasonError(reason: string): string {
  const length = Array.from(reason.trim()).length;
  if (length === 0) return 'Ghi lý do khoá để cả nhóm biết vì sao.';
  if (length < MIN_REASON) return `Lý do hơi ngắn, bạn ghi rõ hơn một chút (ít nhất ${MIN_REASON} ký tự).`;
  return '';
}

/* ------------------------------------------------------------------ số dư */

export interface CreditFact {
  label: string;
  value: string;
  note: string;
}

/** Bốn (hoặc năm) ô tóm tắt credit: bonus + purchased + adjusted − charged − held = balance. */
export function creditFacts(
  detail: AdminUserDetail,
  payments: { revenue: number; succeeded: number; refunded: number } | null,
): CreditFact[] {
  const c = detail.credits;
  const receivedParts = [`${formatNumber(c.bonus)} tặng khi đăng ký`];
  if (c.purchased) receivedParts.push(`${formatNumber(c.purchased)} mua`);
  const facts: CreditFact[] = [
    { label: 'Đã nhận', value: `${formatNumber(c.bonus + c.purchased)} credit`, note: receivedParts.join(', ') },
    { label: 'Đã dùng', value: `${formatNumber(c.charged)} credit`, note: 'Trừ cho video đã lồng xong' },
    {
      label: 'Đang giữ tạm',
      value: `${formatNumber(c.held)} credit`,
      note: c.held > 0 ? 'Trừ khi video lồng xong' : 'Không có video đang chờ',
    },
  ];
  if (payments) {
    const note =
      payments.succeeded > 0
        ? `${formatNumber(payments.succeeded)} giao dịch thành công`
        : payments.refunded > 0
          ? `${formatNumber(payments.refunded)} giao dịch đã hoàn tiền`
          : 'Chưa có giao dịch thành công';
    facts.push({ label: 'Đã thanh toán', value: formatMoney(payments.revenue), note });
  }
  if (c.adjusted !== 0) {
    facts.push({
      label: 'Quản trị viên điều chỉnh',
      value: `${c.adjusted > 0 ? '+' : MINUS}${formatNumber(Math.abs(c.adjusted))} credit`,
      note: 'Cộng trừ kèm lý do, có trong lịch sử credit',
    });
  }
  return facts;
}

export function heldNote(detail: AdminUserDetail): string {
  const held = detail.credits.held;
  if (held <= 0) return 'Không có credit đang giữ tạm.';
  const jobs = detail.jobs.in_progress;
  return jobs > 0
    ? `Đang giữ tạm ${formatNumber(held)} credit cho ${jobs} video chưa xong.`
    : `Đang giữ tạm ${formatNumber(held)} credit.`;
}

export const PAYMENT_METHOD_LABEL: Record<AdminTransactionItem['method'], string> = {
  bank_qr: 'Quét mã QR ngân hàng',
  e_wallet: 'Ví điện tử',
  card: 'Thẻ quốc tế',
};

/* ------------------------------------------------------------------ lịch sử và video */

/** Lịch sử credit viết cho chủ tài khoản ("bạn"); ở khu quản trị gọi là "người dùng". */
export function adminVoice(text: string): string {
  return text
    .replace(/Bạn đã huỷ video/g, 'Người dùng đã huỷ video')
    .replace(/chờ bạn duyệt/g, 'chờ người dùng duyệt');
}

/** Dòng của GET /admin/users/{id}/ledger đổi sang dạng bảng dùng chung (trường tuỳ chọn thành null). */
export function toAdminLedger(items: readonly AdminLedgerItem[]): LedgerItem[] {
  return items.map((item) => ({
    id: item.id,
    category: item.category,
    type: item.type,
    amount: item.amount,
    balance_after: item.balance_after,
    hold_status: item.hold_status ?? null,
    description: adminVoice(item.description),
    job: item.job ?? null,
    order_id: item.order_id ?? null,
    reason: item.reason ?? null,
    actor: item.actor ?? null,
    created_at: item.created_at,
  }));
}

/** Credit của một video ở danh sách chỉ đọc. */
export function jobCreditText(job: Pick<AdminJobItem, 'billing' | 'credits_spent' | 'status'>): string {
  const billing = job.billing;
  if (!billing || billing.kind === 'exempt' || billing.status === 'exempt') return 'Miễn phí';
  if (billing.status === 'held') return `Đang giữ tạm ${formatNumber(billing.credits)} credit`;
  if (billing.status === 'released') return `Đã hoàn ${formatNumber(billing.credits)} credit`;
  if (job.credits_spent > 0) return `${formatNumber(job.credits_spent)} credit`;
  return 'Miễn phí';
}

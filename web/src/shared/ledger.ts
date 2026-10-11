/**
 * Nhãn của lịch sử credit theo prototype (Credits.dc.html, AdminUsers.dc.html): loại dòng theo category của
 * GET /credits/ledger và nhãn trạng thái của khoản giữ.
 */
import type { LedgerCategory, LedgerItem } from '@/api/types';

import type { Tone } from './theme/tokens';

/** Loại dòng: Nạp, Sử dụng, Hoàn, Điều chỉnh (chỉ khu quản trị thấy dòng điều chỉnh có người điều chỉnh). */
export const LEDGER_CATEGORY_META: Record<LedgerCategory, { label: string; tone: Tone }> = {
  topup: { label: 'Nạp', tone: 'success' },
  usage: { label: 'Sử dụng', tone: 'neutral' },
  refund: { label: 'Hoàn', tone: 'info' },
  adjustment: { label: 'Điều chỉnh', tone: 'violet' },
};

/** Bộ lọc của bảng lịch sử: mục "Tất cả" không gửi category. */
export const LEDGER_FILTERS: readonly { key: LedgerCategory | 'all'; label: string }[] = [
  { key: 'all', label: 'Tất cả' },
  { key: 'topup', label: 'Nạp' },
  { key: 'usage', label: 'Sử dụng' },
  { key: 'refund', label: 'Hoàn' },
];

/** Nhãn trạng thái kèm một dòng Sử dụng: đang giữ tạm hoặc đã được hoàn lại; null với dòng khác. */
export function ledgerHoldLabel(item: LedgerItem): { label: string; tone: Tone } | null {
  if (item.category !== 'usage') return null;
  if (item.hold_status === 'held') return { label: 'Đang giữ tạm', tone: 'warning' };
  if (item.hold_status === 'released') return { label: 'Đã hoàn lại', tone: 'info' };
  return null;
}

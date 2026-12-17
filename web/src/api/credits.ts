/**
 * Credit của người dùng (GET /credits/balance, /credits/ledger). Chip số dư và một trang lịch sử
 * dùng `balanceQuery`, `ledgerQuery` trong queries.ts; file này thêm bản tóm tắt cần toàn bộ lịch sử (tab Số dư
 * của trang Credit).
 */
import { queryOptions } from '@tanstack/react-query';

import { api } from './client';
import { qk } from './queryKeys';
import type { LedgerItem, LedgerPage } from './types';

/** page_size tối đa của GET /credits/ledger. */
export const LEDGER_MAX_PAGE_SIZE = 100;

/** Trần số dòng đọc cho bản tóm tắt (một tài khoản thường chỉ vài chục dòng). */
export const LEDGER_SUMMARY_MAX_ROWS = 2000;

export interface FullLedger {
  items: LedgerItem[];
  total: number;
  /** false khi lịch sử dài hơn trần {@link LEDGER_SUMMARY_MAX_ROWS} và chỉ đọc được phần mới nhất. */
  complete: boolean;
}

/** Đọc toàn bộ lịch sử (mới nhất trước) theo từng trang 100 dòng. */
export async function fetchFullLedger(signal?: AbortSignal): Promise<FullLedger> {
  const items: LedgerItem[] = [];
  let total = 0;
  for (let page = 1; items.length < LEDGER_SUMMARY_MAX_ROWS; page += 1) {
    const res = await api.get<LedgerPage>('/credits/ledger', {
      signal,
      query: { page, page_size: LEDGER_MAX_PAGE_SIZE },
    });
    total = res.total;
    items.push(...res.items);
    if (res.items.length < LEDGER_MAX_PAGE_SIZE || items.length >= total) break;
  }
  return { items, total, complete: items.length >= total };
}

/** Toàn bộ lịch sử, khoá nằm dưới qk.credits.ledgers() nên sự kiện credit.updated làm mới luôn. */
export const fullLedgerQuery = () =>
  queryOptions({
    queryKey: [...qk.credits.ledgers(), 'all'] as const,
    queryFn: ({ signal }) => fetchFullLedger(signal),
  });


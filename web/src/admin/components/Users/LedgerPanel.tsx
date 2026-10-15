import { SegmentedControl } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';

import { adminUserLedgerQuery, type AdminUserDetail } from '@/api/admin';
import type { LedgerCategory } from '@/api/types';
import { CreditLedgerTable } from '@/shared/components/CreditLedgerTable';
import { ErrorState } from '@/shared/components/ErrorState';
import { Pager } from '@/shared/components/Pager';
import { formatNumber } from '@/shared/format';
import { LEDGER_CATEGORY_META } from '@/shared/ledger';

import { kit } from '../Dashboard/kitStyle';
import { TechDetails } from '../TechDetails';

import classes from './Users.module.css';
import { toAdminLedger } from './usersModel';

const LEDGER_PAGE_SIZE = 10;

type LedgerFilter = LedgerCategory | 'all';

const FILTERS: readonly { value: LedgerFilter; label: string }[] = [
  { value: 'all', label: 'Tất cả' },
  { value: 'topup', label: LEDGER_CATEGORY_META.topup.label },
  { value: 'usage', label: LEDGER_CATEGORY_META.usage.label },
  { value: 'refund', label: LEDGER_CATEGORY_META.refund.label },
  { value: 'adjustment', label: LEDGER_CATEGORY_META.adjustment.label },
];

/**
 * Tab "Lịch sử credit" (F61): bảng dùng chung với trang Credit (CreditLedgerTable audience="admin"), lọc theo
 * loại, mới nhất ở trên; dòng điều chỉnh ghi lý do và tên quản trị viên (GET /admin/users/{id}/ledger).
 */
export function LedgerPanel({ detail }: { detail: AdminUserDetail }) {
  const [filter, setFilter] = useState<LedgerFilter>('all');
  const [page, setPage] = useState(1);
  const name = detail.user.display_name;
  const ledger = useQuery(
    adminUserLedgerQuery(detail.user.id, {
      category: filter === 'all' ? undefined : filter,
      page,
      page_size: LEDGER_PAGE_SIZE,
    }),
  );
  const data = ledger.data;
  const pageCount = data ? Math.max(1, Math.ceil(data.total / LEDGER_PAGE_SIZE)) : 1;
  const from = data ? (data.page - 1) * LEDGER_PAGE_SIZE + 1 : 0;
  const to = data ? from + data.items.length - 1 : 0;
  const label = FILTERS.find((f) => f.value === filter)?.label.toLowerCase() ?? '';
  const summary = data
    ? data.total === 0
      ? ''
      : pageCount > 1
        ? `Mới nhất ở trên. Dòng ${formatNumber(from)} đến ${formatNumber(to)} trong ${formatNumber(data.total)} dòng.`
        : `Mới nhất ở trên. Đang hiện ${formatNumber(data.items.length)} trong ${formatNumber(data.total)} dòng.`
    : '';
  const c = detail.credits;

  return (
    <section aria-labelledby="ledger-title" className={`${kit.card} ${kit.pad} vd-fade-up`}>
      <div className={kit.headRow}>
        <h3 id="ledger-title" className={kit.title}>
          Lịch sử credit
        </h3>
        <div className={classes.segScroll}>
          <SegmentedControl
            aria-label="Lọc lịch sử credit"
            value={filter}
            onChange={(value) => {
              setFilter(value as LedgerFilter);
              setPage(1);
            }}
            data={FILTERS.map((f) => ({ value: f.value, label: f.label }))}
          />
        </div>
      </div>
      {ledger.isError && !data ? (
        <ErrorState variant="inline" error={ledger.error} onRetry={() => void ledger.refetch()} />
      ) : (
        <CreditLedgerTable
          audience="admin"
          label={`Lịch sử credit của ${name}`}
          items={data ? toAdminLedger(data.items) : []}
          loading={ledger.isFetching}
          emptyText={
            filter === 'all'
              ? 'Chưa có dòng nào trong lịch sử credit.'
              : `Chưa có lần ${label} credit nào. Bạn chọn “Tất cả” để xem toàn bộ.`
          }
        />
      )}
      {data && data.total > 0 ? (
        <div className={classes.pagerWrap} data-align="split">
          <Pager
            page={page}
            pageCount={pageCount}
            onChange={setPage}
            label="Trang lịch sử credit"
            summary={summary}
            hideWhenSingle={false}
            disabled={ledger.isFetching}
          />
        </div>
      ) : null}
      <TechDetails
        lines={[
          `credit_ledger · user_id ${detail.user.id} · ${data ? `${data.total} dòng` : '…'}${filter === 'all' ? '' : ` · category ${filter}`}`,
          `balance ${c.balance} · held ${c.held} · bonus ${c.bonus} · purchased ${c.purchased} · adjusted ${c.adjusted} · charged ${c.charged}`,
        ]}
      />
    </section>
  );
}

import { SegmentedControl } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';

import { ledgerQuery } from '@/api/queries';
import type { LedgerItem } from '@/api/types';
import { CreditLedgerTable } from '@/shared/components/CreditLedgerTable';
import { ErrorState } from '@/shared/components/ErrorState';
import { Notice } from '@/shared/components/Notice';
import { Pager } from '@/shared/components/Pager';
import { LEDGER_FILTERS } from '@/shared/ledger';

import classes from './Credits.module.css';
import { ledgerNote, type LedgerFilter, type LedgerSummary } from './creditsLogic';
import type { InvoiceDownloadState } from './useInvoiceDownload';

/** Số dòng mỗi trang của bảng lịch sử. */
const HISTORY_PAGE_SIZE = 10;

export interface HistoryTabProps {
  summary: LedgerSummary | null;
  balance: number;
  held: number;
  /** Dòng nạp vừa thêm trên trang (nhãn "Vừa nạp"). */
  freshIds: ReadonlySet<string>;
  invoice: InvoiceDownloadState;
}

/** Dòng phụ của một dòng lịch sử: lý do điều chỉnh, hoặc "Bản 2" khi là bản giọng thêm của cùng video. */
function noteFor(item: LedgerItem): string | null {
  if (item.reason) return `Lý do: ${item.reason}`;
  if (item.category === 'usage' && item.job && item.job.run_no > 1) return `Bản ${item.job.run_no}`;
  return null;
}

/** Tab "Lịch sử": lọc Tất cả, Nạp, Sử dụng, Hoàn; bảng dùng chung CreditLedgerTable có nút Tải hoá đơn. */
export function HistoryTab({ summary, balance, held, freshIds, invoice }: HistoryTabProps) {
  const [filter, setFilter] = useState<LedgerFilter>('all');
  const [page, setPage] = useState(1);
  const ledger = useQuery(
    ledgerQuery({ category: filter === 'all' ? undefined : filter, page, page_size: HISTORY_PAGE_SIZE }),
  );
  const total = ledger.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / HISTORY_PAGE_SIZE));
  const from = (page - 1) * HISTORY_PAGE_SIZE;
  const dlMsg = invoice.message?.where === 'ledger' ? invoice.message : null;

  return (
    <section aria-labelledby="ledger-title" className={classes.card}>
      <div className={classes.historyHead}>
        <div className={classes.historyTitleWrap}>
          <h2 id="ledger-title" className={classes.cardTitle}>
            Lịch sử credit
          </h2>
        </div>
        <SegmentedControl
          aria-label="Lọc lịch sử credit"
          value={filter}
          onChange={(value) => {
            setFilter(value as LedgerFilter);
            setPage(1);
          }}
          data={LEDGER_FILTERS.map((f) => ({
            value: f.key,
            label: (
              <span>
                {f.label}
                {summary ? <span className={classes.segCount}>{summary.counts[f.key]}</span> : null}
              </span>
            ),
          }))}
        />
      </div>

      {summary ? (
        <p aria-live="polite" className={classes.ledgerNote}>
          {ledgerNote(filter, summary, balance, held)}
        </p>
      ) : null}

      {dlMsg ? (
        <Notice tone={dlMsg.ok ? 'success' : 'danger'} role={dlMsg.ok ? 'status' : 'alert'} className={classes.banner}>
          {dlMsg.text}
        </Notice>
      ) : null}

      {ledger.isError && !ledger.data ? (
        <ErrorState error={ledger.error} onRetry={() => void ledger.refetch()} />
      ) : (
        <CreditLedgerTable
          items={ledger.data?.items ?? []}
          loading={ledger.isPending || ledger.isPlaceholderData}
          audience="user"
          freshIds={freshIds}
          renderNote={noteFor}
          onDownloadInvoice={(item) => {
            if (item.order_id) void invoice.download(item.order_id, 'ledger');
          }}
          emptyText={filter === 'all' ? 'Chưa có giao dịch nào.' : 'Không có dòng nào khớp bộ lọc này.'}
        />
      )}

      <div className={classes.pager}>
        <Pager
          page={page}
          pageCount={pageCount}
          onChange={setPage}
          label="Trang lịch sử credit"
          disabled={ledger.isFetching}
          summary={total > 0 ? `Dòng ${from + 1} đến ${Math.min(from + HISTORY_PAGE_SIZE, total)} trong ${total} dòng` : undefined}
        />
      </div>
    </section>
  );
}

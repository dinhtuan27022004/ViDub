import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';

import { ledgerQuery } from '@/api/queries';
import type { LedgerItem } from '@/api/types';
import { CreditLedgerTable } from '@/shared/components/CreditLedgerTable';
import { IconInfo } from '@/shared/components/icons';
import { Pager } from '@/shared/components/Pager';
import { LEDGER_FILTERS } from '@/shared/ledger';

import classes from './Credits.module.css';
import { ledgerNote, type LedgerFilter, type LedgerSummary } from './creditsLogic';
import { Banner, LoadError } from './CreditsUi';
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

/** Tab "Lịch sử": lọc Tất cả, Nạp, Sử dụng, Hoàn (thanh trượt); bảng dùng chung CreditLedgerTable có nút Tải hoá đơn. */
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
  const filterIndex = Math.max(
    0,
    LEDGER_FILTERS.findIndex((f) => f.key === filter),
  );

  return (
    <section
      aria-labelledby="ledger-title"
      className={`${classes.card} ${classes.sectionCard} ${classes.historyCard} ${classes.fadeUp}`}
      style={{ animationDelay: 'calc(var(--vd-motion-k) * 120ms)' }}
    >
      <div className={classes.sectionHead}>
        <h2 id="ledger-title" className={classes.sectionTitle}>
          Lịch sử credit
        </h2>
        <div role="group" aria-label="Lọc lịch sử credit" className={`${classes.tabs} ${classes.seg}`}>
          <span
            aria-hidden="true"
            className={classes.indicator}
            style={{
              width: `calc((100% - 10px) / ${LEDGER_FILTERS.length})`,
              transform: `translateX(${filterIndex * 100}%)`,
            }}
          />
          {LEDGER_FILTERS.map((f) => (
            <button
              key={f.key}
              type="button"
              className={classes.tabBtn}
              aria-pressed={f.key === filter}
              onClick={() => {
                if (f.key === filter) return;
                setFilter(f.key as LedgerFilter);
                setPage(1);
              }}
            >
              {f.label}
              {summary ? <span className={classes.cnt}>{summary.counts[f.key]}</span> : null}
            </button>
          ))}
        </div>
      </div>

      {summary ? (
        <p aria-live="polite" className={classes.ledgerNote}>
          {ledgerNote(filter, summary, balance, held)}
        </p>
      ) : null}

      {dlMsg ? (
        <Banner
          tone={dlMsg.ok ? 'success' : 'danger'}
          role={dlMsg.ok ? 'status' : 'alert'}
          icon={<IconInfo size={22} strokeWidth={2.2} />}
        >
          {dlMsg.text}
        </Banner>
      ) : null}

      {ledger.isError && !ledger.data ? (
        <LoadError error={ledger.error} onRetry={() => void ledger.refetch()} />
      ) : (
        <CreditLedgerTable
          items={ledger.data?.items ?? []}
          loading={ledger.isPending || ledger.isPlaceholderData}
          audience="user"
          freshIds={freshIds}
          renderNote={noteFor}
          busyInvoiceOrderId={invoice.busyOrderId}
          onDownloadInvoice={(item) => {
            if (item.order_id) void invoice.download(item.order_id, 'ledger');
          }}
          emptyText={filter === 'all' ? 'Chưa có giao dịch nào.' : 'Không có dòng nào khớp bộ lọc này.'}
        />
      )}

      {ledger.isError && !ledger.data ? null : (
        <Pager
          page={page}
          pageCount={pageCount}
          onChange={setPage}
          label="Trang lịch sử credit"
          disabled={ledger.isFetching}
          summary={
            total > 0 ? `Dòng ${from + 1} đến ${Math.min(from + HISTORY_PAGE_SIZE, total)} trong ${total} dòng` : undefined
          }
        />
      )}
    </section>
  );
}

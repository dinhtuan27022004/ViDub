import { Button, Select, TextInput } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';

import {
  downloadTransactionsCsv,
  transactionsQuery,
  type AdminPack,
  type OrderStatus,
  type PaymentMethod,
  type TransactionFilters,
  type TransactionItem,
} from '@/api/adminBilling';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconClose, IconDownload, IconSearch } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { Pager } from '@/shared/components/Pager';
import { friendlyError } from '@/shared/errors';
import { formatDayTime, formatMoney, formatNumber, initials } from '@/shared/format';

import classes from './Billing.module.css';
import { METHOD_LABEL, ORDER_STATUS_LABEL, ORDER_STATUS_TONE, STATUS_FILTERS, type MonthRange } from './billingModel';
import { saveFile } from './saveFile';
import { TransactionDetail } from './TransactionDetail';

/** Số dòng mỗi trang của bảng giao dịch. */
export const TX_PAGE_SIZE = 10;

type StatusFilter = 'all' | OrderStatus;
type MethodFilter = 'all' | PaymentMethod;

const METHOD_OPTIONS = [
  { value: 'all', label: 'Mọi cách thanh toán' },
  ...(Object.keys(METHOD_LABEL) as PaymentMethod[]).map((m) => ({ value: m, label: METHOD_LABEL[m] })),
];

interface ExportMessage {
  tone: 'success' | 'warning' | 'danger';
  text: string;
}

export interface TransactionsPanelProps {
  month: MonthRange;
  packs: readonly AdminPack[];
  simulated: boolean;
}

/** Tab Giao dịch: lọc theo trạng thái, cách thanh toán, gói, tìm kiếm; xuất CSV; xem chi tiết và hoàn tiền. */
export function TransactionsPanel({ month, packs, simulated }: TransactionsPanelProps) {
  const [status, setStatus] = useState<StatusFilter>('all');
  const [method, setMethod] = useState<MethodFilter>('all');
  const [packId, setPackId] = useState<string>('all');
  const [search, setSearch] = useState('');
  const [debouncedSearch] = useDebouncedValue(search.trim(), 300);
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<TransactionItem | null>(null);
  const [exportMsg, setExportMsg] = useState<ExportMessage | null>(null);
  const [exporting, setExporting] = useState(false);

  const filters: TransactionFilters = {
    method: method === 'all' ? undefined : method,
    pack_id: packId === 'all' ? undefined : packId,
    q: debouncedSearch || undefined,
  };
  const listParams: TransactionFilters = {
    ...filters,
    status: status === 'all' ? undefined : status,
    page,
    page_size: TX_PAGE_SIZE,
  };
  const list = useQuery(transactionsQuery(listParams));

  const hasFilter = status !== 'all' || method !== 'all' || packId !== 'all' || search.trim() !== '';
  const resetPage = () => {
    setPage(1);
    setExportMsg(null);
  };
  const clearFilters = () => {
    setStatus('all');
    setMethod('all');
    setPackId('all');
    setSearch('');
    resetPage();
  };

  if (selected) {
    return (
      <TransactionDetail
        transaction={selected}
        packs={packs}
        month={month}
        simulated={simulated}
        onBack={() => setSelected(null)}
        onChange={setSelected}
      />
    );
  }

  const exportCsv = async () => {
    const total = list.data?.total ?? 0;
    if (total === 0) {
      setExportMsg({ tone: 'warning', text: 'Không có giao dịch nào để xuất. Bạn thử bỏ bớt bộ lọc.' });
      return;
    }
    setExporting(true);
    try {
      saveFile(await downloadTransactionsCsv(listParams));
      setExportMsg({
        tone: 'success',
        text: `Đã tạo file CSV gồm ${formatNumber(total)} giao dịch đang hiện trong bảng. Bạn mở file bằng phần mềm bảng tính bất kỳ.`,
      });
    } catch (error) {
      const f = friendlyError(error);
      setExportMsg({ tone: 'danger', text: `Chưa tạo được file CSV. ${f.text}` });
    } finally {
      setExporting(false);
    }
  };

  const summary = list.data?.summary;
  const countOf = (key: StatusFilter): number | null => {
    if (!summary) return null;
    return key === 'all' ? summary.total : summary[key];
  };
  const packOptions = [{ value: 'all', label: 'Mọi gói' }, ...packs.map((p) => ({ value: p.id, label: p.name }))];
  const rows = list.data?.items ?? [];
  const pageCount = list.data ? Math.max(1, Math.ceil(list.data.total / TX_PAGE_SIZE)) : 1;
  const first = (page - 1) * TX_PAGE_SIZE + 1;
  const range = pageCount > 1 && rows.length ? ` (dòng ${first} đến ${first + rows.length - 1})` : '';
  const foot = list.data
    ? `Đang hiện ${formatNumber(list.data.total)} giao dịch${hasFilter ? ' khớp bộ lọc' : ''}${range}. Bấm “Xem” để xem chi tiết hoặc hoàn tiền.`
    : '';

  return (
    <section aria-labelledby="tx-title" className={classes.card}>
      <div className={classes.cardHead}>
        <h2 id="tx-title" className={classes.h2}>
          Giao dịch
        </h2>
        <Button
          variant="default"
          size="sm"
          leftSection={<IconDownload size={16} />}
          loading={exporting}
          onClick={() => void exportCsv()}
        >
          Xuất file CSV
        </Button>
      </div>
      {exportMsg ? (
        <Notice
          tone={exportMsg.tone}
          className={classes.noticeGap}
          actions={
            <button type="button" aria-label="Đóng thông báo" className={classes.iconButton} onClick={() => setExportMsg(null)}>
              <IconClose size={16} />
            </button>
          }
        >
          {exportMsg.text}
        </Notice>
      ) : null}

      <div className={classes.filters}>
        <div role="group" aria-label="Lọc theo trạng thái" className={classes.segments}>
          {STATUS_FILTERS.map((key) => {
            const count = countOf(key);
            return (
              <button
                key={key}
                type="button"
                className={classes.segment}
                aria-pressed={status === key}
                onClick={() => {
                  setStatus(key);
                  resetPage();
                }}
              >
                {key === 'all' ? 'Tất cả' : ORDER_STATUS_LABEL[key]}
                {count === null ? null : <span className={classes.segmentCount}>{formatNumber(count)}</span>}
              </button>
            );
          })}
        </div>
        <div className={classes.filterRow}>
          <TextInput
            className={classes.filterSearch}
            label="Tìm giao dịch"
            placeholder="Tên người dùng, email hoặc mã giao dịch"
            leftSection={<IconSearch size={16} />}
            value={search}
            onChange={(e) => {
              setSearch(e.currentTarget.value);
              resetPage();
            }}
          />
          <Select
            className={classes.filterField}
            label="Cách thanh toán"
            data={METHOD_OPTIONS}
            value={method}
            onChange={(v) => {
              setMethod((v ?? 'all') as MethodFilter);
              resetPage();
            }}
          />
          <Select
            className={classes.filterField}
            label="Gói"
            data={packOptions}
            value={packId}
            onChange={(v) => {
              setPackId(v ?? 'all');
              resetPage();
            }}
          />
          {hasFilter ? (
            <Button variant="subtle" onClick={clearFilters}>
              Xoá bộ lọc
            </Button>
          ) : null}
        </div>
      </div>

      {list.error && !list.data ? (
        <ErrorState variant="inline" error={list.error} onRetry={() => void list.refetch()} />
      ) : !list.data ? (
        <LoadingState variant="inline" label="Đang tải giao dịch…" />
      ) : (
        <>
          <div className={classes.tableWrap}>
            <table className={classes.table} aria-label="Giao dịch mua credit" aria-busy={list.isFetching}>
              <thead>
                <tr>
                  <th scope="col">Mã giao dịch</th>
                  <th scope="col">Người dùng</th>
                  <th scope="col">Gói</th>
                  <th scope="col">Số tiền</th>
                  <th scope="col">Cách thanh toán</th>
                  <th scope="col">Trạng thái</th>
                  <th scope="col">Thời gian</th>
                  <th scope="col">Chi tiết</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((t) => (
                  <tr key={t.id}>
                    <td className={`${classes.mono} vd-mono`}>{t.code}</td>
                    <td>
                      <span className={classes.user}>
                        <span aria-hidden="true" className={classes.avatar}>
                          {initials(t.user.display_name)}
                        </span>
                        <span>{t.user.display_name}</span>
                      </span>
                    </td>
                    <td>{t.pack_name}</td>
                    <td className={classes.num}>{formatMoney(t.amount_vnd)}</td>
                    <td>
                      <span className={classes.method}>{METHOD_LABEL[t.method]}</span>
                    </td>
                    <td>
                      <span className={classes.pill} data-tone={ORDER_STATUS_TONE[t.status]}>
                        {ORDER_STATUS_LABEL[t.status]}
                      </span>
                    </td>
                    <td className={classes.num}>{formatDayTime(t.created_at)}</td>
                    <td>
                      <Button
                        variant="default"
                        size="xs"
                        aria-label={`Xem chi tiết giao dịch ${t.code} của ${t.user.display_name}`}
                        onClick={() => setSelected(t)}
                      >
                        Xem
                      </Button>
                    </td>
                  </tr>
                ))}
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={8} className={classes.emptyRow}>
                      {hasFilter ? (
                        <>
                          Không có giao dịch nào khớp với bộ lọc.{' '}
                          <Button variant="subtle" size="xs" onClick={clearFilters}>
                            Xoá bộ lọc
                          </Button>
                        </>
                      ) : (
                        'Chưa có giao dịch mua credit nào.'
                      )}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
          <div className={classes.foot}>
            <span>{foot}</span>
            <Pager
              page={page}
              pageCount={pageCount}
              onChange={setPage}
              label="Trang danh sách giao dịch"
              disabled={list.isFetching}
            />
          </div>
        </>
      )}
    </section>
  );
}

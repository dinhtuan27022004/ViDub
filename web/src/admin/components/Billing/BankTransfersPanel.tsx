import { Button, SegmentedControl } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import {
  bankTransfersQuery,
  resolveBankTransfer,
  type BankTransfer,
  type BankTransferResult,
} from '@/api/adminBilling';
import { ErrorState } from '@/shared/components/ErrorState';
import { Notice } from '@/shared/components/Notice';
import { Pager } from '@/shared/components/Pager';
import { friendlyError } from '@/shared/errors';
import { formatDayTime, formatMoney, formatNumber } from '@/shared/format';
import type { Tone } from '@/shared/theme/tokens';

import { Bone, CountUp, KitBadge, SkeletonBlocks, StatTile } from '../Dashboard/AdminKit';
import { delay } from '../Dashboard/kitStyle';

import classes from './Billing.module.css';
import type { MonthRange } from './billingModel';

/** Số dòng mỗi trang của bảng tiền vào. */
const PAGE_SIZE = 10;

const TRANSFER_RESULT_LABEL: Record<BankTransferResult, string> = {
  credited: 'Đã cộng credit',
  already_paid: 'Chuyển trùng',
  underpaid: 'Thiếu tiền',
  no_code: 'Không có mã đơn',
  unknown_order: 'Mã không khớp đơn',
  wrong_account: 'Sai tài khoản nhận',
};

const RESULT_TONE: Record<BankTransferResult, Tone> = {
  credited: 'success',
  already_paid: 'warning',
  underpaid: 'warning',
  no_code: 'danger',
  unknown_order: 'danger',
  wrong_account: 'danger',
};

/** Việc quản trị viên cần làm với khoản chưa cộng credit. */
const RESULT_HINT: Record<Exclude<BankTransferResult, 'credited'>, string> = {
  already_paid: 'Đơn đã được cộng từ lần chuyển trước. Hãy chuyển trả khoản này cho người dùng.',
  underpaid: 'Người dùng chuyển thiếu. Cộng credit tay nếu đồng ý, hoặc chuyển trả tiền.',
  no_code: 'Nội dung chuyển khoản không có mã GD. Hỏi người chuyển để biết đơn nào rồi cộng tay.',
  unknown_order: 'Mã GD không phải đơn SePay nào. Kiểm tra nội dung rồi cộng tay hoặc chuyển trả.',
  wrong_account: 'Tiền vào tài khoản khác tài khoản nhận đã cấu hình. Kiểm tra cấu hình SePay.',
};

export interface BankTransfersPanelProps {
  month: MonthRange;
}

/**
 * Tab "Tiền vào ngân hàng" (docs/adr/1029): mọi khoản tiền vào SePay báo về trong tháng, khoản đã cộng credit và
 * khoản chưa khớp cần xử lý tay; nút "Đã xử lý" sau khi đã cộng credit tay hoặc đã chuyển trả.
 */
export function BankTransfersPanel({ month }: BankTransfersPanelProps) {
  const queryClient = useQueryClient();
  const [view, setView] = useState<'unmatched' | 'all'>('unmatched');
  const [page, setPage] = useState(1);
  const list = useQuery(
    bankTransfersQuery({ unmatched: view === 'unmatched', from: month.from, to: month.to, page, page_size: PAGE_SIZE }),
  );
  const resolve = useMutation({
    mutationFn: (eventId: string) => resolveBankTransfer(eventId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin', 'billing', 'bank-transfers'] }),
  });

  if (!list.data) {
    return list.error ? (
      <div className={classes.card}>
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      </div>
    ) : (
      <SkeletonBlocks
        label="Đang tải tiền vào ngân hàng…"
        rows={
          <>
            <div className={classes.tiles}>
              {[0, 1, 2].map((i) => (
                <Bone key={i} height={140} />
              ))}
            </div>
            <Bone height={320} />
          </>
        }
      />
    );
  }

  const { summary, items, total } = list.data;
  const m = month.month;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const money = (n: number) => <CountUp value={n} format={formatMoney} />;
  const resolveError = resolve.error ? friendlyError(resolve.error) : null;

  return (
    <div className={classes.stack}>
      <div className={classes.tiles}>
        <StatTile
          label={`Tiền vào tháng ${m}`}
          value={money(summary.received_vnd)}
          note={`${formatNumber(summary.count)} khoản SePay báo về`}
        />
        <StatTile
          label="Đã cộng credit"
          value={money(summary.credited_vnd)}
          note={`${formatNumber(summary.credited_count)} khoản khớp đơn`}
          noteTone="success"
          wait={70}
        />
        <StatTile
          label="Chưa khớp, cần xử lý"
          value={money(summary.unmatched_vnd)}
          note={
            summary.unmatched_count
              ? `${formatNumber(summary.unmatched_count)} khoản tiền đã về nhưng chưa cộng credit`
              : 'Không có khoản nào cần xử lý'
          }
          iconTone={summary.unmatched_count ? 'danger' : undefined}
          wait={140}
        />
      </div>

      <section aria-labelledby="bank-title" className={`${classes.card} vd-fade-up`} style={delay(200)}>
        <div className={classes.cardHead}>
          <h2 id="bank-title" className={classes.h2}>
            Tiền vào ngân hàng tháng {m}
          </h2>
          <SegmentedControl
            size="sm"
            value={view}
            onChange={(value) => {
              setView(value === 'all' ? 'all' : 'unmatched');
              setPage(1);
            }}
            data={[
              { value: 'unmatched', label: `Cần xử lý (${formatNumber(summary.unmatched_count)})` },
              { value: 'all', label: `Tất cả (${formatNumber(summary.count)})` },
            ]}
            aria-label="Lọc khoản tiền vào"
          />
        </div>
        {resolveError ? (
          <Notice tone="danger" onClose={() => resolve.reset()}>
            Chưa đánh dấu được. {resolveError.text}
          </Notice>
        ) : null}
        <div className={classes.tableWrap}>
          <table className={classes.table} aria-label="Tiền vào ngân hàng" aria-busy={list.isFetching}>
            <thead>
              <tr>
                <th scope="col">Thời gian</th>
                <th scope="col">Số tiền</th>
                <th scope="col">Nội dung chuyển khoản</th>
                <th scope="col">Đơn</th>
                <th scope="col">Kết quả</th>
                <th scope="col">Xử lý</th>
              </tr>
            </thead>
            <tbody>
              {items.map((t, i) => (
                <TransferRow
                  key={t.id}
                  transfer={t}
                  index={i}
                  busy={resolve.isPending && resolve.variables === t.id}
                  onResolve={() => resolve.mutate(t.id)}
                />
              ))}
              {items.length === 0 ? (
                <tr>
                  <td colSpan={6} className={classes.emptyRow}>
                    {view === 'unmatched'
                      ? `Không có khoản tiền vào nào cần xử lý trong tháng ${m}.`
                      : `Chưa có khoản tiền vào nào trong tháng ${m}.`}
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
        <div className={classes.foot}>
          <span>
            Khoản chưa khớp: cộng credit tay ở trang Người dùng (tab Điều chỉnh credit) hoặc chuyển trả tiền, rồi bấm “Đã xử
            lý”.
          </span>
          <Pager
            page={page}
            pageCount={pageCount}
            onChange={setPage}
            label="Trang danh sách tiền vào"
            disabled={list.isFetching}
          />
        </div>
      </section>
    </div>
  );
}

function TransferRow({
  transfer: t,
  index,
  busy,
  onResolve,
}: {
  transfer: BankTransfer;
  index: number;
  busy: boolean;
  onResolve: () => void;
}) {
  const when = t.transferred_at ?? t.created_at;
  return (
    <tr className="vd-fade-up" style={delay(Math.min(index * 30, 300))}>
      <td className={`vd-num ${classes.when}`}>{formatDayTime(when)}</td>
      <td className={`${classes.num} ${classes.amount}`}>{formatMoney(t.amount_vnd)}</td>
      <td>
        <span className={classes.mono}>{t.content ?? '—'}</span>
        {t.reference_code ? <div className={classes.hint}>Mã ngân hàng {t.reference_code}</div> : null}
      </td>
      <td>
        {t.order ? (
          <>
            <span className={classes.mono}>{t.order.code}</span>
            <div className={classes.hint}>{t.order.user.display_name}</div>
          </>
        ) : (
          '—'
        )}
      </td>
      <td>
        <KitBadge tone={RESULT_TONE[t.result]}>{TRANSFER_RESULT_LABEL[t.result]}</KitBadge>
        {t.result !== 'credited' && !t.resolved_at ? <div className={classes.hint}>{RESULT_HINT[t.result]}</div> : null}
      </td>
      <td>
        {t.result === 'credited' ? (
          '—'
        ) : t.resolved_at ? (
          <span className={classes.hint}>
            Đã xử lý {formatDayTime(t.resolved_at)}
            {t.resolved_by ? ` · ${t.resolved_by}` : ''}
          </span>
        ) : (
          <Button variant="default" size="sm" loading={busy} onClick={onResolve}>
            Đã xử lý
          </Button>
        )}
      </td>
    </tr>
  );
}

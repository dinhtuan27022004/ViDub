import { Button } from '@mantine/core';
import type { ReactNode } from 'react';

import type { LedgerItem } from '@/api/types';

import { formatCreditDelta, formatNumber, formatShortDate, formatTime } from '../format';
import { LEDGER_CATEGORY_META, ledgerHoldLabel } from '../ledger';

import classes from './CreditLedgerTable.module.css';
import { IconDownload } from './icons';
import { LoadingState } from './LoadingState';
import { ToneBadge } from './ToneBadge';

/** Nhãn trạng thái kèm dòng: vừa nạp trên trang, khoản đang giữ tạm, khoản đã được hoàn lại. */
function stateBadge(item: LedgerItem, fresh: boolean): ReactNode {
  if (fresh) return <ToneBadge tone="success">Vừa nạp</ToneBadge>;
  const hold = ledgerHoldLabel(item);
  return hold ? <ToneBadge tone={hold.tone}>{hold.label}</ToneBadge> : null;
}

function defaultNote(item: LedgerItem, audience: 'user' | 'admin'): ReactNode {
  const parts: string[] = [];
  if (item.reason) parts.push(`Lý do: ${item.reason}`);
  if (audience === 'admin' && item.actor) parts.push(`Người điều chỉnh: ${item.actor.display_name}`);
  return parts.length ? parts.join(' · ') : null;
}

export interface CreditLedgerTableProps {
  items: readonly LedgerItem[];
  /** aria-label của bảng, ví dụ "Lịch sử credit của Minh Anh". */
  label?: string;
  /** user: có cột Hoá đơn (trang Credit); admin: không có cột này (hồ sơ người dùng ở khu quản trị). */
  audience?: 'user' | 'admin';
  /** Bấm "Tải hoá đơn" ở dòng mua gói thành công. */
  onDownloadInvoice?: (item: LedgerItem) => void;
  /** Dòng phụ dưới nội dung; mặc định ghi lý do điều chỉnh (và người điều chỉnh ở khu quản trị). */
  renderNote?: (item: LedgerItem) => ReactNode;
  /** Dòng vừa thêm trên trang (nhãn "Vừa nạp", nền xanh nhạt). */
  freshIds?: ReadonlySet<string>;
  loading?: boolean;
  emptyText?: ReactNode;
}

/**
 * Bảng lịch sử credit dùng chung cho trang Credit (F53) và hồ sơ người dùng ở khu quản trị (F61):
 * Ngày · Nội dung · Loại · Credit · Số dư (· Hoá đơn). Dữ liệu là items của GET /credits/ledger.
 */
export function CreditLedgerTable({
  items,
  label = 'Lịch sử credit',
  audience = 'user',
  onDownloadInvoice,
  renderNote,
  freshIds,
  loading = false,
  emptyText = 'Chưa có giao dịch nào.',
}: CreditLedgerTableProps) {
  const withInvoice = audience === 'user';
  return (
    <div className={classes.frame}>
      <div role="table" aria-label={label} aria-busy={loading || undefined} className={classes.table} data-audience={audience}>
        <div role="rowgroup">
          <div role="row" className={`${classes.row} ${classes.header}`}>
            <span role="columnheader">Ngày</span>
            <span role="columnheader">Nội dung</span>
            <span role="columnheader">Loại</span>
            <span role="columnheader" className={classes.right}>
              Credit
            </span>
            <span role="columnheader" className={classes.right}>
              Số dư
            </span>
            {withInvoice ? (
              <span role="columnheader" className={classes.right}>
                Hoá đơn
              </span>
            ) : null}
          </div>
        </div>
        <div role="rowgroup">
          {loading && items.length === 0 ? (
            <div role="row" className={classes.message}>
              <span role="cell">
                <LoadingState variant="inline" />
              </span>
            </div>
          ) : null}
          {!loading && items.length === 0 ? (
            <div role="row" className={classes.message}>
              <span role="cell">{emptyText}</span>
            </div>
          ) : null}
          {items.map((item) => {
            const fresh = freshIds?.has(item.id) ?? false;
            const kind = LEDGER_CATEGORY_META[item.category];
            const note = renderNote ? renderNote(item) : defaultNote(item, audience);
            const badge = stateBadge(item, fresh);
            const canDownload = withInvoice && onDownloadInvoice && item.type === 'purchase' && item.order_id;
            return (
              <div role="row" key={item.id} className={classes.row} data-fresh={fresh || undefined}>
                <span role="cell" className={classes.date}>
                  {formatShortDate(item.created_at)}
                  <span className={classes.time}>{formatTime(item.created_at)}</span>
                </span>
                <span role="cell" className={classes.content}>
                  <span className={classes.text}>{item.description}</span>
                  {note || badge ? (
                    <span className={classes.note}>
                      {note}
                      {badge}
                    </span>
                  ) : null}
                </span>
                <span role="cell">
                  <ToneBadge tone={kind.tone}>{kind.label}</ToneBadge>
                </span>
                <span role="cell" className={`${classes.right} ${classes.amount}`} data-positive={item.amount > 0 || undefined}>
                  {formatCreditDelta(item.amount)}
                </span>
                <span role="cell" className={`${classes.right} vd-num`}>
                  {formatNumber(item.balance_after)}
                </span>
                {withInvoice ? (
                  <span role="cell" className={classes.invoice}>
                    {canDownload ? (
                      <Button
                        variant="subtle"
                        size="sm"
                        leftSection={<IconDownload size={16} />}
                        aria-label={`Tải hoá đơn: ${item.description}`}
                        onClick={() => onDownloadInvoice(item)}
                      >
                        Tải hoá đơn
                      </Button>
                    ) : null}
                  </span>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

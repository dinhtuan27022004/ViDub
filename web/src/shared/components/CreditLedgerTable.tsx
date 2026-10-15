import type { ReactNode } from 'react';

import type { LedgerItem } from '@/api/types';

import { formatCreditDelta, formatNumber, formatShortDate, formatTime } from '../format';
import { LEDGER_CATEGORY_META, ledgerHoldLabel } from '../ledger';
import type { Tone } from '../theme/tokens';

import classes from './CreditLedgerTable.module.css';
import { IconDownload } from './icons';

/** Huy hiệu tròn có viền theo sắc thái (Nạp, Sử dụng, Vừa nạp, Đang giữ tạm...). */
function Badge({ tone, small = false, children }: { tone: Tone; small?: boolean; children: ReactNode }) {
  return (
    <span className={small ? `${classes.badge} ${classes.badgeSm}` : classes.badge} data-tone={tone}>
      {children}
    </span>
  );
}

/** Nhãn trạng thái kèm dòng: vừa nạp trên trang, khoản đang giữ tạm, khoản đã được hoàn lại. */
function stateBadge(item: LedgerItem, fresh: boolean): ReactNode {
  if (fresh)
    return (
      <Badge tone="success" small>
        Vừa nạp
      </Badge>
    );
  const hold = ledgerHoldLabel(item);
  return hold ? (
    <Badge tone={hold.tone} small>
      {hold.label}
    </Badge>
  ) : null;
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
  /** Đơn đang tải hoá đơn (nút của dòng đó hiện vòng xoay và bị khoá). */
  busyInvoiceOrderId?: string | null;
  /** Dòng phụ dưới nội dung; mặc định ghi lý do điều chỉnh (và người điều chỉnh ở khu quản trị). */
  renderNote?: (item: LedgerItem) => ReactNode;
  /** Dòng vừa thêm trên trang (nhãn "Vừa nạp", sáng lên rồi dịu về nền xanh nhạt). */
  freshIds?: ReadonlySet<string>;
  /** Đang tải: chưa có dòng thì hiện khung xương, có rồi thì làm mờ các dòng cũ. */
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
  busyInvoiceOrderId = null,
  renderNote,
  freshIds,
  loading = false,
  emptyText = 'Chưa có giao dịch nào.',
}: CreditLedgerTableProps) {
  const withInvoice = audience === 'user';
  return (
    <div className={classes.frame}>
      <div
        role="table"
        aria-label={label}
        aria-busy={loading || undefined}
        className={classes.table}
        data-audience={audience}
        data-busy={(loading && items.length > 0) || undefined}
      >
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
              <span role="cell" className={classes.loading}>
                <span role="status" className={classes.loadRow}>
                  <span aria-hidden="true" className={classes.spinner} />
                  Đang tải…
                </span>
                <span aria-hidden="true" className={`${classes.skel} vd-skeleton`} />
                <span aria-hidden="true" className={`${classes.skel} ${classes.skel86} vd-skeleton`} />
                <span aria-hidden="true" className={`${classes.skel} ${classes.skel72} vd-skeleton`} />
              </span>
            </div>
          ) : null}
          {!loading && items.length === 0 ? (
            <div role="row" className={`${classes.message} ${classes.empty}`}>
              <span role="cell">{emptyText}</span>
            </div>
          ) : null}
          {items.map((item) => {
            const fresh = freshIds?.has(item.id) ?? false;
            const kind = LEDGER_CATEGORY_META[item.category];
            const note = renderNote ? renderNote(item) : defaultNote(item, audience);
            const badge = stateBadge(item, fresh);
            const canDownload = withInvoice && onDownloadInvoice && item.type === 'purchase' && item.order_id;
            const busy = Boolean(canDownload) && busyInvoiceOrderId === item.order_id;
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
                  <Badge tone={kind.tone}>{kind.label}</Badge>
                </span>
                <span role="cell" className={`${classes.right} ${classes.amount}`} data-positive={item.amount > 0 || undefined}>
                  {formatCreditDelta(item.amount)}
                </span>
                <span role="cell" className={`${classes.right} ${classes.after}`}>
                  {formatNumber(item.balance_after)}
                </span>
                {withInvoice ? (
                  <span role="cell" className={classes.invoice}>
                    {canDownload ? (
                      <button
                        type="button"
                        className={classes.dl}
                        aria-label={`Tải hoá đơn: ${item.description}`}
                        disabled={busy}
                        aria-busy={busy || undefined}
                        onClick={() => onDownloadInvoice(item)}
                      >
                        {busy ? (
                          <span aria-hidden="true" className={`${classes.spinner} ${classes.spinnerSm}`} />
                        ) : (
                          <IconDownload size={18} strokeWidth={2.2} />
                        )}
                        Tải hoá đơn
                      </button>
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

import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';

import { adminUserTransactionsQuery, type AdminUserDetail } from '@/api/admin';
import { IconChevronRight } from '@/shared/components/icons';
import { formatDateTime, formatMoney, formatNumber } from '@/shared/format';
import { paths } from '@/shared/routes';

import { ORDER_STATUS_META } from '../Dashboard/dashboardModel';

import classes from './Users.module.css';
import { creditFacts, heldNote, PAYMENT_METHOD_LABEL } from './usersModel';

/** Tab "Số dư": số dư, tóm tắt credit và giao dịch gần nhất của người dùng. */
export function BalancePanel({ detail }: { detail: AdminUserDetail }) {
  const tx = useQuery(adminUserTransactionsQuery(detail.user.id));
  const summary = tx.data?.summary;
  const facts = creditFacts(
    detail,
    summary ? { revenue: summary.revenue_vnd, succeeded: summary.succeeded, refunded: summary.refunded } : null,
  );
  const last = tx.data?.items[0];
  const status = last ? ORDER_STATUS_META[last.status] : null;
  const name = detail.user.display_name;
  return (
    <section aria-labelledby="credit-title" className={classes.card}>
      <h3 id="credit-title" className={classes.cardTitle}>
        Số dư của {name}
      </h3>
      <div className={classes.bigBalance}>
        <span className={classes.bigNumber}>{formatNumber(detail.credits.balance)}</span>
        <span className={classes.bigUnit}>credit</span>
      </div>
      <p className={classes.muted}>Đủ lồng khoảng {formatNumber(Math.max(0, detail.credits.balance))} phút video.</p>
      <p className={classes.muted}>{heldNote(detail)}</p>
      <div className={classes.facts}>
        {facts.map((f) => (
          <div key={f.label} className={classes.fact}>
            <div className={classes.factLabel}>{f.label}</div>
            <div className={classes.factValue}>{f.value}</div>
            <div className={classes.factNote}>{f.note}</div>
          </div>
        ))}
      </div>
      <div role="separator" className={classes.separator} />
      <div className={classes.lastTx}>
        <span className={classes.lastTxText}>
          <span className={classes.lastTxLabel}>Giao dịch gần nhất</span>
          {last && status ? (
            <>
              <span className={classes.lastTxTitle}>
                {last.pack_name} · {formatMoney(last.amount_vnd)}
              </span>
              <span className={classes.lastTxLabel}>
                {PAYMENT_METHOD_LABEL[last.method]} · {formatDateTime(last.created_at)} · Mã {last.code}
              </span>
              {status.hint ? <span className={classes.lastTxLabel}>{status.hint}</span> : null}
            </>
          ) : (
            <span>{tx.isPending ? 'Đang tải…' : tx.isError ? 'Chưa tải được giao dịch.' : 'Chưa có giao dịch nào.'}</span>
          )}
        </span>
        {last && status ? (
          <span className={classes.pill} data-tone={status.tone}>
            {status.label}
          </span>
        ) : null}
      </div>
      <Link to={paths.admin.billing} className={classes.moreLink}>
        Xem mọi giao dịch ở Credit và giao dịch
        <IconChevronRight size={16} />
      </Link>
    </section>
  );
}

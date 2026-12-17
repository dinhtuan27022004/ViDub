import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';

import { adminUserTransactionsQuery, type AdminUserDetail } from '@/api/admin';
import { IconChevronRight } from '@/shared/components/icons';
import { formatDateTime, formatMoney, formatNumber } from '@/shared/format';
import { paths } from '@/shared/routes';

import { CountUp, KitBadge } from '../Dashboard/AdminKit';
import { ORDER_STATUS_META } from '../Dashboard/dashboardModel';
import { delay, kit } from '../Dashboard/kitStyle';

import classes from './Users.module.css';
import { creditFacts, heldNote, PAYMENT_METHOD_LABEL } from './usersModel';

/** Tab "Số dư": số dư (số to đếm lên), tóm tắt credit và giao dịch gần nhất của người dùng. */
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
    <section aria-labelledby="credit-title" className={`${kit.card} ${kit.pad} vd-fade-up`}>
      <h3 id="credit-title" className={kit.title}>
        Số dư của {name}
      </h3>
      <div className={classes.bigBalance}>
        <span className={classes.bigNumber}>
          <CountUp value={detail.credits.balance} format={formatNumber} />
        </span>
        <span className={classes.bigUnit}>credit</span>
      </div>
      <p className={classes.muted}>Đủ lồng khoảng {formatNumber(Math.max(0, detail.credits.balance))} phút video.</p>
      <p className={classes.muted}>{heldNote(detail)}</p>
      <div className={classes.facts}>
        {facts.map((f, i) => (
          <div key={f.label} className={`${classes.fact} vd-fade-up`} style={delay(120 + i * 70)}>
            <span className={classes.factLabel}>{f.label}</span>
            <span className={classes.factValue}>{f.value}</span>
            <span className={classes.factNote}>{f.note}</span>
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
              {status.hint ? (
                <span className={classes.lastTxLabel} data-tone="warning">
                  {status.hint}
                </span>
              ) : null}
            </>
          ) : (
            <span>{tx.isPending ? 'Đang tải…' : tx.isError ? 'Chưa tải được giao dịch.' : 'Chưa có giao dịch nào.'}</span>
          )}
        </span>
        {last && status ? <KitBadge tone={status.tone}>{status.label}</KitBadge> : null}
      </div>
      <Link to={paths.admin.billing} className={kit.link}>
        Xem mọi giao dịch ở Credit và giao dịch
        <IconChevronRight size={16} strokeWidth={2} />
      </Link>
    </section>
  );
}

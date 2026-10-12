import { Button, SegmentedControl } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import type { AdminStatsIncident, AdminStatsOrder } from '@/api/admin';
import { IconAlertCircle, IconCheck, IconCheckCircle, IconChevronRight } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatMoney, initials } from '@/shared/format';
import { paths } from '@/shared/routes';

import { TechDetails } from '../TechDetails';

import classes from './Dashboard.module.css';
import { incidentProblem, incidentRefund, needsAttention, ORDER_STATUS_META, ordersSummary } from './dashboardModel';

type OrderFilter = 'all' | 'attention';

/** Tab "Giao dịch mới": các đơn mua mới nhất, lọc nhanh các đơn đang chờ hoặc thất bại. */
export function OrdersPanel({ orders }: { orders: readonly AdminStatsOrder[] }) {
  const [filter, setFilter] = useState<OrderFilter>('all');
  const attention = orders.filter(needsAttention);
  const rows = filter === 'attention' ? attention : orders;
  const foot =
    filter === 'attention'
      ? `Đang hiện ${rows.length} giao dịch cần chú ý trong ${orders.length} giao dịch gần nhất.`
      : `Đang hiện ${orders.length} giao dịch gần nhất.`;
  return (
    <section aria-labelledby="tx-title" className={classes.card}>
      <div className={classes.listHead}>
        <div className={classes.listHeadText}>
          <h2 id="tx-title" className={classes.cardTitle}>
            Giao dịch mới
          </h2>
          <p className={classes.sub}>{ordersSummary(orders)}</p>
        </div>
        <SegmentedControl
          aria-label="Lọc giao dịch"
          value={filter}
          onChange={(value) => setFilter(value as OrderFilter)}
          data={[
            { value: 'all', label: 'Tất cả' },
            { value: 'attention', label: `Cần chú ý ${attention.length}` },
          ]}
        />
      </div>
      {rows.length > 0 ? (
        <ul aria-label="Danh sách giao dịch" className={classes.list}>
          {rows.map((order) => {
            const meta = ORDER_STATUS_META[order.status];
            return (
              <li key={order.id} className={classes.txRow}>
                <span className={classes.txWho}>
                  <span aria-hidden="true" className={classes.avatar}>
                    {initials(order.user)}
                  </span>
                  <span>
                    <span className={classes.txName}>{order.user}</span>
                    <span className={classes.txMeta}>{order.pack_name}</span>
                    {meta.hint ? <span className={classes.txMeta}>{meta.hint}</span> : null}
                  </span>
                </span>
                <span className={classes.txRight}>
                  <span className={classes.txAmount}>{formatMoney(order.amount_vnd)}</span>
                  <span className={classes.txStatus}>
                    <span className={classes.pill} data-tone={meta.tone}>
                      {meta.label}
                    </span>
                  </span>
                </span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className={classes.listEmpty}>
          {orders.length === 0 ? 'Chưa có giao dịch nào.' : 'Không có giao dịch nào cần chú ý.'}
        </p>
      )}
      <div className={classes.listFoot}>
        <span>{foot}</span>
        <Link to={paths.admin.billing} className={classes.moreLink}>
          Xem tất cả giao dịch
          <IconChevronRight size={16} />
        </Link>
      </div>
    </section>
  );
}

interface IncidentsPanelProps {
  incidents: readonly AdminStatsIncident[];
  seen: ReadonlySet<string>;
  onToggleSeen: (jobId: string) => void;
}

/**
 * Tab "Sự cố cần xem": video gặp sự cố 24 giờ qua (credit đã hoàn tự động). "Đánh dấu đã xem" chỉ là lời nhắc
 * trên máy này, không đổi dữ liệu. Mã lỗi chỉ nằm trong "Chi tiết kỹ thuật".
 */
export function IncidentsPanel({ incidents, seen, onToggleSeen }: IncidentsPanelProps) {
  const unseen = incidents.filter((i) => !seen.has(i.job_id)).length;
  return (
    <section id="su-co" aria-labelledby="incident-title" className={classes.card}>
      <div className={classes.cardHead}>
        <h2 id="incident-title" className={classes.cardTitle}>
          Sự cố cần xem
        </h2>
        {incidents.length > 0 ? (
          <span role="status" className={classes.pill} data-tone={unseen > 0 ? 'warning' : 'success'}>
            {unseen > 0 ? `${unseen} chưa xem` : 'Đã xem hết'}
          </span>
        ) : null}
      </div>
      <p className={classes.intro}>Video gặp sự cố trong 24 giờ qua. Credit đã được hoàn tự động cho người dùng.</p>
      {incidents.length === 0 ? (
        <Notice tone="success" icon={<IconCheckCircle size={20} />}>
          Không có video nào gặp sự cố trong 24 giờ qua.
        </Notice>
      ) : (
        <ul aria-label="Danh sách sự cố" className={classes.list}>
          {incidents.map((incident) => {
            const isSeen = seen.has(incident.job_id);
            const short = `“${incident.title}”`;
            return (
              <li key={incident.job_id} className={classes.incident} data-seen={isSeen || undefined}>
                <span aria-hidden="true" className={classes.incidentIcon}>
                  {isSeen ? <IconCheck size={16} /> : <IconAlertCircle size={16} />}
                </span>
                <div className={classes.incidentBody}>
                  <div className={classes.incidentWhat}>
                    {short} của {incident.user}
                  </div>
                  <div className={classes.incidentProblem}>{incidentProblem(incident.error_code)}</div>
                  <div className={classes.incidentMeta}>
                    <span className={classes.pill} data-tone="info">
                      {incidentRefund(incident.refunded_credits)}
                    </span>
                    {isSeen ? (
                      <span className={classes.pill} data-tone="neutral">
                        Đã xem
                      </span>
                    ) : null}
                  </div>
                  <div className={classes.incidentActions}>
                    <Button component={Link} to={paths.admin.system} variant="default" size="sm">
                      Xem ở Hệ thống<span className="vd-sr-only">: {short}</span>
                    </Button>
                    <Button
                      variant={isSeen ? 'light' : 'default'}
                      size="sm"
                      aria-pressed={isSeen}
                      leftSection={isSeen ? <IconCheck size={16} /> : undefined}
                      onClick={() => onToggleSeen(incident.job_id)}
                    >
                      Đánh dấu đã xem<span className="vd-sr-only">: {short}</span>
                    </Button>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {incidents.length > 0 && unseen === 0 ? (
        <Notice tone="success" icon={<IconCheckCircle size={20} />}>
          Bạn đã xem hết sự cố trong 24 giờ qua.
        </Notice>
      ) : null}
      <TechDetails
        lines={incidents.map((i) => `“${i.title}”: ${i.error_code} · ${i.job_id}`)}
      />
    </section>
  );
}

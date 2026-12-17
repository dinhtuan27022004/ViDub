import { Button, SegmentedControl } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import type { AdminStatsIncident, AdminStatsOrder } from '@/api/admin';
import { IconChevronRight } from '@/shared/components/icons';
import { formatMoney, initials } from '@/shared/format';
import { paths } from '@/shared/routes';

import { TechDetails } from '../TechDetails';

import { Avatar, KitBadge } from './AdminKit';
import classes from './Dashboard.module.css';
import { incidentProblem, incidentRefund, needsAttention, ORDER_STATUS_META, ordersSummary } from './dashboardModel';
import { delay, kit } from './kitStyle';

type OrderFilter = 'all' | 'attention';

/** Dấu tích tự vẽ (nét chạy từ đầu tới cuối), như ".tick" của prototype. */
function DrawnTick({ size = 22 }: { size?: number }) {
  return (
    <svg
      className={classes.tick}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      style={{ flex: 'none' }}
    >
      <path d="M5 12l5 5 9-10" />
    </svg>
  );
}

function IconAlert() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7.5v5M12 16h.01" />
    </svg>
  );
}

/** Banner xanh "đã ổn" có dấu tích tự vẽ. */
function OkBanner({ children, pop = false }: { children: string; pop?: boolean }) {
  return (
    <div className={pop ? `${classes.banner} vd-pop` : classes.banner}>
      <DrawnTick />
      <span>{children}</span>
    </div>
  );
}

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
    <section aria-labelledby="tx-title" className={`${kit.card} ${kit.pad} vd-fade-up`}>
      <div className={kit.headRow}>
        <div>
          <h2 id="tx-title" className={kit.title}>
            Giao dịch mới
          </h2>
          <p className={kit.sub}>{ordersSummary(orders)}</p>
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
        <ul key={filter} aria-label="Danh sách giao dịch" className={classes.list}>
          {rows.map((order, i) => {
            const meta = ORDER_STATUS_META[order.status];
            return (
              <li key={order.id} className={`${classes.txRow} vd-fade-up`} style={delay(i * 60)}>
                <span className={classes.txWho}>
                  <Avatar text={initials(order.user)} />
                  <span>
                    <span className={classes.txName}>{order.user}</span>
                    <span className={classes.txMeta}>{order.pack_name}</span>
                    {meta.hint ? (
                      <span className={classes.txMeta} data-tone="warning">
                        {meta.hint}
                      </span>
                    ) : null}
                  </span>
                </span>
                <span className={classes.txRight}>
                  <span className={classes.txAmount}>{formatMoney(order.amount_vnd)}</span>
                  <KitBadge tone={meta.tone}>{meta.label}</KitBadge>
                </span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className={classes.empty}>
          {orders.length === 0 ? 'Chưa có giao dịch nào.' : 'Không có giao dịch nào cần chú ý.'}
        </p>
      )}
      <div className={classes.foot}>
        <span>{foot}</span>
        <Link to={paths.admin.billing} className={`${kit.link} ${classes.footLink}`}>
          Xem tất cả giao dịch
          <IconChevronRight size={16} strokeWidth={2} />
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
    <section id="su-co" aria-labelledby="incident-title" className={`${kit.card} ${kit.pad} vd-fade-up`}>
      <div className={kit.headRow}>
        <h2 id="incident-title" className={kit.title}>
          Sự cố cần xem
        </h2>
        {incidents.length > 0 ? (
          <KitBadge role="status" tone={unseen > 0 ? 'warning' : 'success'}>
            {unseen > 0 ? `${unseen} chưa xem` : 'Đã xem hết'}
          </KitBadge>
        ) : null}
      </div>
      <p className={kit.text}>Video gặp sự cố trong 24 giờ qua. Credit đã được hoàn tự động cho người dùng.</p>
      {incidents.length === 0 ? (
        <OkBanner>Không có video nào gặp sự cố trong 24 giờ qua.</OkBanner>
      ) : (
        <ul aria-label="Danh sách sự cố" className={classes.incidents}>
          {incidents.map((incident, i) => {
            const isSeen = seen.has(incident.job_id);
            const short = `“${incident.title}”`;
            return (
              <li
                key={incident.job_id}
                className={`${classes.incident} vd-fade-up`}
                data-seen={isSeen || undefined}
                style={delay(80 + i * 80)}
              >
                <span aria-hidden="true" className={classes.incidentIcon}>
                  {isSeen ? <DrawnTick size={20} /> : <IconAlert />}
                </span>
                <div className={classes.incidentBody}>
                  <div className={classes.incidentWhat}>
                    {short} của {incident.user}
                  </div>
                  <div className={classes.incidentProblem}>{incidentProblem(incident.error_code)}</div>
                  <div className={classes.row}>
                    <KitBadge tone="info">{incidentRefund(incident.refunded_credits)}</KitBadge>
                    {isSeen ? (
                      <KitBadge tone="neutral" className="vd-pop">
                        Đã xem
                      </KitBadge>
                    ) : null}
                  </div>
                  <div className={`${classes.row} ${classes.incidentActions}`}>
                    <Button component={Link} to={paths.admin.system} variant="default" size="sm">
                      Xem ở Hệ thống<span className="vd-sr-only">: {short}</span>
                    </Button>
                    <Button
                      variant={isSeen ? 'light' : 'default'}
                      size="sm"
                      aria-pressed={isSeen}
                      leftSection={
                        isSeen ? (
                          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
                            <path d="M20 6 9 17l-5-5" />
                          </svg>
                        ) : undefined
                      }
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
      {incidents.length > 0 && unseen === 0 ? <OkBanner pop>Bạn đã xem hết sự cố trong 24 giờ qua.</OkBanner> : null}
      {incidents.length > 0 ? (
        <TechDetails lines={incidents.map((i) => `“${i.title}”: ${i.error_code} · ${i.job_id}`)} />
      ) : null}
    </section>
  );
}

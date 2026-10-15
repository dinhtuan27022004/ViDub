import { Button } from '@mantine/core';

import type { HealthResponse, StatsIncident, SystemStatus } from '@/api/adminSystem';
import { ApiError } from '@/api/client';
import { IconAlertCircle, IconCheckCircle, IconWarning } from '@/shared/components/icons';
import { friendlyError } from '@/shared/errors';
import { formatCredits } from '@/shared/format';

import { TechDetails } from '../TechDetails';

import { Dot } from './StatusParts';
import classes from './System.module.css';
import { formatClock, type Overall } from './systemModel';

export interface OverviewPanelProps {
  overall: Overall;
  status: SystemStatus | null;
  health: HealthResponse | null;
  /** null khi chưa tải xong GET /admin/stats. */
  incidents: StatsIncident[] | null;
  incidentsError: boolean;
  checkedNote: string | null;
  checking: boolean;
  onRecheck: () => void;
}

/** Tab Tổng quan: tình trạng chung, ảnh hưởng tới người dùng, từng phần của hệ thống, sự cố gần đây. */
export function OverviewPanel({
  overall,
  status,
  health,
  incidents,
  incidentsError,
  checkedNote,
  checking,
  onRecheck,
}: OverviewPanelProps) {
  const icon =
    overall.tone === 'ok' ? (
      <svg
        width="28"
        height="28"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        className={classes.tick}
      >
        <path d="M5 12.5l4.5 4.5L19 7.5" />
      </svg>
    ) : overall.tone === 'warn' ? (
      <IconWarning size={28} />
    ) : (
      <IconAlertCircle size={28} />
    );
  const tech: string[] = [];
  if (health) {
    tech.push(`GET /api/v1/health · status: ${health.status}`);
    tech.push(
      `checks: database ${health.checks.database} · redis ${health.checks.redis} · gpu_worker ${health.checks.gpu_worker} · cpu_worker ${health.checks.cpu_worker} · disk ${health.checks.disk}`,
    );
  }
  if (status) {
    tech.push(
      `gpu online ${status.gpu.online} · last_heartbeat ${status.gpu.last_heartbeat ? formatClock(status.gpu.last_heartbeat) : 'chưa có'} (heartbeat mỗi 10 s, offline khi quá 30 s)`,
    );
    tech.push(
      `cpu_worker online ${status.cpu_worker.online} · last_heartbeat ${status.cpu_worker.last_heartbeat ? formatClock(status.cpu_worker.last_heartbeat) : 'chưa có'}`,
    );
  }
  if (overall.tone !== 'ok') tech.push('khởi động lại: docker compose restart worker-gpu (hoặc worker-cpu)');
  tech.push('trang người dùng hỏi /health mỗi 15 s, hiện cảnh báo khi status khác ok');

  return (
    <div className={classes.row}>
      <section
        aria-labelledby="overall-title"
        className={`${classes.card} ${classes.fade}`}
        data-tone={overall.tone === 'ok' ? undefined : overall.tone}
        style={{ animationDelay: 'calc(var(--vd-motion-k) * 90ms)' }}
      >
        <div className={classes.overallHead}>
          <span aria-hidden="true" className={classes.overallIcon} data-tone={overall.tone}>
            {icon}
          </span>
          <div className={classes.overallText}>
            <h2 id="overall-title" className={classes.h2Big}>
              {overall.title}
            </h2>
            <p className={classes.sub}>{overall.desc}</p>
            {overall.todo ? (
              <div className={classes.todo}>
                <span>
                  <span className={classes.todoLabel}>Việc cần làm</span>
                  {overall.todo}
                </span>
                <Button onClick={onRecheck} loading={checking}>
                  Kiểm tra lại ngay
                </Button>
                {checkedNote ? (
                  <span role="status" className={`${classes.checkedNote} ${classes.fade}`}>
                    {checkedNote}
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
        <h3 className={classes.h3}>Ảnh hưởng tới người dùng</h3>
        <ul className={`${classes.list} ${classes.impact}`}>
          {overall.impact.map((m) => (
            <li key={m.label} className={classes.impactItem}>
              <Dot tone={m.tone} />
              <span className={classes.impactText}>
                <span className={classes.impactLabel}>{m.label}</span>
                <b className={`${classes.impactWord} ${classes.word}`} data-tone={m.tone}>
                  {m.word}
                </b>
              </span>
            </li>
          ))}
        </ul>
        <h3 className={classes.h3}>Từng phần của hệ thống</h3>
        <ul aria-label="Từng phần của hệ thống" className={classes.list}>
          {overall.checks.map((c, i) => (
            <li
              key={c.name}
              className={`${classes.check} ${classes.fade}`}
              data-tone={c.tone}
              style={{
                animationDelay: `calc(var(--vd-motion-k) * ${120 + i * 50}ms)`,
              }}
            >
              <span className={classes.checkName}>{c.name}</span>
              <span className={`${classes.checkWord} ${classes.word}`} data-tone={c.tone}>
                <Dot tone={c.tone} />
                {c.word}
              </span>
              <span className={classes.muted}>{c.note}</span>
            </li>
          ))}
        </ul>
        <TechDetails lines={tech} />
      </section>

      <section
        aria-labelledby="incident-title"
        className={`${classes.card} ${classes.fade}`}
        style={{ animationDelay: 'calc(var(--vd-motion-k) * 160ms)' }}
      >
        <div className={classes.incidentHead}>
          <h2 id="incident-title" className={classes.h2}>
            Sự cố gần đây
          </h2>
          {incidents && incidents.length > 0 ? (
            <span className={`${classes.pill} vd-num`} data-tone="down">
              {incidents.length} trong 24 giờ
            </span>
          ) : null}
        </div>
        <IncidentList incidents={incidents} error={incidentsError} />
      </section>
    </div>
  );
}

function IncidentList({ incidents, error }: { incidents: StatsIncident[] | null; error: boolean }) {
  if (!incidents) {
    return error ? (
      <p className={classes.sub} style={{ marginTop: 14 }}>
        Chưa tải được danh sách sự cố. Trang sẽ thử lại ở lần cập nhật sau.
      </p>
    ) : (
      <div role="status" className={classes.skelCol}>
        <span className={classes.muted}>Đang tải sự cố…</span>
        <span aria-hidden="true" className="vd-skeleton" style={{ height: 96 }} />
        <span aria-hidden="true" className="vd-skeleton" style={{ height: 96 }} />
      </div>
    );
  }
  if (incidents.length === 0) {
    return (
      <div className={classes.allClear}>
        <IconCheckCircle size={22} />
        <span>Không có video nào gặp sự cố trong 24 giờ qua.</span>
      </div>
    );
  }
  return (
    <>
      <ul aria-label="Danh sách sự cố" className={`${classes.list} ${classes.incidents}`}>
        {incidents.map((i, index) => {
          // Câu dễ hiểu theo mã lỗi của khâu, giống câu người dùng thấy trên trang của họ.
          const f = friendlyError(new ApiError({ status: 500, code: i.error_code, message: '' }));
          return (
            <li
              key={i.job_id}
              className={`${classes.incident} ${classes.fade}`}
              style={{
                animationDelay: `calc(var(--vd-motion-k) * ${200 + index * 70}ms)`,
              }}
            >
              <span aria-hidden="true" className={classes.incidentIcon}>
                <IconAlertCircle size={18} />
              </span>
              <div className={classes.incidentBody}>
                <strong className={classes.incidentWhat}>
                  “{i.title}” của {i.user}
                </strong>
                <span className={classes.incidentProblem}>{f.title}</span>
                <span className={classes.muted}>{f.text}</span>
                <span className={classes.incidentRefund}>
                  {i.refunded_credits > 0 ? (
                    <span className={classes.pill} data-tone="ok">
                      Đã hoàn {formatCredits(i.refunded_credits)}
                    </span>
                  ) : (
                    <span className={classes.pill} data-tone="off">
                      Không có credit cần hoàn
                    </span>
                  )}
                </span>
              </div>
            </li>
          );
        })}
      </ul>
      <TechDetails lines={incidents.map((i) => `${i.job_id} · ${i.title}: ${i.error_code}`)} />
    </>
  );
}

import { Button } from '@mantine/core';

import type { HealthResponse, StatsIncident, SystemStatus } from '@/api/adminSystem';
import { ApiError } from '@/api/client';
import { IconAlertCircle, IconCheckCircle, IconWarning } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { friendlyError } from '@/shared/errors';
import { formatCredits } from '@/shared/format';

import { TechDetails } from '../TechDetails';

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
      <IconCheckCircle size={24} />
    ) : overall.tone === 'warn' ? (
      <IconWarning size={24} />
    ) : (
      <IconAlertCircle size={24} />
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
      <section aria-labelledby="overall-title" className={`${classes.card} ${classes.wide}`} data-tone={overall.tone}>
        <div className={classes.overallHead}>
          <span aria-hidden="true" className={classes.overallIcon} data-tone={overall.tone}>
            {icon}
          </span>
          <div>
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
                <Button size="sm" onClick={onRecheck} loading={checking}>
                  Kiểm tra lại ngay
                </Button>
                {checkedNote ? <span role="status">{checkedNote}</span> : null}
              </div>
            ) : null}
          </div>
        </div>
        <h3 className={classes.h3}>Ảnh hưởng tới người dùng</h3>
        <ul className={classes.list}>
          {overall.impact.map((m) => (
            <li key={m.label} className={classes.impact}>
              <span aria-hidden="true" className={classes.dot} data-tone={m.tone} />
              <span className={classes.impactText}>
                <span>{m.label}</span>
                <span className={classes.impactWord} data-tone={m.tone}>
                  {m.word}
                </span>
              </span>
            </li>
          ))}
        </ul>
        <h3 className={classes.h3}>Từng phần của hệ thống</h3>
        <ul aria-label="Từng phần của hệ thống" className={`${classes.list} ${classes.checks}`}>
          {overall.checks.map((c) => (
            <li key={c.name} className={classes.check} data-tone={c.tone}>
              <span className={classes.checkName}>{c.name}</span>
              <span className={classes.checkWord}>
                <span aria-hidden="true" className={classes.dot} data-tone={c.tone} />
                {c.word}
              </span>
              <span className={classes.muted}>{c.note}</span>
            </li>
          ))}
        </ul>
        <TechDetails lines={tech} />
      </section>

      <section aria-labelledby="incident-title" className={classes.card}>
        <h2 id="incident-title" className={classes.h2}>
          Sự cố gần đây
        </h2>
        <IncidentList incidents={incidents} error={incidentsError} />
      </section>
    </div>
  );
}

function IncidentList({ incidents, error }: { incidents: StatsIncident[] | null; error: boolean }) {
  if (!incidents) {
    return error ? (
      <p className={classes.sub}>Chưa tải được danh sách sự cố. Trang sẽ thử lại ở lần cập nhật sau.</p>
    ) : (
      <LoadingState variant="inline" label="Đang tải sự cố…" />
    );
  }
  if (incidents.length === 0) {
    return <p className={classes.sub}>Không có video nào gặp sự cố trong 24 giờ qua.</p>;
  }
  return (
    <>
      <ul aria-label="Danh sách sự cố" className={classes.list}>
        {incidents.map((i) => {
          // Câu dễ hiểu theo mã lỗi của khâu, giống câu người dùng thấy trên trang của họ.
          const f = friendlyError(new ApiError({ status: 500, code: i.error_code, message: '' }));
          return (
            <li key={i.job_id} className={classes.incident}>
              <span aria-hidden="true" className={classes.incidentIcon}>
                <IconAlertCircle size={18} />
              </span>
              <div>
                <div className={classes.incidentWhat}>
                  “{i.title}” của {i.user}
                </div>
                <div className={classes.incidentProblem}>{f.title}</div>
                <div className={classes.muted}>{f.text}</div>
                <div className={classes.incidentMeta}>
                  <span>
                    {i.refunded_credits > 0 ? `Đã hoàn ${formatCredits(i.refunded_credits)}` : 'Không có credit cần hoàn'}
                  </span>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
      <TechDetails lines={incidents.map((i) => `${i.job_id} · ${i.title}: ${i.error_code}`)} />
    </>
  );
}

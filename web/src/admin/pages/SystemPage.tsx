import { Loader, Tabs } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import {
  adminCapabilitiesQuery,
  adminHealthQuery,
  adminStatsQuery,
  SYSTEM_REFRESH_MS,
  systemStatusQuery,
} from '@/api/adminSystem';
import { ErrorState } from '@/shared/components/ErrorState';
import { useNow } from '@/shared/hooks/useNow';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';
import { EnginesPanel } from '../components/System/EnginesPanel';
import { LOAD_HISTORY, MachinePanel } from '../components/System/MachinePanel';
import { OverviewPanel } from '../components/System/OverviewPanel';
import { QueuePanel } from '../components/System/QueuePanel';
import { RefreshControls } from '../components/System/RefreshControls';
import { StoragePanel } from '../components/System/StoragePanel';
import classes from '../components/System/System.module.css';
import { cpuState, diskLow, engineRows, formatClock, gpuState, overallState } from '../components/System/systemModel';

const TABS = [
  { key: 'overview', label: 'Tổng quan' },
  { key: 'machine', label: 'Máy xử lý' },
  { key: 'queue', label: 'Hàng chờ' },
  { key: 'engines', label: 'Bộ giọng và công cụ' },
  { key: 'storage', label: 'Lưu trữ' },
] as const;
type TabKey = (typeof TABS)[number]['key'];

function isTab(value: string | null): value is TabKey {
  return TABS.some((t) => t.key === value);
}

const PERIOD_S = SYSTEM_REFRESH_MS / 1000;

/**
 * /admin/system — Hệ thống (F39, F40, F42, F64): máy xử lý, hàng chờ, bộ giọng và công cụ, lưu trữ, tự làm mới; tab Lưu trữ có Dọn video cũ (artboard AdminSystemGold.dc.html).
 */
export function SystemPage() {
  usePageTitle('Hệ thống');
  const [params, setParams] = useSearchParams();
  const rawTab = params.get('tab');
  const tab: TabKey = isTab(rawTab) ? rawTab : 'overview';
  const [paused, setPaused] = useState(false);
  const [checkedNote, setCheckedNote] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const interval = paused ? false : SYSTEM_REFRESH_MS;

  const status = useQuery({ ...systemStatusQuery(), refetchInterval: interval, refetchIntervalInBackground: false });
  const health = useQuery({ ...adminHealthQuery(), refetchInterval: interval });
  const caps = useQuery(adminCapabilitiesQuery());
  const stats = useQuery({ ...adminStatsQuery(), refetchInterval: paused ? false : 60_000 });
  const now = useNow(1000);

  // Lịch sử mức bận: thêm một điểm mỗi lần /system/status trả số mới (cập nhật trong lúc vẽ theo
  // dataUpdatedAt, không dùng effect).
  const [load, setLoad] = useState<{ at: number; values: number[] }>({ at: 0, values: [] });
  if (status.data && status.dataUpdatedAt !== load.at) {
    const g = status.data.gpu;
    const fresh = g.online && g.utilization_percent !== null;
    setLoad({
      at: status.dataUpdatedAt,
      values: fresh ? [...load.values, g.utilization_percent ?? 0].slice(-LOAD_HISTORY) : load.values,
    });
  }

  const data = status.data ?? null;
  const healthData = health.data ?? null;
  const overall = overallState(data, healthData, now);
  const gpu = data ? gpuState(data, now) : 'never';
  const cpu = data ? cpuState(data, now) : 'never';
  const low = diskLow(data, healthData);
  const lastUpdate = Math.max(status.dataUpdatedAt, status.errorUpdatedAt);
  const secondsLeft = lastUpdate
    ? Math.max(0, Math.min(PERIOD_S, Math.ceil((lastUpdate + SYSTEM_REFRESH_MS - now) / 1000)))
    : PERIOD_S;
  const lastFailed = status.errorUpdatedAt > status.dataUpdatedAt;
  const updatedLabel = lastFailed
    ? `Kiểm tra lúc ${formatClock(status.errorUpdatedAt)}, chưa kết nối được máy chủ`
    : gpu === 'down' && status.dataUpdatedAt
      ? `Kiểm tra lúc ${formatClock(status.dataUpdatedAt)}, chưa kết nối được máy xử lý chính`
      : status.dataUpdatedAt
        ? `Cập nhật lúc ${formatClock(status.dataUpdatedAt)}`
        : 'Đang tải lần đầu';

  const refreshAll = async () => {
    await Promise.all([status.refetch(), health.refetch()]);
  };
  const recheck = async () => {
    setChecking(true);
    try {
      const [s, h] = await Promise.all([status.refetch(), health.refetch()]);
      const at = formatClock(new Date());
      const next = overallState(s.data ?? null, h.data ?? null, Date.now());
      const tail = paused
        ? 'Tự cập nhật đang tạm dừng, bạn bấm “Tiếp tục tự cập nhật” ở đầu trang để trang tự theo dõi.'
        : `Trang tiếp tục tự kiểm tra ${PERIOD_S} giây một lần.`;
      setCheckedNote(
        next.tone === 'ok'
          ? `Đã kiểm tra lại lúc ${at}: mọi thứ đã hoạt động bình thường.`
          : `Đã kiểm tra lại lúc ${at}: ${next.title.charAt(0).toLocaleLowerCase('vi')}${next.title.slice(1)}. ${tail}`,
      );
    } finally {
      setChecking(false);
    }
  };

  const pick = (value: string | null) => {
    if (!isTab(value)) return;
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value === 'overview') next.delete('tab');
        else next.set('tab', value);
        return next;
      },
      { replace: true },
    );
  };

  const header = (
    <AdminPageHeader
      title="Hệ thống"
      actions={
        <RefreshControls
          paused={paused}
          secondsLeft={secondsLeft}
          periodSeconds={PERIOD_S}
          updatedLabel={updatedLabel}
          updatedTone={lastFailed || gpu === 'down' ? 'down' : 'normal'}
          refreshing={status.isFetching && !status.isLoading}
          onTogglePause={() => setPaused((p) => !p)}
          onRefresh={() => void refreshAll()}
        />
      }
    />
  );

  if (!data) {
    return (
      <>
        {header}
        {status.error ? (
          <ErrorState error={status.error} onRetry={() => void refreshAll()} />
        ) : (
          <div role="status" className={`${classes.card} ${classes.loading}`}>
            <span className={classes.loadingLabel}>
              <Loader size={22} />
              Đang đọc trạng thái hệ thống…
            </span>
            <span aria-hidden="true" className="vd-skeleton" style={{ height: 50, width: 620, maxWidth: '100%' }} />
            <div aria-hidden="true" className={classes.row}>
              <span className="vd-skeleton" style={{ height: 420, borderRadius: 20 }} />
              <span className="vd-skeleton" style={{ height: 300, borderRadius: 20 }} />
            </div>
          </div>
        )}
      </>
    );
  }

  const trouble = overall.gpuTrouble;
  return (
    <>
      {header}
      {lastFailed ? (
        <div className={`${classes.pageNote} ${classes.fade}`}>
          <ErrorState
            variant="inline"
            error={status.error}
            title="Chưa cập nhật được trạng thái mới"
            description="Số liệu dưới đây là của lần cập nhật trước. Trang sẽ tự thử lại."
          />
        </div>
      ) : null}
      <Tabs value={tab} onChange={pick} keepMounted={false}>
        <div
          className={`${classes.tabsScroll} ${classes.fade}`}
          style={{ animationDelay: 'calc(var(--vd-motion-k) * 60ms)' }}
        >
          <Tabs.List aria-label="Các phần của trang Hệ thống">
            {TABS.map((t) => {
              const flagged = trouble !== null && (t.key === 'machine' || t.key === 'queue');
              return (
                <Tabs.Tab key={t.key} value={t.key}>
                  {t.label}
                  {flagged ? (
                    <>
                      <span
                        aria-hidden="true"
                        className={`${classes.dot} ${classes.tabDot}`}
                        data-tone={trouble === 'slow' ? 'warn' : 'down'}
                        data-size="sm"
                      />
                      <span className="vd-sr-only">{trouble === 'slow' ? ', đang chậm' : ', có sự cố'}</span>
                    </>
                  ) : null}
                </Tabs.Tab>
              );
            })}
          </Tabs.List>
        </div>
        <Tabs.Panel value="overview">
          <OverviewPanel
            overall={overall}
            status={data}
            health={healthData}
            incidents={stats.data?.incidents ?? null}
            incidentsError={Boolean(stats.error)}
            checkedNote={overall.tone === 'ok' ? null : checkedNote}
            checking={checking}
            onRecheck={() => void recheck()}
          />
        </Tabs.Panel>
        <Tabs.Panel value="machine">
          <MachinePanel status={data} now={now} history={load.values} gpu={gpu} cpu={cpu} />
        </Tabs.Panel>
        <Tabs.Panel value="queue">
          <QueuePanel status={data} gpu={gpu} maxActive={caps.data?.limits.max_active_jobs ?? null} />
        </Tabs.Panel>
        <Tabs.Panel value="engines">
          <EnginesPanel rows={engineRows(caps.data ?? null, data)} complete={Boolean(caps.data)} gpu={gpu} />
        </Tabs.Panel>
        <Tabs.Panel value="storage">
          <StoragePanel status={data} low={low} />
        </Tabs.Panel>
      </Tabs>
    </>
  );
}

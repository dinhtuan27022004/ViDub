import { Button, Loader, Tabs } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import { mosResultsQuery, mosSetsQuery } from '@/api/adminEval';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconHeadphones, IconRefresh } from '@/shared/components/icons';
import { formatTime } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';
import { Badge } from '../components/Eval/Badge';
import classes from '../components/Eval/Eval.module.css';
import { defaultSet } from '../components/Eval/evalModel';
import { ReadingPanel } from '../components/Eval/ReadingPanel';
import { ResultsPanel } from '../components/Eval/ResultsPanel';
import { SharePanel } from '../components/Eval/SharePanel';
import { SurveyOverview, SurveyStatus } from '../components/Eval/SurveyOverview';
import { VoicesPanel } from '../components/Eval/VoicesPanel';
import { TechDetails } from '../components/TechDetails';

const TABS = [
  { key: 'overview', label: 'Tổng quan' },
  { key: 'share', label: 'Chia sẻ link' },
  { key: 'results', label: 'Kết quả' },
  { key: 'reading', label: 'Đọc kết quả' },
  { key: 'voices', label: 'Giọng và người nghe' },
] as const;
type TabKey = (typeof TABS)[number]['key'];

function isTab(value: string | null): value is TabKey {
  return TABS.some((t) => t.key === value);
}

const STEPS = [
  { title: 'Nhóm tạo khảo sát', text: 'Chọn các câu thoại và những giọng cần so sánh.' },
  { title: 'Bạn gửi link', text: 'Mời người nghe đeo tai nghe và chấm từng đoạn.' },
  { title: 'Xem kết quả', text: 'Điểm trung bình của từng giọng hiện ngay tại đây.' },
];

/**
 * /admin/eval — Khảo sát chất lượng (F36, F38, F64): các bộ khảo sát, chia sẻ link, kết quả theo câu hỏi, tải CSV, xoá lượt trả lời theo mã (artboard AdminEvalGold.dc.html).
 */
export function MosResultsPage() {
  usePageTitle('Khảo sát chất lượng');
  const [params, setParams] = useSearchParams();
  const rawTab = params.get('tab');
  const tab: TabKey = isTab(rawTab) ? rawTab : 'overview';
  const sets = useQuery(mosSetsQuery());
  const [recheckedAt, setRecheckedAt] = useState<string | null>(null);

  const list = sets.data?.items ?? [];
  const wanted = params.get('set');
  const selected = list.find((s) => s.id === wanted) ?? defaultSet(list);
  const results = useQuery({ ...mosResultsQuery(selected?.id ?? ''), enabled: selected !== null });

  const update = (change: { tab?: TabKey; set?: string }) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (change.tab !== undefined) {
          if (change.tab === 'overview') next.delete('tab');
          else next.set('tab', change.tab);
        }
        if (change.set !== undefined) next.set('set', change.set);
        return next;
      },
      { replace: true },
    );
  };

  const openCount = list.filter((s) => s.status === 'open').length;
  const header = (
    <AdminPageHeader
      title="Khảo sát chất lượng"
      actions={
        list.length > 0 ? (
          <Badge tone="info" className={`${classes.headPill} vd-num`}>
            {list.length} khảo sát · {openCount} đang mở
          </Badge>
        ) : null
      }
    />
  );

  if (!sets.data) {
    return (
      <>
        {header}
        {sets.error ? (
          <ErrorState error={sets.error} onRetry={() => void sets.refetch()} />
        ) : (
          <div role="status" className={`${classes.card} ${classes.loading}`}>
            <span className={classes.loadingLabel}>
              <Loader size={22} />
              Đang tải các khảo sát…
            </span>
            <span aria-hidden="true" className="vd-skeleton" style={{ height: 50, width: 640, maxWidth: '100%' }} />
            <div aria-hidden="true" className={classes.erow}>
              <span className="vd-skeleton" style={{ height: 360, borderRadius: 20 }} />
              <span className="vd-skeleton" style={{ height: 460, borderRadius: 20 }} />
            </div>
          </div>
        )}
      </>
    );
  }

  if (!selected) {
    return (
      <>
        {header}
        <section aria-labelledby="empty-title" className={`${classes.card} ${classes.empty} ${classes.fade}`}>
          <span aria-hidden="true" className={classes.emptyIcon}>
            <IconHeadphones size={34} />
          </span>
          <h2 id="empty-title" className={classes.h2Big}>
            Chưa có khảo sát nào
          </h2>
          <p className={`${classes.sub} ${classes.emptyText}`}>
            Nhóm phát triển chuẩn bị khảo sát từ các đoạn lồng tiếng mẫu của từng giọng. Khi có khảo sát mới, nó sẽ hiện
            ở đây để bạn gửi link cho người nghe.
          </p>
          <ol className={classes.steps}>
            {STEPS.map((s, i) => (
              <li
                key={s.title}
                className={`${classes.step} ${classes.fade}`}
                style={{ animationDelay: `calc(var(--vd-motion-k) * ${120 + i * 80}ms)` }}
              >
                <span aria-hidden="true" className={classes.stepNo}>
                  {i + 1}
                </span>
                <span className={classes.stepText}>
                  <span className={classes.stepTitle}>{s.title}</span>
                  <span className={classes.muted}>{s.text}</span>
                </span>
              </li>
            ))}
          </ol>
          <Button
            variant="default"
            className={classes.btnStrong}
            mt={8}
            leftSection={<IconRefresh size={16} />}
            loading={sets.isFetching}
            onClick={() => {
              void sets.refetch().then(() => setRecheckedAt(formatTime(new Date())));
            }}
          >
            Kiểm tra lại
          </Button>
          <span role="status" className={classes.muted}>
            {recheckedAt ? `Đã kiểm tra lại lúc ${recheckedAt}, vẫn chưa có khảo sát nào.` : ''}
          </span>
          <TechDetails
            lines={[
              'GET /api/v1/eval/mos/sets → []',
              'python -m dubcore.bench run --suite mos --presets default,indextts25_vi,f5tts_vi,mms_tts_vie --modes 1,2,3',
              'python -m app.eval.build_mos_set',
              'Audio chuẩn hoá −16 LUFS, chép sang /data/eval/mos/{set_id}/ · web không có API tạo bộ',
            ]}
          />
        </section>
      </>
    );
  }

  const retryResults = () => void results.refetch();
  return (
    <>
      {header}
      <Tabs value={tab} onChange={(v) => isTab(v) && update({ tab: v })} keepMounted={false}>
        <div
          className={`${classes.tabsBar} ${classes.fade}`}
          style={{ animationDelay: 'calc(var(--vd-motion-k) * 60ms)' }}
        >
          <Tabs.List aria-label="Các phần của khảo sát">
            {TABS.map((t) => (
              <Tabs.Tab key={t.key} value={t.key}>
                {t.label}
              </Tabs.Tab>
            ))}
          </Tabs.List>
          <span className={classes.viewing}>
            Đang xem <span className={classes.viewingName}>{selected.name}</span>
            <SurveyStatus set={selected} />
          </span>
        </div>
        <Tabs.Panel value="overview">
          <SurveyOverview
            sets={list}
            selected={selected}
            onSelect={(id) => update({ set: id })}
            onShare={() => update({ tab: 'share' })}
          />
        </Tabs.Panel>
        <Tabs.Panel value="share">
          <SharePanel set={selected} />
        </Tabs.Panel>
        <Tabs.Panel value="results">
          <ResultsPanel set={selected} results={results.data} error={results.error} onRetry={retryResults} />
        </Tabs.Panel>
        <Tabs.Panel value="reading">
          <ReadingPanel results={results.data} error={results.error} onRetry={retryResults} />
        </Tabs.Panel>
        <Tabs.Panel value="voices">
          <VoicesPanel set={selected} />
        </Tabs.Panel>
      </Tabs>
    </>
  );
}

import { Button, Tabs } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import { mosResultsQuery, mosSetsQuery } from '@/api/adminEval';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconHeadphones, IconRefresh } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { formatTime } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';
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
 * /admin/eval — Khảo sát chất lượng (F36, F38, F64): các bộ khảo sát, chia sẻ link, kết quả theo câu hỏi, tải CSV, xoá lượt trả lời theo mã (prototype Eval.dc.html).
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
          <span className={classes.pill} data-tone="info">
            {list.length} khảo sát · {openCount} đang mở
          </span>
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
          <LoadingState label="Đang tải các khảo sát…" />
        )}
      </>
    );
  }

  if (!selected) {
    return (
      <>
        {header}
        <EmptyState
          icon={<IconHeadphones size={24} />}
          title="Chưa có khảo sát nào"
          description="Nhóm phát triển chuẩn bị khảo sát từ các đoạn lồng tiếng mẫu của từng giọng. Khi có khảo sát mới, nó sẽ hiện ở đây để bạn gửi link cho người nghe."
          actions={
            <Button
              variant="default"
              leftSection={<IconRefresh size={16} />}
              loading={sets.isFetching}
              onClick={() => {
                void sets.refetch().then(() => setRecheckedAt(formatTime(new Date())));
              }}
            >
              Kiểm tra lại
            </Button>
          }
          footnote={
            <span role="status">
              {recheckedAt ? `Đã kiểm tra lại lúc ${recheckedAt}, vẫn chưa có khảo sát nào.` : ''}
            </span>
          }
        >
          <ol className={classes.steps}>
            {STEPS.map((s, i) => (
              <li key={s.title} className={classes.step}>
                <span aria-hidden="true" className={classes.stepNo}>
                  {i + 1}
                </span>
                <span className={classes.stepText}>
                  <span className={classes.stepTitle}>{s.title}</span>
                  <span>{s.text}</span>
                </span>
              </li>
            ))}
          </ol>
          <TechDetails
            lines={[
              'GET /api/v1/eval/mos/sets → []',
              'python -m dubcore.bench run --suite mos --presets default,indextts25_vi,f5tts_vi,mms_tts_vie --modes 1,2,3',
              'python -m app.eval.build_mos_set',
              'Audio chuẩn hoá −16 LUFS, chép sang /data/eval/mos/{set_id}/ · web không có API tạo bộ',
            ]}
          />
        </EmptyState>
      </>
    );
  }

  const retryResults = () => void results.refetch();
  return (
    <>
      {header}
      <Tabs value={tab} onChange={(v) => isTab(v) && update({ tab: v })} keepMounted={false}>
        <div className={classes.tabsBar}>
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
        <Tabs.Panel value="overview" pt={16}>
          <SurveyOverview
            sets={list}
            selected={selected}
            onSelect={(id) => update({ set: id })}
            onShare={() => update({ tab: 'share' })}
          />
        </Tabs.Panel>
        <Tabs.Panel value="share" pt={16}>
          <SharePanel set={selected} />
        </Tabs.Panel>
        <Tabs.Panel value="results" pt={16}>
          <ResultsPanel set={selected} results={results.data} error={results.error} onRetry={retryResults} />
        </Tabs.Panel>
        <Tabs.Panel value="reading" pt={16}>
          <ReadingPanel results={results.data} error={results.error} onRetry={retryResults} />
        </Tabs.Panel>
        <Tabs.Panel value="voices" pt={16}>
          <VoicesPanel set={selected} />
        </Tabs.Panel>
      </Tabs>
    </>
  );
}

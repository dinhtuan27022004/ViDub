import { Button, CloseButton } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { capabilitiesQuery, voicesQuery, type Voice } from '@/api/voices';
import { IconPlus } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import { PageContainer } from '../components/PageContainer';
import { AddVoicePanel } from '../components/Voices/AddVoicePanel';
import { AudioPlayerProvider } from '../components/Voices/AudioPlayerProvider';
import { SlideTabs } from '../components/Voices/SlideTabs';
import { VoiceLibrary } from '../components/Voices/VoiceLibrary';
import { VoicePreviewPanel } from '../components/Voices/VoicePreviewPanel';
import classes from '../components/Voices/Voices.module.css';
import { DEFAULT_LIBRARY_VIEW, sampleSecondsRange, type LibraryView } from '../components/Voices/voiceLogic';

type VoicesTab = 'list' | 'test' | 'add';
const TABS: readonly VoicesTab[] = ['list', 'test', 'add'];

/** Khoá localStorage: người dùng đã đóng banner hướng dẫn. */
const HINT_KEY = 'vidub.voices.hintClosed';

function readHintClosed(): boolean {
  try {
    return window.localStorage.getItem(HINT_KEY) === '1';
  } catch {
    return false;
  }
}

function writeHintClosed(): void {
  try {
    window.localStorage.setItem(HINT_KEY, '1');
  } catch {
    // Trình duyệt chặn lưu trữ: banner hiện lại ở lần sau, không sao.
  }
}

/**
 * /voices — Giọng đọc (F23, F24): giọng có sẵn và giọng của bạn, nghe, tìm, đổi tên, xoá, nghe thử câu tự nhập;
 * thêm giọng qua 3 bước (VoicesGold.dc.html). Tab chọn qua ?tab=list|test|add.
 */
export function VoicesPage() {
  usePageTitle('Giọng đọc');
  const [params, setParams] = useSearchParams();
  const rawTab = params.get('tab');
  const tab: VoicesTab = TABS.includes(rawTab as VoicesTab) ? (rawTab as VoicesTab) : 'list';
  const voices = useQuery(voicesQuery());
  const caps = useQuery(capabilitiesQuery());
  const [view, setView] = useState<LibraryView>(DEFAULT_LIBRARY_VIEW);
  const [previewVoiceId, setPreviewVoiceId] = useState<string | null>(null);
  const [newIds, setNewIds] = useState<ReadonlySet<string>>(new Set());
  const [hintOpen, setHintOpen] = useState(() => !readHintClosed());

  const list: readonly Voice[] = voices.data?.items ?? [];

  const goTab = (next: VoicesTab) => {
    setParams(
      (old) => {
        const p = new URLSearchParams(old);
        if (next === 'list') p.delete('tab');
        else p.set('tab', next);
        return p;
      },
      { replace: true },
    );
  };

  const tryVoice = (voiceId: string) => {
    setPreviewVoiceId(voiceId);
    goTab('test');
  };

  const tabOptions = [
    {
      value: 'list' as const,
      label: 'Danh sách giọng',
      count: voices.data ? list.length : undefined,
      id: 'tab-list',
      controls: 'panel-list',
    },
    { value: 'test' as const, label: 'Nghe thử', id: 'tab-test', controls: 'panel-test' },
    { value: 'add' as const, label: 'Thêm giọng', id: 'tab-add', controls: 'panel-add' },
  ];

  return (
    <AudioPlayerProvider>
      <PageContainer className={classes.page}>
        <div className={classes.pageHead}>
          <div className={`${classes.pageTitleWrap} vd-fade-up`}>
            <span aria-hidden="true" className={classes.pageIcon}>
              <svg width="34" height="26" viewBox="0 0 34 26">
                {[0, 7.5, 15, 22.5, 30].map((x, i) => (
                  <rect
                    key={x}
                    className={classes.pageIconBar}
                    x={x}
                    y="0"
                    width="4"
                    height="26"
                    rx="2"
                    style={{ animationDelay: `${[0, -0.3, -0.6, -0.15, -0.45][i] ?? 0}s` }}
                  />
                ))}
              </svg>
            </span>
            <h1 className={classes.pageTitle}>Giọng đọc</h1>
          </div>
          <div className={`${classes.pageActions} vd-fade-up`}>
            <Button variant="default" size="lg" onClick={() => goTab('test')}>
              Nghe thử với câu của bạn
            </Button>
            <Button size="lg" leftSection={<IconPlus size={20} strokeWidth={2.6} />} onClick={() => goTab('add')}>
              Thêm giọng của bạn
            </Button>
          </div>
        </div>

        <SlideTabs kind="tab" size="big" aria-label="Giọng đọc" options={tabOptions} value={tab} onChange={goTab} />

        {tab === 'list' ? (
          <div role="tabpanel" id="panel-list" aria-labelledby="tab-list" className={classes.panel}>
            {hintOpen ? (
              <Notice
                tone="info"
                title="Giọng ở đây dùng cho nhân vật trong video của bạn"
                className="vd-fade-up"
                actions={
                  <CloseButton
                    aria-label="Đóng thông báo"
                    size="lg"
                    onClick={() => {
                      setHintOpen(false);
                      writeHintClosed();
                    }}
                  />
                }
              >
                Ở trang Thông tin nhân vật của một video, bấm “Chọn một giọng có sẵn” cho nhân vật rồi chọn giọng bạn
                thích. Nhân vật sẽ đọc lời tiếng Việt bằng giọng đó. <Link to={paths.jobs}>Mở Dự án của tôi</Link>
              </Notice>
            ) : null}
            <VoiceLibrary
              voices={list}
              loading={voices.isPending}
              error={voices.error}
              onRetry={() => void voices.refetch()}
              view={view}
              onViewChange={(patch) => setView((old) => ({ ...old, ...patch }))}
              newIds={newIds}
              onTry={tryVoice}
              onOpenAdd={() => goTab('add')}
            />
          </div>
        ) : null}

        {tab === 'test' ? (
          <div role="tabpanel" id="panel-test" aria-labelledby="tab-test" className={classes.panel}>
            <VoicePreviewPanel
              voices={list}
              voiceId={previewVoiceId}
              onVoiceChange={setPreviewVoiceId}
              capabilities={caps.data}
            />
          </div>
        ) : null}

        {tab === 'add' ? (
          <div role="tabpanel" id="panel-add" aria-labelledby="tab-add" className={classes.panel}>
            <AddVoicePanel
              sampleRange={sampleSecondsRange(caps.data)}
              onAdded={(voice) => {
                setNewIds((old) => new Set(old).add(voice.id));
                setView({ ...DEFAULT_LIBRARY_VIEW, group: 'own' });
              }}
              onOpenOwnList={() => {
                setView({ ...DEFAULT_LIBRARY_VIEW, group: 'own' });
                goTab('list');
              }}
              onTryVoice={tryVoice}
            />
          </div>
        ) : null}
      </PageContainer>
    </AudioPlayerProvider>
  );
}

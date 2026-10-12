import { Button, CloseButton, Tabs } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { capabilitiesQuery, voicesQuery, type Voice } from '@/api/voices';
import { IconPlus } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import { PageContainer, PageHeader } from '../components/PageContainer';
import { AddVoicePanel } from '../components/Voices/AddVoicePanel';
import { AudioPlayerProvider } from '../components/Voices/AudioPlayerProvider';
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
 * thêm giọng qua 3 bước (prototype Voices.dc.html). Tab chọn qua ?tab=list|test|add.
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

  return (
    <AudioPlayerProvider>
      <PageContainer>
        <PageHeader
          title="Giọng đọc"
          actions={
            <>
              <Button variant="default" onClick={() => goTab('test')}>
                Nghe thử với câu của bạn
              </Button>
              <Button leftSection={<IconPlus size={18} />} onClick={() => goTab('add')}>
                Thêm giọng của bạn
              </Button>
            </>
          }
        />

        <Tabs value={tab} onChange={(value) => goTab((value as VoicesTab | null) ?? 'list')} keepMounted={false}>
          <Tabs.List aria-label="Giọng đọc" className={classes.tabs}>
            <Tabs.Tab
              value="list"
              rightSection={voices.data ? <span className={classes.tabCount}>{list.length}</span> : undefined}
            >
              Danh sách giọng
            </Tabs.Tab>
            <Tabs.Tab value="test">Nghe thử</Tabs.Tab>
            <Tabs.Tab value="add">Thêm giọng</Tabs.Tab>
          </Tabs.List>

          <Tabs.Panel value="list">
            {hintOpen ? (
              <Notice
                tone="info"
                title="Giọng ở đây dùng cho nhân vật trong video của bạn"
                className={classes.hint}
                actions={
                  <CloseButton
                    aria-label="Đóng thông báo"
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
          </Tabs.Panel>

          <Tabs.Panel value="test">
            <VoicePreviewPanel
              voices={list}
              voiceId={previewVoiceId}
              onVoiceChange={setPreviewVoiceId}
              capabilities={caps.data}
            />
          </Tabs.Panel>

          <Tabs.Panel value="add">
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
          </Tabs.Panel>
        </Tabs>
      </PageContainer>
    </AudioPlayerProvider>
  );
}

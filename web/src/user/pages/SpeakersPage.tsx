import { Button } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';

import { hasErrorCode, isApiError } from '@/api/client';
import { jobQuery, segmentsQuery, speakersQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import {
  capabilitiesQuery,
  confirmSpeakers,
  patchSpeaker,
  putSpeakerInCache,
  voicePickerQuery,
  type SpeakerMergeResponse,
} from '@/api/speakers';
import { taskErrorAsApiError, taskPollingQuery } from '@/api/tasks';
import type { Job, Speaker, Task } from '@/api/types';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconArrowRight, IconClose, IconUsers } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import { JobHeader } from '../components/JobHeader';
import { journeyProgress } from '../components/journey';
import { JourneyBar } from '../components/JourneyBar';
import { PageContainer } from '../components/PageContainer';
import { addressProcessing } from '../components/processing';
import { ProcessingDialog } from '../components/ProcessingDialog';
import { AudioChannelProvider } from '../components/Speakers/AudioChannel';
import { useAudioChannel } from '../components/Speakers/audioChannel';
import { SpeakerPanel } from '../components/Speakers/SpeakerPanel';
import {
  confirmPayload,
  draftOf,
  effectiveName,
  isDirty,
  joinWords,
  missingVoiceIds,
  patchPayload,
  speechShares,
  voiceUse,
  type SpeakerDraft,
} from '../components/Speakers/speakerModel';
import classes from '../components/Speakers/Speakers.module.css';
import { SpeakerSummary } from '../components/Speakers/SpeakerSummary';
import { SpeakerTabs } from '../components/Speakers/SpeakerTabs';

/** Video đang chạy (xếp hàng hoặc đang xử lý): PATCH speaker trả 409 JOB_NOT_REVIEWABLE nên khoá sửa. */
function isBusy(job: Job | undefined): boolean {
  return job?.status === 'queued' || job?.status === 'running';
}

function CloseButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className={classes.closeButton} aria-label={label} onClick={onClick}>
      <IconClose size={18} />
    </button>
  );
}

const SKELETON_TABS = [190, 170, 170, 150];

/** Khung xương khi đang tải: dải tab, ba khối của thẻ nhân vật và thẻ Tóm tắt. */
function SpeakersSkeleton() {
  return (
    <div role="status" aria-label="Đang tải…" className={classes.layout}>
      <div className={classes.skeletonMain}>
        <div className={classes.skeletonTabs}>
          {SKELETON_TABS.map((w, i) => (
            // Danh sách cố định nên khoá theo vị trí.
            <span key={i} className="vd-skeleton" style={{ flex: 'none', width: w, height: 58, borderRadius: 12 }} />
          ))}
        </div>
        <span className="vd-skeleton" style={{ height: 120, borderRadius: 20 }} />
        <span className="vd-skeleton" style={{ height: 220, borderRadius: 20 }} />
        <span className="vd-skeleton" style={{ height: 360, borderRadius: 20 }} />
      </div>
      <div className={classes.skeletonAside}>
        <span className="vd-skeleton" style={{ display: 'block', height: 420, borderRadius: 20 }} />
      </div>
      <span className="vd-sr-only">Đang tải…</span>
    </div>
  );
}

/**
 * /jobs/:jobId/speakers — Thông tin nhân vật (F18–F22, F24, F25, F75; prototype Speakers.dc.html): mỗi nhân vật
 * một tab, tên, giọng gốc, Giọng Việt 3 chế độ, chọn đoạn mẫu, thử nghe, lưu giọng, gộp; Tóm tắt bên phải.
 * Tên và giọng là bản nháp trên trang ("Chưa lưu"); "Tiếp tục" gửi speakers/confirm rồi mở hộp "Đang chuẩn bị ma
 * trận xưng hô" theo task address_suggest và tự mở Ma trận xưng hô. Video đã qua bước này thì "Tiếp tục" lưu bằng
 * PATCH từng nhân vật rồi mở Ma trận xưng hô.
 */
export function SpeakersPage() {
  return (
    <AudioChannelProvider>
      <SpeakersContent />
    </AudioChannelProvider>
  );
}

interface ProcState {
  taskId: string | null;
}

function SpeakersContent() {
  usePageTitle('Thông tin nhân vật');
  const { jobId = '' } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { stop } = useAudioChannel();

  const job = useQuery(jobQuery(jobId));
  const speakers = useQuery(speakersQuery(jobId));
  const items = useMemo<readonly Speaker[]>(() => speakers.data?.items ?? [], [speakers.data]);
  const segments = useQuery({ ...segmentsQuery(jobId), enabled: items.length > 0 });
  const voices = useQuery(voicePickerQuery());
  const caps = useQuery(capabilitiesQuery());
  useJobEvents(jobId);

  const [drafts, setDrafts] = useState<Record<string, SpeakerDraft>>({});
  const [activeId, setActiveId] = useState<string | null>(null);
  const [focusToken, setFocusToken] = useState(0);
  const [missing, setMissing] = useState<string[] | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [mergeNote, setMergeNote] = useState<{ title: string; text: string } | null>(null);
  const [proc, setProc] = useState<ProcState | null>(null);

  const jobData = job.data;
  const adapter = caps.data?.adapters.tts.find((a) => a.name === jobData?.options.tts.adapter);
  const standardVoice = adapter ? !adapter.clone : false;
  const needsRefText = adapter?.needs_ref_text ?? false;
  const voiceLibrary = !(isApiError(voices.error) && (voices.error.status === 404 || voices.error.status === 501));
  const readOnly = isBusy(jobData);
  const voiceItems = voices.data?.items;

  const draftFor = (s: Speaker): SpeakerDraft => drafts[s.id] ?? draftOf(s);
  const nameFor = (s: Speaker): string => effectiveName(draftFor(s), s);
  const dirtyIds = items.filter((s) => isDirty(draftFor(s), s)).map((s) => s.id);
  const active = items.find((s) => s.id === activeId) ?? items[0];
  const shares = speechShares(items);

  // Rời trang khi còn thay đổi chưa lưu: trình duyệt hỏi lại.
  const hasDirty = dirtyIds.length > 0;
  useEffect(() => {
    if (!hasDirty) return undefined;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [hasDirty]);

  const selectTab = (id: string, focus = false) => {
    if (id !== active?.id)
      stop(
        items
          .filter((s) => s.id !== id)
          .flatMap((s) => [`goc:${s.id}`, `clip:${s.id}:`, `voice:${s.id}:`, `thu:${s.id}`]),
      );
    setActiveId(id);
    if (focus) setFocusToken((t) => t + 1);
  };

  const updateDraft = (speaker: Speaker, patch: Partial<SpeakerDraft>) => {
    setMissing(null);
    setActionError(null);
    setDrafts((all) => ({ ...all, [speaker.id]: { ...(all[speaker.id] ?? draftOf(speaker)), ...patch } }));
  };

  const revert = (speakerId: string) => {
    setDrafts((all) => Object.fromEntries(Object.entries(all).filter(([id]) => id !== speakerId)));
  };

  const confirm = useMutation({
    mutationFn: () => confirmSpeakers(jobId, confirmPayload(items, drafts)),
    onMutate: () => setProc({ taskId: null }),
    onSuccess: (res) => {
      setDrafts({});
      const now = new Date().toISOString();
      client.setQueryData<Task>(qk.tasks.detail(res.task.task_id), (old) => ({
        task_id: res.task.task_id,
        action: 'address_suggest',
        status: res.task.status,
        job_id: jobId,
        segment_id: null,
        result: null,
        error: null,
        eta_hint: res.task.eta_hint ?? null,
        queue_position: res.task.queue_position ?? null,
        created_at: now,
        finished_at: null,
        ...old,
      }));
      client.setQueryData<Job>(qk.jobs.detail(jobId), (old) =>
        old ? { ...old, address_matrix: res.address_matrix } : old,
      );
      void client.invalidateQueries({ queryKey: qk.jobs.speakers(jobId), exact: true });
      setProc({ taskId: res.task.task_id });
    },
    onError: (error) => {
      if (hasErrorCode(error, 'TASK_ALREADY_PENDING')) {
        const ids = error.details.task_ids;
        const first = Array.isArray(ids) && typeof ids[0] === 'string' ? ids[0] : null;
        if (first) {
          setProc({ taskId: first });
          return;
        }
      }
      setProc(null);
      if (hasErrorCode(error, 'SPEAKER_VOICE_MISSING')) {
        const list = error.details.speakers;
        setMissing(Array.isArray(list) ? list.filter((id): id is string => typeof id === 'string') : []);
        return;
      }
      if (hasErrorCode(error, 'JOB_NOT_AWAITING_SPEAKERS')) {
        void job.refetch();
      }
      setActionError(error);
    },
  });

  /** Video đã qua bước 1: lưu từng nhân vật có thay đổi bằng PATCH rồi sang Ma trận xưng hô. */
  const saveAll = useMutation({
    mutationFn: async () => {
      for (const speaker of items) {
        const draft = drafts[speaker.id];
        if (!draft || !isDirty(draft, speaker)) continue;
        const updated = await patchSpeaker(jobId, speaker.id, patchPayload(draft, speaker));
        putSpeakerInCache(client, jobId, updated);
        if (updated.affected_segments > 0) void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
        revert(speaker.id);
      }
    },
    onSuccess: () => {
      navigate(paths.jobAddress(jobId));
    },
    onError: (error) => {
      if (hasErrorCode(error, 'VOICE_NOT_FOUND')) void voices.refetch();
      setActionError(error);
    },
  });

  const onContinue = () => {
    setActionError(null);
    setMissing(null);
    if (!jobData || items.length === 0) return;
    const miss = standardVoice ? [] : missingVoiceIds(items, drafts);
    if (miss.length > 0) {
      setMissing(miss);
      return;
    }
    if (jobData.status === 'awaiting_speakers') confirm.mutate();
    else saveAll.mutate();
  };

  const task = useQuery({ ...taskPollingQuery(proc?.taskId ?? ''), enabled: Boolean(proc?.taskId) });
  const procState = addressProcessing(
    proc?.taskId ? task.data : null,
    proc?.taskId ? jobData?.address_matrix?.status : null,
  );
  const procError = proc
    ? procState.failed
      ? {
          title: 'Chưa gợi ý được cách xưng hô',
          text: task.data?.error
            ? friendlyError(taskErrorAsApiError(task.data.error)).text
            : 'Bạn thử lại sau ít phút nhé, tên và giọng nhân vật đã được lưu.',
        }
      : task.isError
        ? { title: 'Chưa xem được tiến độ', text: friendlyError(task.error).text }
        : null
    : null;

  const onMerged = (result: SpeakerMergeResponse, info: { source: string; target: string; moved: number }) => {
    for (const id of result.removed_ids) revert(id);
    setMergeNote({
      title: `Đã gộp ${info.source} vào ${info.target}`,
      text: `${info.moved} câu thoại đã chuyển sang ${info.target}, giờ ${info.target} có ${result.target.segment_count} câu. Trang Phụ đề cũng đã đổi tên người nói cho các câu này.`,
    });
    setActiveId(result.target.id);
    setFocusToken((t) => t + 1);
  };

  const busy = confirm.isPending || saveAll.isPending;
  const continueButton = (
    <Button
      rightSection={<IconArrowRight size={18} />}
      onClick={onContinue}
      loading={busy}
      disabled={!jobData || items.length === 0 || readOnly}
    >
      Tiếp tục
    </Button>
  );

  if (job.isError) {
    return (
      <PageContainer>
        <ErrorState error={job.error} onRetry={() => void job.refetch()} />
      </PageContainer>
    );
  }

  const missingNames = (missing ?? []).map((id) => {
    const s = items.find((x) => x.id === id);
    return s ? nameFor(s) : id;
  });

  return (
    <>
      <JobHeader
        title={jobData?.title ?? ''}
        journey={
          <JourneyBar jobId={jobId} current="speakers" progress={journeyProgress(jobData)} action={continueButton} />
        }
      />
      <PageContainer>
        <div className={classes.banners}>
          {standardVoice ? (
            <Notice tone="warning" title="Video này dùng “Giọng đọc chuẩn”: mọi nhân vật đọc chung một giọng">
              Giọng đọc chuẩn nhanh và rõ lời nhưng không giữ chất giọng riêng, nên bạn chưa chọn được giọng cho từng
              nhân vật.
            </Notice>
          ) : null}
          {readOnly ? (
            <Notice
              tone="info"
              title="Video đang được xử lý"
              actions={
                <Button component={Link} to={paths.job(jobId)} variant="default" size="sm">
                  Xem tiến độ
                </Button>
              }
            >
              Bạn đợi xử lý xong rồi sửa tên và giọng nhân vật nhé.
            </Notice>
          ) : null}
          {missing ? (
            <Notice
              tone="warning"
              role="alert"
              title={`${missingNames.length > 0 ? joinWords(missingNames) : 'Một nhân vật'} chưa có giọng nên chưa lưu được`}
              actions={<CloseButton label="Đóng thông báo" onClick={() => setMissing(null)} />}
            >
              Bạn chọn một giọng có sẵn cho {missing.length > 1 ? 'các nhân vật này' : 'nhân vật này'}, hoặc chuyển lại
              “Giữ giọng gốc của nhân vật”, rồi bấm lưu lần nữa. Những gì bạn đã sửa vẫn còn trên trang.
              <span className={classes.inlineLinks}>
                {missing
                  .filter((id) => items.some((s) => s.id === id))
                  .map((id, i) => (
                    <button key={id} type="button" className={classes.inlineLink} onClick={() => selectTab(id, true)}>
                      Mở {missingNames[i]}
                    </button>
                  ))}
              </span>
            </Notice>
          ) : null}
          {actionError ? (
            <ErrorState
              variant="inline"
              error={actionError}
              overrides={{
                JOB_NOT_AWAITING_SPEAKERS: {
                  title: 'Video đã qua bước này',
                  text: 'Bạn bấm Tiếp tục lần nữa để lưu tên và giọng, thay đổi được lưu ngay.',
                },
              }}
              actions={<CloseButton label="Đóng thông báo" onClick={() => setActionError(null)} />}
            />
          ) : null}
        </div>

        {speakers.isPending || job.isPending ? (
          <SpeakersSkeleton />
        ) : speakers.isError ? (
          <ErrorState error={speakers.error} onRetry={() => void speakers.refetch()} />
        ) : items.length === 0 || !active ? (
          <EmptyState
            icon={<IconUsers size={24} />}
            title="Hệ thống chưa nhận ra nhân vật"
            description="Nhân vật hiện ở đây sau bước Nhận ra nhân vật. Bạn xem tiến độ của video nhé."
            actions={
              <Button component={Link} to={paths.job(jobId)}>
                Xem tiến độ
              </Button>
            }
          />
        ) : (
          <div className={classes.layout}>
            <div className={classes.main}>
              {mergeNote ? (
                <Notice
                  tone="success"
                  title={mergeNote.title}
                  actions={<CloseButton label="Đóng thông báo gộp nhân vật" onClick={() => setMergeNote(null)} />}
                >
                  {mergeNote.text}
                </Notice>
              ) : null}
              <div className={`${classes.card} ${classes.panelCard}`}>
                <SpeakerTabs
                  items={items.map((s, index) => ({
                    id: s.id,
                    name: nameFor(s),
                    colorIndex: index,
                    dirty: dirtyIds.includes(s.id),
                  }))}
                  activeId={active.id}
                  onSelect={(id) => selectTab(id)}
                  focusToken={focusToken}
                />
                {items.map((s, index) => {
                  const draft = draftFor(s);
                  const name = nameFor(s);
                  return (
                    <SpeakerPanel
                      key={s.id}
                      jobId={jobId}
                      jobTitle={jobData?.title ?? ''}
                      sourceLang={jobData?.detected_lang ?? null}
                      speaker={s}
                      colorIndex={index}
                      name={name}
                      draft={draft}
                      dirty={dirtyIds.includes(s.id)}
                      use={voiceUse(draft, name, voiceItems, standardVoice)}
                      hidden={s.id !== active.id}
                      onDraft={(patch) => updateDraft(s, patch)}
                      onRevert={() => revert(s.id)}
                      clips={segments.data?.items
                        .filter((seg) => seg.speaker === s.id)
                        .sort((a, b) => a.start - b.start)}
                      voices={voiceItems}
                      voicesLoading={voices.isPending}
                      voicesError={voices.error}
                      onRetryVoices={() => void voices.refetch()}
                      voiceLibrary={voiceLibrary}
                      standardVoice={standardVoice}
                      needsRefText={needsRefText}
                      readOnly={readOnly}
                      others={items
                        .map((o, i) => ({ speaker: o, name: nameFor(o), colorIndex: i }))
                        .filter((o) => o.speaker.id !== s.id)}
                      savedVoice={
                        voiceItems?.find(
                          (v) =>
                            v.source.type === 'speaker' && v.source.job_id === jobId && v.source.speaker_id === s.id,
                        ) ?? null
                      }
                      onMerged={onMerged}
                    />
                  );
                })}
              </div>
            </div>
            <aside aria-label="Tóm tắt nhân vật" className={classes.aside}>
              <SpeakerSummary
                items={items.map((s, index) => {
                  const name = nameFor(s);
                  return {
                    id: s.id,
                    name,
                    colorIndex: index,
                    segmentCount: s.segment_count,
                    share: shares[s.id] ?? 0,
                    use: voiceUse(draftFor(s), name, voiceItems, standardVoice),
                  };
                })}
                onOpen={(id) => selectTab(id, true)}
              />
            </aside>
          </div>
        )}
      </PageContainer>

      <ProcessingDialog
        opened={proc !== null}
        kind="address"
        percent={procState.percent}
        activeStep={procState.activeStep}
        done={procState.done && Boolean(proc?.taskId)}
        onContinue={() => navigate(paths.jobAddress(jobId))}
        error={procError}
        errorActions={
          procState.failed ? (
            <Button onClick={() => confirm.mutate()} loading={confirm.isPending}>
              Thử lại
            </Button>
          ) : null
        }
        onClose={() => setProc(null)}
      />
    </>
  );
}

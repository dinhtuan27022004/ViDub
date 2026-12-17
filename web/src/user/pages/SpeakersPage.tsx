import { Button } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';

import { hasErrorCode, isApiError } from '@/api/client';
import { jobQuery, segmentsQuery, speakersQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import { rerunChangedSegments, rerunEstimateQuery } from '@/api/segments';
import {
  capabilitiesQuery,
  patchSpeaker,
  putSpeakerInCache,
  voicePickerQuery,
  type SpeakerEditResponse,
  type SpeakerMergeResponse,
  type SpeakerPatch,
} from '@/api/speakers';
import type { Job, Speaker } from '@/api/types';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconClose, IconUsers } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatCredits, formatNumber } from '@/shared/format';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import { JobHeader } from '../components/JobHeader';
import { PageContainer } from '../components/PageContainer';
import { AudioChannelProvider } from '../components/Speakers/AudioChannel';
import { useAudioChannel } from '../components/Speakers/audioChannel';
import { SpeakerList } from '../components/Speakers/SpeakerList';
import { SpeakerPanel } from '../components/Speakers/SpeakerPanel';
import { genderLabel, speechShares, voiceModeTitle, voiceUse } from '../components/Speakers/speakerModel';
import classes from '../components/Speakers/Speakers.module.css';
import { VideoToolbar } from '../components/VideoToolbar';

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

/** Khung xương khi đang tải: danh sách nhân vật bên trái, ba khối của thẻ nhân vật bên phải. */
function SpeakersSkeleton() {
  return (
    <div role="status" aria-label="Đang tải…" className={classes.layout}>
      <div className={classes.side}>
        <span className="vd-skeleton" style={{ display: 'block', height: 260, borderRadius: 20 }} />
      </div>
      <div className={classes.skeletonMain}>
        <span className="vd-skeleton" style={{ height: 110, borderRadius: 20 }} />
        <span className="vd-skeleton" style={{ height: 260, borderRadius: 20 }} />
        <span className="vd-skeleton" style={{ height: 320, borderRadius: 20 }} />
      </div>
      <span className="vd-sr-only">Đang tải…</span>
    </div>
  );
}

/** Thông báo sau một thay đổi: có thể kèm Hoàn tác (PATCH trả lại giá trị cũ) hoặc nút mở một nhân vật. */
interface Flash {
  title: string;
  text?: string;
  undo?: { speakerId: string; body: SpeakerPatch };
  open?: { speakerId: string; label: string };
}

/** Giá trị cũ của các trường sắp đổi, để Hoàn tác. */
function undoBody(speaker: Speaker, body: SpeakerPatch): SpeakerPatch {
  const undo: SpeakerPatch = {};
  if (body.name !== undefined) undo.name = speaker.name;
  if (body.voice_mode !== undefined) {
    undo.voice_mode = speaker.voice_mode;
    undo.voice_id = speaker.voice_mode === 'voice' ? speaker.voice_id : null;
  }
  return undo;
}

/**
 * /jobs/:jobId/speakers — Nhân vật và giọng (UC07; F18–F25, F75). Bố cục hai cột: danh sách nhân vật bên trái (tên,
 * giới tính, phần lời thoại, giọng khác mặc định), chi tiết nhân vật đang chọn bên phải (tên, Giọng Việt, nghe thử,
 * câu thoại, menu Thêm: gộp, lưu vào Giọng đọc). Mọi thay đổi được lưu ngay (PATCH từng nhân vật) kèm Hoàn tác; câu
 * đổi giọng được đánh dấu đọc lại. Khi video chưa có các thay đổi, thanh dưới trang cho Tạo lại video ngay tại đây
 * (cùng thao tác với trang video, UC09). Trang là công cụ mở từ nút Cài đặt của trang video (docs/adr/1010).
 */
export function SpeakersPage() {
  return (
    <AudioChannelProvider>
      <SpeakersContent />
    </AudioChannelProvider>
  );
}

function SpeakersContent() {
  usePageTitle('Nhân vật và giọng');
  const { jobId = '' } = useParams();
  const client = useQueryClient();
  const navigate = useNavigate();
  const { stop } = useAudioChannel();

  const job = useQuery(jobQuery(jobId));
  const speakers = useQuery(speakersQuery(jobId));
  const items = useMemo<readonly Speaker[]>(() => speakers.data?.items ?? [], [speakers.data]);
  const segments = useQuery({ ...segmentsQuery(jobId), enabled: items.length > 0 });
  const voices = useQuery(voicePickerQuery());
  const caps = useQuery(capabilitiesQuery());
  useJobEvents(jobId);

  const [activeId, setActiveId] = useState<string | null>(null);
  const [focusToken, setFocusToken] = useState(0);
  const [flash, setFlash] = useState<Flash | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);

  const jobData = job.data;
  const adapter = caps.data?.adapters.tts.find((a) => a.name === jobData?.options.tts.adapter);
  const standardVoice = adapter ? !adapter.clone : false;
  const needsRefText = adapter?.needs_ref_text ?? false;
  const voiceLibrary = !(isApiError(voices.error) && (voices.error.status === 404 || voices.error.status === 501));
  const readOnly = isBusy(jobData);
  const voiceItems = voices.data?.items;
  // Nhân vật đang chọn vừa bị bỏ (gộp, chuyển hết câu ở cửa sổ khác) thì về nhân vật đầu.
  const active = items.find((s) => s.id === activeId) ?? items[0];
  const shares = speechShares(items);

  const stale = jobData?.status === 'completed' && jobData.outputs_stale;
  const estimate = useQuery({ ...rerunEstimateQuery(jobId), enabled: stale });
  const staleCount = (segments.data?.items ?? []).filter((s) => s.tts?.stale === true).length;

  const selectSpeaker = (id: string, focus = false) => {
    if (id !== active?.id)
      stop(
        items
          .filter((s) => s.id !== id)
          .flatMap((s) => [`goc:${s.id}`, `clip:${s.id}:`, `voice:${s.id}:`, `thu:${s.id}`]),
      );
    setActiveId(id);
    if (focus) setFocusToken((t) => t + 1);
  };

  /** Lưu ngay một thay đổi; `undo` là bản ghi để hoàn tác (null khi chính nó là lần hoàn tác). */
  const save = useMutation({
    mutationFn: ({ speaker, body }: { speaker: Speaker; body: SpeakerPatch; undo: SpeakerPatch | null }) =>
      patchSpeaker(jobId, speaker.id, body),
    onMutate: () => {
      setActionError(null);
    },
    onSuccess: (updated, { body, undo }) => {
      putSpeakerInCache(client, jobId, updated);
      if (updated.affected_segments > 0) void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
      void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
      const reread =
        updated.affected_segments > 0
          ? `${formatNumber(updated.affected_segments)} câu sẽ được đọc lại bằng giọng mới khi bạn tạo lại video.`
          : undefined;
      if (!undo) {
        setFlash({ title: 'Đã hoàn tác', text: reread });
        return;
      }
      const title =
        body.voice_mode !== undefined
          ? `Đã đổi giọng của ${updated.name}: ${voiceModeTitle(updated.voice_mode).toLowerCase()}`
          : `Đã đổi tên thành ${updated.name}`;
      setFlash({ title, text: reread, undo: { speakerId: updated.id, body: undo } });
    },
    onError: (error) => {
      if (hasErrorCode(error, 'VOICE_NOT_FOUND')) void voices.refetch();
      setActionError(error);
    },
  });

  const patch = (speaker: Speaker, body: SpeakerPatch) => {
    setFlash(null);
    save.mutate({ speaker, body, undo: undoBody(speaker, body) });
  };

  const undo = (target: { speakerId: string; body: SpeakerPatch }) => {
    const speaker = items.find((s) => s.id === target.speakerId);
    if (!speaker) return;
    setFlash(null);
    save.mutate({ speaker, body: target.body, undo: null });
  };

  const rebuild = useMutation({
    mutationFn: () => rerunChangedSegments(jobId, estimate.data ? estimate.data.credits : null),
    onSuccess: () => {
      client.setQueryData<Job>(qk.jobs.detail(jobId), (old) =>
        old ? { ...old, status: 'queued', current_stage: null } : old,
      );
      void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
      void client.invalidateQueries({ queryKey: qk.jobs.lists() });
      void client.invalidateQueries({ queryKey: qk.credits.all() });
      navigate(paths.jobResult(jobId));
    },
  });

  const onMerged = (result: SpeakerMergeResponse, info: { source: string; target: string; moved: number }) => {
    setFlash({
      title: `Đã gộp ${info.source} vào ${info.target}`,
      text: `${formatNumber(info.moved)} câu thoại đã chuyển sang ${info.target}, giờ ${info.target} có ${formatNumber(result.target.segment_count)} câu.`,
    });
    setActiveId(result.target.id);
    setFocusToken((t) => t + 1);
  };

  const onMoved = (result: SpeakerEditResponse, message: string) => {
    const created = result.speaker;
    const stillActive = active && !result.removed_ids.includes(active.id);
    setFlash({
      title: 'Đã chuyển câu',
      text: message,
      open: stillActive ? { speakerId: created.id, label: `Mở ${created.name.trim() || created.label}` } : undefined,
    });
    if (!stillActive) {
      setActiveId(created.id);
      setFocusToken((t) => t + 1);
    }
  };

  if (job.isError) {
    return (
      <PageContainer>
        <ErrorState error={job.error} onRetry={() => void job.refetch()} />
      </PageContainer>
    );
  }

  const cost = estimate.data
    ? estimate.data.free || estimate.data.credits === 0
      ? 'miễn phí'
      : `tốn ${formatCredits(estimate.data.credits)}`
    : null;

  return (
    <>
      <JobHeader
        title={jobData?.title ?? ''}
        journey={
          <VideoToolbar
            jobId={jobId}
            tool="Nhân vật và giọng"
            hint="Chọn nhân vật để đổi tên, giọng và câu thoại. Thay đổi được lưu ngay."
          />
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
              Bạn đợi xử lý xong rồi sửa nhân vật nhé.
            </Notice>
          ) : null}
          {jobData?.status === 'awaiting_review' ? (
            <Notice
              tone="warning"
              title="Video đang dừng chờ sửa"
              actions={
                <Button component={Link} to={paths.jobEditor(jobId)} size="sm">
                  Mở Sửa phụ đề
                </Button>
              }
            >
              Chọn giọng cho nhân vật còn thiếu ở đây, rồi bấm Tiếp tục lồng tiếng ở Sửa phụ đề.
            </Notice>
          ) : null}
          {flash ? (
            <Notice
              tone="success"
              title={flash.title}
              actions={
                <>
                  {flash.undo ? (
                    <Button
                      size="sm"
                      variant="default"
                      loading={save.isPending}
                      onClick={() => flash.undo && undo(flash.undo)}
                    >
                      Hoàn tác
                    </Button>
                  ) : null}
                  {flash.open ? (
                    <Button
                      size="sm"
                      variant="default"
                      onClick={() => {
                        if (flash.open) selectSpeaker(flash.open.speakerId, true);
                        setFlash(null);
                      }}
                    >
                      {flash.open.label}
                    </Button>
                  ) : null}
                  <CloseButton label="Đóng thông báo" onClick={() => setFlash(null)} />
                </>
              }
            >
              {flash.text}
            </Notice>
          ) : null}
          {actionError ? (
            <ErrorState
              variant="inline"
              error={actionError}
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
            <aside aria-label="Danh sách nhân vật" className={`${classes.card} ${classes.side}`}>
              <p className={`${classes.sideTitle} vd-num`}>
                {formatNumber(items.length)} nhân vật ·{' '}
                {formatNumber(items.reduce((sum, s) => sum + s.segment_count, 0))} câu thoại
              </p>
              <SpeakerList
                items={items.map((s, index) => ({
                  id: s.id,
                  name: s.name,
                  colorIndex: index,
                  gender: genderLabel(s),
                  share: shares[s.id] ?? 0,
                  use:
                    s.voice_mode === 'clone' && !standardVoice
                      ? null
                      : voiceUse(s, s.name, voiceItems, standardVoice),
                }))}
                activeId={active.id}
                onSelect={(id) => selectSpeaker(id)}
                focusToken={focusToken}
              />
            </aside>
            <div className={`${classes.card} ${classes.main}`}>
              {items.map((s, index) => (
                <SpeakerPanel
                  key={s.id}
                  jobId={jobId}
                  jobTitle={jobData?.title ?? ''}
                  sourceLang={jobData?.detected_lang ?? null}
                  speaker={s}
                  colorIndex={index}
                  hidden={s.id !== active.id}
                  lines={segments.data?.items.filter((seg) => seg.speaker === s.id).sort((a, b) => a.start - b.start)}
                  voices={voiceItems}
                  voicesLoading={voices.isPending}
                  voicesError={voices.error}
                  onRetryVoices={() => void voices.refetch()}
                  voiceLibrary={voiceLibrary}
                  standardVoice={standardVoice}
                  needsRefText={needsRefText}
                  readOnly={readOnly}
                  saving={save.isPending && save.variables.speaker.id === s.id}
                  others={items
                    .map((o, i) => ({ speaker: o, name: o.name, colorIndex: i }))
                    .filter((o) => o.speaker.id !== s.id)}
                  savedVoice={
                    voiceItems?.find(
                      (v) => v.source.type === 'speaker' && v.source.job_id === jobId && v.source.speaker_id === s.id,
                    ) ?? null
                  }
                  onPatch={(body) => patch(s, body)}
                  onNotice={(text) => setFlash({ title: text })}
                  onMerged={onMerged}
                  onMoved={onMoved}
                />
              ))}
            </div>
          </div>
        )}

        {stale && !readOnly ? (
          <div className={classes.rebuildBar} role="region" aria-label="Tạo lại video">
            <span className={classes.rebuildText}>
              <strong>Video chưa có các thay đổi mới</strong>
              <span>
                {staleCount > 0
                  ? `${formatNumber(staleCount)} câu sẽ được đọc lại`
                  : 'Các câu đã đổi sẽ được đọc lại'}
                {cost ? `, ${cost}.` : '.'} Bạn có thể sửa tiếp rồi tạo lại một lần.
              </span>
              {rebuild.isError ? (
                <ErrorState variant="inline" error={rebuild.error} />
              ) : null}
            </span>
            <Button onClick={() => rebuild.mutate()} loading={rebuild.isPending}>
              Tạo lại video
            </Button>
          </div>
        ) : null}
      </PageContainer>
    </>
  );
}

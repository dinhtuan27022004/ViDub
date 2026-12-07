import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';

import { hasErrorCode, isApiError } from '@/api/client';
import {
  cancelJob,
  capabilitiesQuery,
  createJob,
  estimateQuery,
  rerunJob,
  segmentQuery,
  type RerunBody,
} from '@/api/jobs';
import { jobQuery, speakersQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { Job, JobStatus, SourceLang } from '@/api/types';
import { ConfirmDialog } from '@/shared/components/ConfirmDialog';
import type { NoticeTone } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { formatCredits } from '@/shared/format';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import { JobHeader } from '../components/JobHeader';
import { heldCredits, keptStepLabels, refundedCredits, userStepOf, voiceSetLabel } from '../components/Jobs/jobPresentation';
import { rerunCreditText } from '../components/Jobs/rerunPlan';
import { PageContainer } from '../components/PageContainer';
import { incidentView } from '../components/Upload/incident';
import { IncidentCard } from '../components/Upload/IncidentCard';
import { PageBanner } from '../components/Upload/PageBanner';
import { ProgressTracker } from '../components/Upload/ProgressTracker';
import classes from '../components/Upload/Upload.module.css';
import { IconAlertRound, IconChevron, IconCoinGlyph, IconRetry, IconStop } from '../components/Upload/uploadIcons';
import { uploadErrorView, type UploadErrorView } from '../components/Upload/uploadErrors';
import { UploadForm, type ChosenVideo } from '../components/Upload/UploadForm';
import {
  DEFAULT_LIMITS,
  jobTracker,
  titleFromFilename,
  trackerSubline,
  uploadSubline,
  uploadTracker,
  type UploadLimits,
} from '../components/Upload/uploadLogic';

/** Chờ 1,5 giây rồi tự mở trang video khi vừa lồng tiếng xong (F05, docs/adr/1010). */
const AUTO_CONTINUE_MS = 1500;

interface PageNotice {
  tone: NoticeTone;
  title: string;
  text: string;
}

/** State điều hướng sau khi tạo job: trang tiến độ báo "Đã tải lên xong". */
interface UploadedState {
  uploaded?: boolean;
}

function PageNoticeBanner({ notice, onClose }: { notice: PageNotice; onClose?: () => void }) {
  return (
    <PageBanner tone={notice.tone} title={notice.title} onClose={onClose}>
      {notice.text}
    </PageBanner>
  );
}

/** Nút chính dạng liên kết ở đầu trang ("Chọn giọng nhân vật", "Xem và tải về"...), mũi tên sau chữ. */
function MainLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className={classes.btnMain}>
      {children}
      <IconChevron size={18} />
    </Link>
  );
}

/** Nút chính dạng nút bấm: đang chờ (báo giá, gửi) thì khoá kèm vòng xoay; dùng được thì có mũi tên vòng phía trước. */
function MainButton({
  onClick,
  disabled = false,
  busy = false,
  icon = true,
  children,
}: {
  onClick?: () => void;
  disabled?: boolean;
  busy?: boolean;
  icon?: boolean;
  children: ReactNode;
}) {
  const off = disabled || busy;
  return (
    <button type="button" className={classes.btnMain} disabled={off} aria-busy={busy || undefined} onClick={onClick}>
      {busy ? <span className={classes.spin} aria-hidden="true" /> : null}
      {!off && icon ? <IconRetry size={18} /> : null}
      {children}
    </button>
  );
}

/** Ghi chú credit khi lồng lại hoặc lồng tiếp, đồng xu đỏ đầu dòng. */
function CreditNote({ children }: { children: ReactNode }) {
  return (
    <p className={classes.creditNote}>
      <span className={classes.coin} aria-hidden="true">
        <IconCoinGlyph />
      </span>
      <span>{children}</span>
    </p>
  );
}

/** Vùng nội dung của trang: rộng tối đa 1080px; lúc đang gửi file thì khung tiến trình nằm giữa theo chiều dọc. */
function Stage({ center = false, children }: { center?: boolean; children: ReactNode }) {
  return (
    <PageContainer className={classes.page}>
      <div className={classes.stage} data-center={center || undefined}>
        {children}
      </div>
    </PageContainer>
  );
}

function useLimits(): { limits: UploadLimits; sourceLangs: SourceLang[] } {
  const capabilities = useQuery(capabilitiesQuery());
  const data = capabilities.data;
  return {
    limits: data
      ? { maxUploadMb: data.limits.max_upload_mb, maxDuration: data.limits.max_media_duration }
      : DEFAULT_LIMITS,
    sourceLangs: data ? [...data.source_langs] : ['auto', 'en', 'zh'],
  };
}

/**
 * /jobs/new và /jobs/:jobId — Tải lên và xử lý (F01, F02, F05, F06, F31, F32, F45; artboard UploadGold.dc.html).
 * Chưa có job: form chọn video và ngôn ngữ, gửi bằng XHR có phần trăm và nút "Huỷ tải lên"; nhận 201 thì cùng trang
 * đổi URL sang /jobs/{job_id}. Có job: tracker theo SSE từ tải lên tới ghép video, kèm phần trăm và thời gian còn
 * lại, nút chính theo trạng thái, thẻ sự cố có số credit được hoàn và cách lồng lại; lồng tiếng xong thì sau 1,5
 * giây tự mở trang video (lồng tiếng trước, sửa sau: docs/adr/1010).
 * Trang này không có thanh hành trình.
 */
export function JobUploadPage() {
  usePageTitle('Tải lên và xử lý');
  const { jobId } = useParams();
  return jobId ? <JobProgressView key={jobId} jobId={jobId} /> : <NewJobView />;
}

/* ================================================================== chưa có job: chọn và gửi video */

type UploadPhase =
  | { kind: 'form' }
  | { kind: 'uploading'; fraction: number; loaded: number; total: number; bytesPerSecond: number | null }
  | { kind: 'checking' }
  | { kind: 'error'; view: UploadErrorView; fraction: number }
  | { kind: 'cancelled' };

function NewJobView() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const { limits, sourceLangs } = useLimits();
  const [phase, setPhase] = useState<UploadPhase>({ kind: 'form' });
  const [video, setVideo] = useState<ChosenVideo | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const sending = phase.kind === 'uploading' || phase.kind === 'checking';

  // Đang gửi file: hỏi lại trước khi rời trang (đóng tab, tải lại).
  useEffect(() => {
    if (!sending) return undefined;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [sending]);

  // Rời trang khi đang gửi: huỷ request, máy chủ bỏ phần đã nhận.
  useEffect(() => () => abortRef.current?.abort(), []);

  const send = async (chosen: ChosenVideo) => {
    setVideo(chosen);
    setConfirmCancel(false);
    let expected = chosen.estimate?.credits ?? null;
    if (chosen.duration !== null && chosen.estimate === null) {
      try {
        const fresh = await client.query({ ...estimateQuery({ duration: chosen.duration }), staleTime: 0 });
        expected = fresh.credits;
      } catch {
        expected = null;
      }
    }
    const controller = new AbortController();
    abortRef.current = controller;
    const total = chosen.file.size;
    const startedAt = Date.now();
    setPhase({ kind: 'uploading', fraction: 0, loaded: 0, total, bytesPerSecond: null });
    let lastFraction = 0;
    try {
      const res = await createJob(
        { file: chosen.file, sourceLang: chosen.sourceLang, expectedCredits: expected },
        {
          signal: controller.signal,
          onProgress: (p) => {
            lastFraction = p.fraction;
            const elapsed = (Date.now() - startedAt) / 1000;
            const bytesPerSecond = elapsed > 0.5 && p.loaded > 0 ? p.loaded / elapsed : null;
            setPhase({ kind: 'uploading', fraction: p.fraction, loaded: p.loaded, total: p.total || total, bytesPerSecond });
          },
          onUploaded: () => setPhase({ kind: 'checking' }),
        },
      );
      abortRef.current = null;
      const job = res.data;
      client.setQueryData<Job>(qk.jobs.detail(job.id), { ...job, address_matrix: job.address_matrix ?? null });
      void client.invalidateQueries({ queryKey: qk.jobs.lists() });
      void client.invalidateQueries({ queryKey: qk.dashboard() });
      void client.invalidateQueries({ queryKey: qk.credits.all() });
      void client.invalidateQueries({ queryKey: qk.auth.me() });
      const state: UploadedState = { uploaded: true };
      navigate(paths.job(job.id), { replace: true, state });
    } catch (error) {
      abortRef.current = null;
      if (hasErrorCode(error, 'ABORTED')) {
        setPhase({ kind: 'cancelled' });
        return;
      }
      if (hasErrorCode(error, 'PRICE_CHANGED', 'INSUFFICIENT_CREDITS')) {
        void client.invalidateQueries({ queryKey: qk.credits.all() });
      }
      setPhase({ kind: 'error', view: uploadErrorView(error, lastFraction), fraction: lastFraction });
    }
  };

  const retry = () => {
    if (!video) return;
    // Giá có thể đã đổi: lấy báo giá mới khi gửi lại.
    void send({ ...video, estimate: null });
  };

  const title = video && phase.kind !== 'form' ? titleFromFilename(video.file.name) : 'Lồng tiếng video mới';

  let actions: ReactNode = null;
  let trackerActions: ReactNode = null;
  if (phase.kind === 'uploading') {
    trackerActions = (
      <>
        <button
          type="button"
          className={classes.btnDangerOutline}
          aria-expanded={confirmCancel}
          onClick={() => setConfirmCancel((open) => !open)}
        >
          Huỷ tải lên
        </button>
        <ConfirmDialog
          opened={confirmCancel}
          className={classes.confirm}
          icon="stop"
          title={`Huỷ tải lên “${title}”?`}
          description="Video dừng tải lên và không được lưu. Bạn chưa mất credit nào. Muốn lồng tiếng video này thì phải tải lên lại từ đầu."
          cancelLabel="Không huỷ"
          confirmLabel="Huỷ tải lên"
          onCancel={() => setConfirmCancel(false)}
          onConfirm={() => {
            setConfirmCancel(false);
            abortRef.current?.abort();
          }}
        />
      </>
    );
  } else if (phase.kind === 'error') {
    const action = phase.view.action;
    if (action === 'reupload' || action === 'retry') {
      actions = <MainButton onClick={retry}>{action === 'reupload' ? 'Tải lên lại' : 'Thử lại'}</MainButton>;
    } else if (action === 'topup') {
      actions = <MainLink to={paths.credits}>Nạp thêm credit</MainLink>;
    } else {
      actions = <MainLink to={paths.jobs}>Về Dự án của tôi</MainLink>;
    }
  } else if (phase.kind === 'cancelled') {
    actions = <MainLink to={paths.jobs}>Về Dự án của tôi</MainLink>;
  }

  let banner: PageNotice | null = null;
  if (phase.kind === 'error') banner = { tone: phase.view.tone, title: phase.view.title, text: phase.view.text };
  if (phase.kind === 'cancelled') {
    banner = {
      tone: 'info',
      title: 'Video không được lưu lên hệ thống',
      text: 'Phần đã gửi được xoá. Muốn lồng tiếng video này thì bạn chọn lại video ở Dự án của tôi.',
    };
  }

  let main: ReactNode;
  if (phase.kind === 'form') {
    main = (
      <UploadForm
        limits={limits}
        sourceLangs={sourceLangs}
        initial={video}
        onStart={(chosen) => void send(chosen)}
      />
    );
  } else {
    let view;
    let subline: ReactNode = null;
    let note: ReactNode = null;
    switch (phase.kind) {
      case 'uploading': {
        view = uploadTracker({ kind: 'uploading', fraction: phase.fraction });
        subline = uploadSubline(phase.loaded, phase.total, phase.bytesPerSecond);
        note = 'Bạn giữ trang này mở cho tới khi tải lên xong nhé.';
        break;
      }
      case 'checking':
        view = uploadTracker({ kind: 'checking' });
        subline = 'Hệ thống đang xem video mở được và có tiếng, thường mất vài giây.';
        break;
      case 'error':
        view = uploadTracker({ kind: 'failed', fraction: phase.fraction, title: phase.view.head });
        break;
      case 'cancelled':
        view = uploadTracker({ kind: 'cancelled' });
        break;
    }
    main = <ProgressTracker view={view} subline={subline} note={note} actions={trackerActions} />;
  }

  return (
    <>
      <JobHeader title={title} actions={actions ?? undefined} />
      <Stage center={phase.kind !== 'form'}>
        {banner ? <PageNoticeBanner notice={banner} /> : null}
        {main}
        {phase.kind === 'error' && phase.view.badFile ? (
          <div className={classes.pickOther}>
            <button type="button" className={classes.btnSecondary} onClick={() => setPhase({ kind: 'form' })}>
              Chọn video khác
            </button>
          </div>
        ) : null}
      </Stage>
    </>
  );
}

/* ================================================================== đã có job: tiến độ, sự cố, huỷ, lồng lại */

function JobProgressView({ jobId }: { jobId: string }) {
  const navigate = useNavigate();
  const location = useLocation();
  const client = useQueryClient();
  const job = useQuery(jobQuery(jobId));
  useJobEvents(jobId);
  const capabilities = useQuery(capabilitiesQuery());

  const uploaded = (location.state as UploadedState | null)?.uploaded === true;
  const [notice, setNotice] = useState<PageNotice | null>(null);
  const [showUploaded, setShowUploaded] = useState(uploaded);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [cancelPending, setCancelPending] = useState(false);
  const [autoContinue, setAutoContinue] = useState(false);
  const [lang, setLang] = useState<Exclude<SourceLang, 'auto'> | ''>('');

  const data = job.data;
  const status: JobStatus | null = data?.status ?? null;

  // Theo dõi trạng thái ngay khi vẽ: video vừa lồng tiếng xong thì tự sang trang video; vừa huỷ xong thì báo.
  const [seenStatus, setSeenStatus] = useState<JobStatus | null>(status);
  if (status !== seenStatus) {
    setSeenStatus(status);
    if (seenStatus !== null && status === 'completed' && (seenStatus === 'queued' || seenStatus === 'running')) {
      setAutoContinue(true);
    }
    if (status === 'cancelled' && cancelPending && data) {
      setCancelPending(false);
      const back = refundedCredits(data.billing);
      const kept = data.stages.some((s) => s.status === 'done')
        ? ' Các bước đã xong được giữ lại, bạn có thể lồng tiếp bất cứ lúc nào.'
        : ' Bạn có thể lồng lại bất cứ lúc nào.';
      setNotice({
        tone: 'success',
        title: 'Đã huỷ lồng tiếng',
        text: `${back > 0 ? `Đã hoàn ${formatCredits(back)} vào tài khoản của bạn.` : ''}${kept}`.trim(),
      });
    }
    if (status !== 'queued' && status !== 'running') setConfirmCancel(false);
  }

  useEffect(() => {
    if (!autoContinue) return undefined;
    const timer = setTimeout(() => navigate(paths.jobResult(jobId)), AUTO_CONTINUE_MS);
    return () => clearTimeout(timer);
  }, [autoContinue, jobId, navigate]);

  // Thẻ sự cố ở bước lồng giọng: tìm câu và nhân vật nơi video dừng.
  const segmentId =
    data?.status === 'failed' && typeof data.error?.details.segment_id === 'string'
      ? data.error.details.segment_id
      : null;
  const segment = useQuery({ ...segmentQuery(jobId, segmentId ?? ''), enabled: segmentId !== null });
  const speakers = useQuery({ ...speakersQuery(jobId), enabled: segmentId !== null });

  const incident =
    data?.status === 'failed'
      ? incidentView(data, {
          defaultAdapter: capabilities.data?.tts.engine ?? null,
          ttsAdapters: capabilities.data?.adapters.tts ?? [],
          segment: segment.data ?? null,
          speakers: speakers.data?.items ?? [],
        })
      : null;

  const rerunPlan: { body: RerunBody; adapter: string | null } | null =
    data?.status === 'failed' && incident
      ? { body: incident.primaryBody, adapter: incident.primaryAdapter }
      : data?.status === 'cancelled' || data?.status === 'awaiting_speakers'
        ? { body: { from_stage: null }, adapter: null }
        : null;
  const estimate = useQuery({
    ...estimateQuery({
      job_id: jobId,
      from_stage: rerunPlan?.body.from_stage ?? null,
      tts_adapter: rerunPlan?.adapter ?? null,
    }),
    enabled: rerunPlan !== null,
  });

  const refresh = () => {
    void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
    void client.invalidateQueries({ queryKey: qk.jobs.lists() });
    void client.invalidateQueries({ queryKey: qk.dashboard() });
    void client.invalidateQueries({ queryKey: qk.credits.all() });
    void client.invalidateQueries({ queryKey: qk.auth.me() });
  };

  const cancel = useMutation({
    mutationFn: () => cancelJob(jobId),
    onSuccess: (res) => {
      setConfirmCancel(false);
      setShowUploaded(false);
      refresh();
      if (!data) return;
      if (res.status === 202) {
        setCancelPending(true);
        const held = heldCredits(data.billing);
        setNotice({
          tone: 'info',
          title: 'Đang dừng lồng tiếng',
          text: `Hệ thống dừng bước ${userStepOf(data.current_stage).label} trong vài giây${
            held > 0 ? `, rồi hoàn lại ${formatCredits(held)} đang giữ tạm` : ''
          }.`,
        });
        client.setQueryData<Job>(qk.jobs.detail(jobId), (old) => (old ? { ...old, cancel_requested: true } : old));
        return;
      }
      const back = res.data.billing?.status === 'released' ? res.data.billing.credits : heldCredits(data.billing);
      const waiting = data.status === 'awaiting_review' || data.status === 'awaiting_speakers';
      setNotice({
        tone: 'success',
        title: 'Đã huỷ lồng tiếng',
        text: waiting
          ? `${back > 0 ? `Đã hoàn ${formatCredits(back)} vào tài khoản của bạn. ` : ''}Phụ đề bạn đã sửa vẫn còn, bạn có thể lồng tiếp bất cứ lúc nào.`
          : `Video đã thôi xếp hàng${back > 0 ? ` và ${formatCredits(back)} đã được hoàn lại vào tài khoản của bạn` : ''}.`,
      });
    },
    onError: (error) => {
      setConfirmCancel(false);
      refresh();
      const friendly = friendlyError(error);
      setNotice({ tone: hasErrorCode(error, 'JOB_NOT_CANCELLABLE') ? 'info' : 'danger', ...friendly });
    },
  });

  const rerun = useMutation({
    mutationFn: (input: { body: RerunBody; label: string | null }) => rerunJob(jobId, input.body),
    onSuccess: (res, input) => {
      setShowUploaded(false);
      refresh();
      const credits = res.billing?.status === 'held' ? res.billing.credits : 0;
      const creditText = credits > 0 ? `Đã giữ tạm ${formatCredits(credits)} cho lần này.` : 'Lần này miễn phí.';
      if (input.label) {
        setNotice({
          tone: 'success',
          title: `Đã xếp hàng lồng lại bằng “${input.label}”`,
          text: `Chỉ làm lại bước lồng giọng và ghép, phụ đề bạn đã duyệt được giữ nguyên. ${creditText}`,
        });
        return;
      }
      const kept = keptStepLabels(res.from_stage);
      setNotice({
        tone: 'success',
        title: data?.status === 'cancelled' ? 'Đã xếp hàng lồng tiếp' : 'Đã xếp hàng lồng lại',
        text: `${
          kept.length > 0
            ? `Hệ thống làm tiếp từ bước ${userStepOf(res.from_stage).label}, các bước đã xong được giữ nguyên.`
            : 'Video xếp hàng lại để bắt đầu từ bước đầu tiên.'
        } ${creditText}`,
      });
    },
    onError: (error) => {
      if (hasErrorCode(error, 'INSUFFICIENT_CREDITS', 'PRICE_CHANGED')) void estimate.refetch();
      const friendly = friendlyError(error);
      setNotice({ tone: isApiError(error) && error.status === 429 ? 'warning' : 'danger', ...friendly });
    },
  });

  if (job.isPending) {
    return (
      <>
        <JobHeader title="" />
        <Stage>
          <ProgressSkeleton />
        </Stage>
      </>
    );
  }
  if (job.isError || !data) {
    const friendly = friendlyError(job.error);
    return (
      <>
        <JobHeader title="" />
        <Stage>
          <section role="alert" className={`${classes.card} ${classes.loadError} ${classes.fadeUp}`}>
            <span aria-hidden="true" className={classes.loadErrorIcon}>
              <IconAlertRound />
            </span>
            <h2 className={classes.cardTitle}>{friendly.title}</h2>
            <p className={classes.loadErrorText}>{friendly.text}</p>
            <button type="button" className={classes.btnMain} data-size="sm" onClick={() => void job.refetch()}>
              <IconRetry size={18} />
              Thử lại
            </button>
          </section>
        </Stage>
      </>
    );
  }

  const est = estimate.data;
  const short = rerunPlan !== null && est !== undefined && !est.enough;
  const rerunReady = rerunPlan !== null && est !== undefined && !short;

  const runPrimary = (label: string | null) => {
    if (!rerunPlan || !est) return;
    const body: RerunBody = { ...rerunPlan.body, expected_credits: est.credits };
    if (incident?.needLang && lang) body.options = { ...body.options, source_lang: lang };
    rerun.mutate({ body, label });
  };

  let actions: ReactNode = null;
  switch (data.status) {
    case 'queued':
    case 'running':
      actions = data.cancel_requested ? (
        <MainButton busy icon={false}>
          Đang dừng lồng tiếng
        </MainButton>
      ) : (
        <>
          <button
            type="button"
            className={classes.btnDangerOutline}
            data-size="lg"
            aria-expanded={confirmCancel}
            onClick={() => setConfirmCancel((open) => !open)}
          >
            <IconStop size={18} />
            Huỷ lồng tiếng
          </button>
          <ConfirmDialog
            opened={confirmCancel}
            variant="floating"
            className={classes.confirm}
            icon="stop"
            title={`Huỷ lồng tiếng “${data.title}”?`}
            description={cancelDescription(data)}
            cancelLabel="Không huỷ"
            confirmLabel="Huỷ lồng tiếng"
            loading={cancel.isPending}
            onCancel={() => setConfirmCancel(false)}
            onConfirm={() => cancel.mutate()}
          />
        </>
      );
      break;
    case 'awaiting_speakers':
      // Job cũ dừng chờ chọn giọng (trước docs/adr/1010): chạy tiếp từ khâu dịch tới khi có video.
      actions = (
        <MainButton disabled={!rerunReady} busy={rerun.isPending || estimate.isPending} onClick={() => runPrimary(null)}>
          Lồng tiếng tiếp
        </MainButton>
      );
      break;
    case 'awaiting_review':
      actions = <MainLink to={paths.jobEditor(jobId)}>{data.pause_reason ? 'Sửa rồi lồng tiếp' : 'Mở phụ đề'}</MainLink>;
      break;
    case 'completed':
      actions = <MainLink to={paths.jobResult(jobId)}>Xem video</MainLink>;
      break;
    case 'failed':
      actions = (
        <MainButton
          disabled={!rerunReady || (incident?.needLang === true && !lang)}
          busy={rerun.isPending || (rerunPlan !== null && estimate.isPending)}
          onClick={() => runPrimary(incident?.primaryAdapter ? voiceSetLabel(incident.primaryAdapter) : null)}
        >
          {incident?.primaryLabel ?? 'Lồng lại'}
        </MainButton>
      );
      break;
    case 'cancelled':
      actions = (
        <MainButton
          disabled={!rerunReady}
          busy={rerun.isPending || estimate.isPending}
          onClick={() => runPrimary(null)}
        >
          Lồng tiếng tiếp
        </MainButton>
      );
      break;
  }

  const tracker = jobTracker(data);
  const uploadedNotice: PageNotice | null =
    showUploaded && (data.status === 'queued' || data.status === 'running')
      ? {
          tone: 'success',
          title: 'Đã tải lên xong',
          text: `Hệ thống đã nhận video${
            heldCredits(data.billing) > 0 ? `, giữ tạm ${formatCredits(heldCredits(data.billing))}` : ''
          } và xếp hàng xử lý.`,
        }
      : null;
  const shownNotice = notice ?? uploadedNotice;

  return (
    <>
      <JobHeader title={data.title} actions={actions} />
      <Stage>
        {shownNotice ? (
          <PageNoticeBanner
            notice={shownNotice}
            onClose={() => {
              setNotice(null);
              setShowUploaded(false);
            }}
          />
        ) : null}
        {incident ? (
          <IncidentCard
            job={data}
            view={incident}
            lang={lang}
            onLangChange={setLang}
            retrying={rerun.isPending}
            onRetryWith={(adapter, expected) =>
              rerun.mutate({
                body: { from_stage: 'tts', expected_credits: expected, options: { tts: { adapter } } },
                label: voiceSetLabel(adapter),
              })
            }
          />
        ) : null}
        {short ? (
          <PageBanner
            tone="warning"
            title="Bạn chưa đủ credit"
            actions={
              <Link to={paths.credits} className={classes.btnSecondary} data-size="xs">
                Nạp thêm credit
              </Link>
            }
          >
            {data.status === 'cancelled' ? 'Lồng tiếp' : 'Lồng lại'} cần {formatCredits(est.credits)}, bạn đang có{' '}
            {formatCredits(est.balance)}. Nạp thêm để tiếp tục nhé.
          </PageBanner>
        ) : null}
        <ProgressTracker
          view={tracker}
          subline={trackerSubline(data)}
          autoContinue={autoContinue}
          readyText={
            data.status === 'completed'
              ? autoContinue
                ? 'Đang mở video lồng tiếng…'
                : 'Bạn xem video, câu nào chưa ưng thì mở Cài đặt để sửa.'
              : undefined
          }
        >
          {rerunReady ? (
            <CreditNote>
              {data.status === 'cancelled' || data.status === 'awaiting_speakers' ? 'Lồng tiếng tiếp: ' : 'Lồng lại: '}
              {rerunCreditText(est)}
            </CreditNote>
          ) : null}
        </ProgressTracker>
      </Stage>
    </>
  );
}

/** Khung chờ khi đang tải trang của một video (artboard: vòng xoay "Đang tải…" và khung xương của tracker). */
function ProgressSkeleton() {
  return (
    <section aria-busy="true" className={`${classes.card} ${classes.loadingCard}`}>
      <div role="status" aria-live="polite" className={classes.loadingLine}>
        <span className={classes.spin} aria-hidden="true" />
        Đang tải…
      </div>
      <div className={classes.skelRow} aria-hidden="true">
        <span className="vd-skeleton" style={{ width: '46%', height: 34 }} />
        <span className="vd-skeleton" style={{ width: 110, height: 52 }} />
      </div>
      <span className="vd-skeleton" aria-hidden="true" style={{ display: 'block', height: 12, borderRadius: 999 }} />
      <div className={classes.skelSteps} aria-hidden="true">
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i} className="vd-skeleton" style={{ height: 110, borderRadius: 16 }} />
        ))}
      </div>
    </section>
  );
}

/** Câu của hộp "Huỷ lồng tiếng" theo trạng thái (prototype cancelDesc). */
function cancelDescription(job: Job): string {
  const held = heldCredits(job.billing);
  const refund = held > 0 ? ` và hoàn lại ${formatCredits(held)} đang giữ tạm` : '';
  if (job.status === 'running') {
    const kept = job.stages.some((s) => s.status === 'done')
      ? ' Các bước đã xong được giữ lại để bạn lồng tiếp sau.'
      : '';
    return `Hệ thống dừng bước ${userStepOf(job.current_stage).label} trong vài giây${refund}.${kept}`;
  }
  return `Video thôi xếp hàng ngay${refund}.`;
}

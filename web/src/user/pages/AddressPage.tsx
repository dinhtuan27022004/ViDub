import { Button } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';

import {
  applySavedMatrixToCache,
  approveAddressMatrix,
  isApproveQueued,
  mergeSavedMatrix,
  saveAddressMatrix,
  type AddressMatrixSaved,
} from '@/api/address';
import { conflictCurrent, hasErrorCode, isApiError } from '@/api/client';
import { addressMatrixQuery, jobQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import { taskErrorAsApiError } from '@/api/tasks';
import type { AddressMatrix, Job } from '@/api/types';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconArrowRight, IconInfo, IconUsers } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import classes from '../components/Address/Address.module.css';
import { AddressMatrixTable } from '../components/Address/AddressMatrixTable';
import {
  buildUpdate,
  cellKey,
  defaultFocus,
  dropSent,
  exampleParts,
  hasPending,
  NO_EDITS,
  type PendingEdits,
} from '../components/Address/addressModel';
import { JobHeader } from '../components/JobHeader';
import { journeyProgress } from '../components/journey';
import { JourneyBar } from '../components/JourneyBar';
import { PageContainer } from '../components/PageContainer';
import { translateProcessing } from '../components/processing';
import { ProcessingDialog } from '../components/ProcessingDialog';

/** Câu riêng của trang cho lỗi approve. */
const APPROVE_ERRORS = {
  INVALID_OPTIONS: {
    title: 'Video này đã dừng xử lý',
    text: 'Bạn lồng lại video từ trang tiến độ rồi quay lại bước này nhé.',
  },
  TASK_ALREADY_PENDING: {
    title: 'Hệ thống vẫn đang gợi ý cách xưng hô',
    text: 'Bạn đợi bảng hiện đủ gợi ý rồi bấm Tiếp tục nhé.',
  },
} as const;

/** Khung xương của ma trận khi đang tải hoặc đang gợi ý: hàng tiêu đề rồi năm hàng ô. */
function MatrixSkeleton() {
  return (
    <div className={classes.skeletonGrid} aria-hidden="true">
      {Array.from({ length: 42 }, (_, i) => (
        <span
          key={i}
          className={`vd-skeleton ${classes.skeletonCell}`}
          data-head={i < 7}
          style={{ animationDelay: `calc(var(--vd-motion-k) * ${(i % 7) * 60}ms)` }}
        />
      ))}
    </div>
  );
}

/** Job đang dịch theo ma trận đã duyệt (vừa bấm Tiếp tục hoặc mở lại trang giữa chừng). */
function isTranslating(job: Job | undefined): boolean {
  if (!job || (job.status !== 'queued' && job.status !== 'running')) return false;
  const stage = job.stages.find((s) => s.name === 'translate');
  return (job.address_matrix?.approved_version ?? null) !== null && stage?.status !== 'done' && stage?.status !== 'skipped';
}

/**
 * /jobs/:jobId/address — Ma trận xưng hô (F73, F74; prototype Address.dc.html): người nói ở hàng, người nghe và
 * "Cả nhóm" ở cột, đường chéo là cách tự xưng. Sửa ô thì lưu bằng PUT kèm version khi rời ô; "Tiếp tục" lưu phần
 * còn lại rồi duyệt: job chờ nhân vật thì mở hộp "Đang dịch phụ đề" theo khâu translate rồi tự mở Duyệt phụ đề;
 * job đã dịch thì dịch lại các câu đổi xưng hô và mở Duyệt phụ đề.
 */
export function AddressPage() {
  usePageTitle('Ma trận xưng hô');
  const { jobId = '' } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();

  const job = useQuery(jobQuery(jobId));
  const matrixQuery = useQuery({
    ...addressMatrixQuery(jobId),
    retry: (count, error) => !(isApiError(error) && error.status === 404) && count < 2,
  });
  useJobEvents(jobId);

  const [edits, setEdits] = useState<PendingEdits>(NO_EDITS);
  const [focus, setFocus] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);
  const [savedStale, setSavedStale] = useState<number | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [dialogDismissed, setDialogDismissed] = useState(false);

  const jobData = job.data;
  const matrix = matrixQuery.data;
  const busy = jobData?.status === 'queued' || jobData?.status === 'running';
  const suggesting = matrix?.status === 'suggesting';

  const onConflict = (error: unknown): boolean => {
    const current = conflictCurrent<AddressMatrix>(error);
    if (!hasErrorCode(error, 'VERSION_CONFLICT')) return false;
    if (current) client.setQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId), current);
    else void matrixQuery.refetch();
    setConflict(true);
    return true;
  };

  const afterSave = (saved: AddressMatrixSaved, sent: PendingEdits) => {
    applySavedMatrixToCache(client, jobId, saved);
    setEdits((current) => dropSent(current, sent));
    setConflict(false);
    if (saved.stale_segments > 0) setSavedStale(saved.stale_segments);
  };

  const save = useMutation({
    mutationFn: async (sent: PendingEdits) => {
      const current = client.getQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId));
      const body = current ? buildUpdate(current, sent) : null;
      return { saved: body ? await saveAddressMatrix(jobId, body) : null, sent };
    },
    onSuccess: ({ saved, sent }) => {
      if (saved) afterSave(saved, sent);
      else setEdits((current) => dropSent(current, sent));
    },
    onError: (error) => {
      if (!onConflict(error)) setActionError(error);
    },
  });

  const proceed = useMutation({
    mutationFn: async () => {
      let current = client.getQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId));
      if (!current) throw new Error('Chưa có ma trận');
      const sent = edits;
      const body = buildUpdate(current, sent);
      if (body) {
        const saved = await saveAddressMatrix(jobId, body);
        afterSave(saved, sent);
        current = mergeSavedMatrix(current, saved);
      } else if (hasPending(sent)) {
        setEdits((now) => dropSent(now, sent));
      }
      return approveAddressMatrix(jobId, current.version);
    },
    onMutate: () => {
      setActionError(null);
      if (jobData?.status === 'awaiting_speakers') {
        setDialogDismissed(false);
        setDialogOpen(true);
      }
    },
    onSuccess: (res) => {
      client.setQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId), (old) =>
        old ? { ...old, approved_version: res.approved_version } : old,
      );
      if (isApproveQueued(res)) {
        client.setQueryData<Job>(qk.jobs.detail(jobId), (old) =>
          old
            ? {
                ...old,
                status: 'queued',
                queue_position: res.queue_position,
                address_matrix: old.address_matrix
                  ? { ...old.address_matrix, approved_version: res.approved_version }
                  : old.address_matrix,
              }
            : old,
        );
        return;
      }
      setDialogOpen(false);
      void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
      navigate(paths.jobEditor(jobId));
    },
    onError: (error) => {
      setDialogOpen(false);
      if (!onConflict(error)) setActionError(error);
    },
  });

  const leave = () => {
    if (save.isPending || proceed.isPending || !matrix || !hasPending(edits)) return;
    if (!buildUpdate(matrix, edits)) return;
    save.mutate(edits);
  };

  const setCell = (from: string, to: string, value: string | null) => {
    setSavedStale(null);
    setEdits((e) => ({ ...e, cells: { ...e.cells, [cellKey(from, to)]: value } }));
  };
  const setSelf = (speakerId: string, value: string | null) => {
    setSavedStale(null);
    setEdits((e) => ({ ...e, self: { ...e.self, [speakerId]: value } }));
  };
  const resetCell = (from: string, to: string) => {
    const next = { ...edits, cells: { ...edits.cells, [cellKey(from, to)]: null } };
    setEdits(next);
    setFocus(cellKey(from, to));
    if (!save.isPending && !proceed.isPending) save.mutate(next);
  };
  const resetSelf = (speakerId: string) => {
    const next = { ...edits, self: { ...edits.self, [speakerId]: null } };
    setEdits(next);
    setFocus(cellKey(speakerId, speakerId));
    if (!save.isPending && !proceed.isPending) save.mutate(next);
  };

  const translating = isTranslating(jobData);
  const showDialog = dialogOpen || (translating && !dialogDismissed);
  const procState = proceed.isPending
    ? { percent: 5, activeStep: 0, done: false, failed: false }
    : translateProcessing(jobData);
  const dialogError = procState.failed
    ? {
        title: 'Chưa dịch xong phụ đề',
        text: jobData?.error
          ? friendlyError(taskErrorAsApiError(jobData.error)).text
          : 'Phần đã làm xong vẫn được giữ. Bạn thử lồng lại sau ít phút nhé.',
      }
    : null;

  const example = matrix ? exampleParts(matrix, focus ?? defaultFocus(matrix), edits) : null;
  const notFound = isApiError(matrixQuery.error) && matrixQuery.error.status === 404;

  const continueButton = (
    <Button
      rightSection={<IconArrowRight size={18} />}
      onClick={() => proceed.mutate()}
      loading={proceed.isPending}
      disabled={!matrix || !jobData || suggesting || busy || save.isPending}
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

  return (
    <>
      <JobHeader
        title={jobData?.title ?? ''}
        journey={<JourneyBar jobId={jobId} current="address" progress={journeyProgress(jobData)} action={continueButton} />}
      />
      <PageContainer>
        <div className={classes.banners}>
          {busy && !translating ? (
            <Notice
              tone="info"
              title="Video đang được xử lý"
              actions={
                <Button component={Link} to={paths.job(jobId)} variant="default" size="sm">
                  Xem tiến độ
                </Button>
              }
            >
              Bạn đợi xử lý xong rồi sửa cách xưng hô nhé.
            </Notice>
          ) : null}
          {conflict ? (
            <Notice
              tone="warning"
              role="alert"
              title="Ma trận vừa được thay đổi"
              actions={
                <>
                  <Button size="sm" onClick={() => save.mutate(edits)} loading={save.isPending} disabled={!hasPending(edits)}>
                    Lưu các ô của tôi
                  </Button>
                  <Button
                    size="sm"
                    variant="default"
                    onClick={() => {
                      setEdits(NO_EDITS);
                      setConflict(false);
                    }}
                  >
                    Dùng bản mới
                  </Button>
                </>
              }
            >
              Bản trên máy chủ mới hơn bản bạn đang sửa. Các ô bạn vừa sửa vẫn còn trên trang.
            </Notice>
          ) : null}
          {savedStale ? (
            <Notice tone="info" title="Đã lưu cách xưng hô">
              {savedStale} câu sẽ được dịch lại theo cách xưng hô mới khi bạn bấm Tiếp tục.
            </Notice>
          ) : null}
          {actionError ? (
            <ErrorState variant="inline" error={actionError} overrides={APPROVE_ERRORS} />
          ) : null}
        </div>

        {matrixQuery.isPending || job.isPending ? (
          <section className={classes.card} role="status" aria-label="Đang tải…">
            <span className="vd-skeleton" style={{ width: 260, maxWidth: '100%', height: 34 }} />
            <span className="vd-skeleton" style={{ height: 60, borderRadius: 16 }} />
            <MatrixSkeleton />
            <span className="vd-sr-only">Đang tải…</span>
          </section>
        ) : notFound ? (
          <EmptyState
            icon={<IconUsers size={24} />}
            title="Ma trận xưng hô chưa sẵn sàng"
            description="Bạn bấm Tiếp tục ở Thông tin nhân vật để hệ thống gợi ý cách xưng hô nhé."
            actions={
              <Button component={Link} to={paths.jobSpeakers(jobId)}>
                Mở Thông tin nhân vật
              </Button>
            }
          />
        ) : matrixQuery.isError || !matrix ? (
          <ErrorState error={matrixQuery.error} onRetry={() => void matrixQuery.refetch()} />
        ) : (
          <section aria-labelledby="mx-title" className={classes.card}>
            <div className={classes.cardHead}>
              <div className={classes.titleWrap}>
                <h2 id="mx-title" className={classes.title}>
                  Ma trận xưng hô
                </h2>
                <p className={classes.subtitle}>Người ở hàng gọi người ở cột như thế nào</p>
              </div>
              {save.isPending ? (
                <span className={classes.saving} role="status">
                  <span className={classes.spin} aria-hidden="true" />
                  Đang lưu…
                </span>
              ) : null}
            </div>
            {suggesting ? (
              <>
                <Notice tone="info" title="Hệ thống đang gợi ý cách xưng hô">
                  Bảng hiện ngay khi gợi ý xong, bạn không cần tải lại trang.
                </Notice>
                <div role="status" className={classes.analyzing}>
                  <span className={classes.spin} aria-hidden="true" />
                  Đang phân tích quan hệ giữa các nhân vật…
                </div>
                <MatrixSkeleton />
              </>
            ) : (
              <>
                {example ? (
                  <div role="status" className={classes.example}>
                    <span className={classes.exampleIcon} aria-hidden="true">
                      <IconInfo size={20} />
                    </span>
                    <span>
                      Ví dụ: <strong>{example.from}</strong> {example.verb}
                      {example.to ? (
                        <>
                          {' '}
                          <strong>{example.to}</strong>
                        </>
                      ) : null}{' '}
                      là{' '}
                      <span key={`${focus ?? ''}|${example.term}`} className={classes.term}>
                        “{example.term}”
                      </span>
                      .
                    </span>
                  </div>
                ) : null}
                <AddressMatrixTable
                  matrix={matrix}
                  edits={edits}
                  disabled={busy || proceed.isPending}
                  onCellChange={(from, to, value) => setCell(from, to, value)}
                  onSelfChange={(speakerId, value) => setSelf(speakerId, value)}
                  onCellReset={resetCell}
                  onSelfReset={resetSelf}
                  onFocusKey={setFocus}
                  onLeave={leave}
                />
              </>
            )}
          </section>
        )}
      </PageContainer>

      <ProcessingDialog
        opened={showDialog}
        kind="translate"
        percent={procState.percent}
        activeStep={procState.activeStep}
        done={procState.done && !proceed.isPending}
        onContinue={() => navigate(paths.jobEditor(jobId))}
        error={dialogError}
        errorActions={
          <Button component={Link} to={paths.job(jobId)}>
            Xem tiến độ
          </Button>
        }
        onClose={() => {
          setDialogOpen(false);
          setDialogDismissed(true);
        }}
      />
    </>
  );
}

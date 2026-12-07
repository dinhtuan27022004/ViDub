import { Button, Drawer } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import {
  applySavedMatrixToCache,
  approveAddressMatrix,
  isApproveQueued,
  mergeSavedMatrix,
  saveAddressMatrix,
  type AddressMatrixSaved,
} from '@/api/address';
import { conflictCurrent, hasErrorCode, isApiError } from '@/api/client';
import { addressMatrixQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { AddressMatrix, Job } from '@/api/types';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconInfo } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';

import classes from './Address.module.css';
import { AddressMatrixTable } from './AddressMatrixTable';
import {
  buildUpdate,
  cellKey,
  defaultFocus,
  dropSent,
  exampleParts,
  hasPending,
  NO_EDITS,
  type PendingEdits,
} from './addressModel';

/** Câu riêng cho lỗi khi áp dụng cách xưng hô. */
const APPLY_ERRORS = {
  JOB_BUSY: {
    title: 'Video đang được xử lý',
    text: 'Bạn đợi hệ thống lồng tiếng sẵn xong rồi áp dụng cách xưng hô nhé.',
  },
  TASK_ALREADY_PENDING: {
    title: 'Hệ thống vẫn đang chọn cách xưng hô',
    text: 'Bạn đợi bảng hiện đủ rồi thử lại nhé.',
  },
} as const;

type Outcome = { kind: 'retranslate'; segments: number; kept: number } | { kind: 'saved' };

interface AddressMatrixDrawerProps {
  jobId: string;
  job: Job | undefined;
  opened: boolean;
  onClose: () => void;
}

/**
 * Ngăn kéo "Cách xưng hô" trong Duyệt phụ đề (docs/adr/1009): máy đã tự chọn cách các nhân vật gọi nhau trước khi
 * dịch; người dùng sửa ô (lưu bằng PUT kèm version khi rời ô) rồi bấm Áp dụng: lưu phần còn lại và duyệt, máy dịch
 * lại các câu đổi xưng hô (câu đã sửa tay giữ nguyên, chỉ gắn cờ lệch xưng hô).
 */
export function AddressMatrixDrawer({ jobId, job, opened, onClose }: AddressMatrixDrawerProps) {
  const client = useQueryClient();
  const matrixQuery = useQuery({
    ...addressMatrixQuery(jobId),
    enabled: opened && Boolean(jobId),
    retry: (count, error) => !(isApiError(error) && error.status === 404) && count < 2,
  });

  const [edits, setEdits] = useState<PendingEdits>(NO_EDITS);
  const [focus, setFocus] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  const matrix = matrixQuery.data;
  const busy = job?.status === 'queued' || job?.status === 'running';
  const suggesting = matrix?.status === 'suggesting';
  const notReady = job?.status === 'awaiting_speakers';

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

  const apply = useMutation({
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
      setOutcome(null);
    },
    onSuccess: (res) => {
      client.setQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId), (old) =>
        old ? { ...old, approved_version: res.approved_version } : old,
      );
      void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId) });
      if (isApproveQueued(res)) {
        setOutcome({ kind: 'saved' });
        return;
      }
      const segments = res.tasks.reduce((sum, t) => sum + t.segments, 0);
      setOutcome(segments > 0 || res.kept_manual_edits > 0 ? { kind: 'retranslate', segments, kept: res.kept_manual_edits } : { kind: 'saved' });
      void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
    },
    onError: (error) => {
      if (!onConflict(error)) setActionError(error);
    },
  });

  const leave = () => {
    if (save.isPending || apply.isPending || !matrix || !hasPending(edits)) return;
    if (!buildUpdate(matrix, edits)) return;
    save.mutate(edits);
  };

  const setCell = (from: string, to: string, value: string | null) => {
    setOutcome(null);
    setEdits((e) => ({ ...e, cells: { ...e.cells, [cellKey(from, to)]: value } }));
  };
  const setSelf = (speakerId: string, value: string | null) => {
    setOutcome(null);
    setEdits((e) => ({ ...e, self: { ...e.self, [speakerId]: value } }));
  };
  const resetCell = (from: string, to: string) => {
    const next = { ...edits, cells: { ...edits.cells, [cellKey(from, to)]: null } };
    setEdits(next);
    setFocus(cellKey(from, to));
    if (!save.isPending && !apply.isPending) save.mutate(next);
  };
  const resetSelf = (speakerId: string) => {
    const next = { ...edits, self: { ...edits.self, [speakerId]: null } };
    setEdits(next);
    setFocus(cellKey(speakerId, speakerId));
    if (!save.isPending && !apply.isPending) save.mutate(next);
  };

  /** Có thay đổi chưa áp dụng: ô đang sửa trên trang, hoặc bản đã lưu mới hơn bản đã duyệt. */
  const unapplied = hasPending(edits) || (matrix ? matrix.approved_version !== matrix.version : false);
  const example = matrix ? exampleParts(matrix, focus ?? defaultFocus(matrix), edits) : null;
  const locked = busy || notReady || suggesting;

  return (
    <Drawer
      opened={opened}
      onClose={() => {
        leave();
        onClose();
      }}
      position="right"
      size="xl"
      title="Cách xưng hô"
      aria-label="Cách xưng hô giữa các nhân vật"
    >
      <div className={classes.banners}>
        {notReady || suggesting ? (
          <Notice tone="info" title="Hệ thống đang chọn cách xưng hô">
            Bảng hiện ngay khi chọn xong, phụ đề sẽ được dịch theo cách xưng hô này.
          </Notice>
        ) : busy ? (
          <Notice tone="info" title="Video đang được xử lý">
            Bạn xem được cách xưng hô; đợi xử lý xong rồi sửa nhé.
          </Notice>
        ) : null}
        {conflict ? (
          <Notice
            tone="warning"
            role="alert"
            title="Cách xưng hô vừa được thay đổi"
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
        {outcome?.kind === 'retranslate' ? (
          <Notice tone="success" title="Đã áp dụng cách xưng hô">
            {outcome.segments > 0 ? `Đang dịch lại ${outcome.segments} câu theo cách xưng hô mới, phụ đề tự cập nhật khi xong.` : null}
            {outcome.kept > 0 ? ` ${outcome.kept} câu bạn đã sửa tay được giữ nguyên và gắn nhãn cần kiểm tra.` : null}
          </Notice>
        ) : outcome?.kind === 'saved' ? (
          <Notice tone="success" title="Đã áp dụng cách xưng hô">
            Không có câu nào cần dịch lại.
          </Notice>
        ) : null}
        {actionError ? <ErrorState variant="inline" error={actionError} overrides={APPLY_ERRORS} /> : null}
      </div>

      {matrixQuery.isPending ? (
        <div role="status" className={classes.analyzing}>
          <span className={classes.spin} aria-hidden="true" />
          Đang tải…
        </div>
      ) : matrixQuery.isError || !matrix ? (
        <ErrorState error={matrixQuery.error} onRetry={() => void matrixQuery.refetch()} />
      ) : (
        <section aria-labelledby="mx-drawer-title" className={classes.drawerBody}>
          <div className={classes.cardHead}>
            <p id="mx-drawer-title" className={classes.subtitle}>
              Người ở hàng gọi người ở cột như thế nào. Đường chéo là cách tự xưng.
            </p>
            {save.isPending ? (
              <span className={classes.saving} role="status">
                <span className={classes.spin} aria-hidden="true" />
                Đang lưu…
              </span>
            ) : null}
          </div>
          {example && !suggesting ? (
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
          {suggesting ? null : (
            <AddressMatrixTable
              matrix={matrix}
              edits={edits}
              disabled={locked || apply.isPending}
              onCellChange={(from, to, value) => setCell(from, to, value)}
              onSelfChange={(speakerId, value) => setSelf(speakerId, value)}
              onCellReset={resetCell}
              onSelfReset={resetSelf}
              onFocusKey={setFocus}
              onLeave={leave}
            />
          )}
          <div className={classes.drawerActions}>
            <Button variant="default" onClick={onClose}>
              Đóng
            </Button>
            <Button onClick={() => apply.mutate()} loading={apply.isPending} disabled={locked || save.isPending || !unapplied}>
              Áp dụng
            </Button>
          </div>
        </section>
      )}
    </Drawer>
  );
}

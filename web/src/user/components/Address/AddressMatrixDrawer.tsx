import { Button, Drawer } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';

import { applySavedMatrixToCache, saveAddressMatrix, type AddressMatrixSaved } from '@/api/address';
import { conflictCurrent, hasErrorCode, isApiError } from '@/api/client';
import { addressMatrixQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { AddressMatrix, Job } from '@/api/types';
import type { SpeakerGender } from '@/api/address';
import { ErrorState } from '@/shared/components/ErrorState';
import { Notice } from '@/shared/components/Notice';

import classes from './Address.module.css';
import type { AddressApplied } from './addressApply';
import { AddressMatrixTable } from './AddressMatrixTable';
import { StorySummary } from './StorySummary';
import {
  buildUpdate,
  cellKey,
  dropSent,
  genderChangeNote,
  genderValue,
  hasPending,
  NO_EDITS,
  type PendingEdits,
} from './addressModel';

interface AddressMatrixDrawerProps {
  jobId: string;
  job: Job | undefined;
  opened: boolean;
  onClose: () => void;
  /** Máy đang sửa phụ đề theo lần đổi trước. */
  busy: boolean;
  /** Lưu và duyệt các chỗ sửa (trang Sửa phụ đề theo dõi task, báo kết quả); null khi chưa áp dụng được. */
  onApply: (edits: PendingEdits) => Promise<AddressApplied | null>;
}

/**
 * Ngăn kéo "Cách xưng hô" trong Sửa phụ đề (docs/adr/1009, 1033, 1035, 1036): ma trận người nói × người được gọi,
 * ô chéo là tự xưng, đầu hàng sửa được giới tính. Người dùng sửa ô (lưu bằng
 * PUT kèm version khi rời ô) rồi bấm "Sửa phụ đề theo bảng này", hoặc đóng ngăn kéo: các chỗ sửa được áp dụng luôn,
 * máy sửa phụ đề các câu đổi xưng hô (câu đã sửa tay chỉ đổi từ xưng hô, phần còn lại giữ nguyên).
 */
export function AddressMatrixDrawer({ jobId, job, opened, onClose, busy: applying, onApply }: AddressMatrixDrawerProps) {
  const client = useQueryClient();
  const matrixQuery = useQuery({
    ...addressMatrixQuery(jobId),
    enabled: opened && Boolean(jobId),
    retry: (count, error) => !(isApiError(error) && error.status === 404) && count < 2,
  });

  const [edits, setEdits] = useState<PendingEdits>(NO_EDITS);
  const [conflict, setConflict] = useState(false);
  /** Dòng báo đổi từ gọi sau khi sửa giới tính, khoá speaker_id. */
  const [genderNotes, setGenderNotes] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState<unknown>(null);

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

  const afterSave = (saved: AddressMatrixSaved, sent: PendingEdits, before: AddressMatrix | undefined) => {
    applySavedMatrixToCache(client, jobId, saved);
    const after = client.getQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId));
    // Chỉ báo cho nhân vật thật sự đổi giới tính; bấm lại giới tính đang có thì không có gì để báo.
    const regendered = Object.keys(sent.genders ?? {}).filter(
      (id) => before && after && genderValue(before, id, NO_EDITS) !== genderValue(after, id, NO_EDITS),
    );
    if (before && after && regendered.length > 0) {
      setGenderNotes((notes) => ({
        ...notes,
        ...Object.fromEntries(regendered.map((id) => [id, genderChangeNote(before, after, id)])),
      }));
    }
    setEdits((current) => dropSent(current, sent));
    setConflict(false);
  };

  const save = useMutation({
    mutationFn: async (sent: PendingEdits) => {
      const current = client.getQueryData<AddressMatrix>(qk.jobs.addressMatrix(jobId));
      const body = current ? buildUpdate(current, sent) : null;
      return { saved: body ? await saveAddressMatrix(jobId, body) : null, sent, before: current };
    },
    onSuccess: ({ saved, sent, before }) => {
      if (saved) afterSave(saved, sent, before);
      else setEdits((current) => dropSent(current, sent));
    },
    onError: (error) => {
      if (!onConflict(error)) setActionError(error);
    },
  });

  /** Lần lưu đang chạy (rời ô): áp dụng đợi nó xong để không gửi PUT trùng. */
  const savingRef = useRef<Promise<unknown> | null>(null);
  const runSave = (sent: PendingEdits) => {
    savingRef.current = save.mutateAsync(sent).catch(() => undefined);
  };

  const apply = useMutation({
    mutationFn: async (sent: PendingEdits) => {
      await savingRef.current;
      const applied = await onApply(sent);
      return { applied, sent };
    },
    onMutate: () => setActionError(null),
    onSuccess: ({ applied, sent }) => {
      if (applied) setEdits((now) => dropSent(now, sent));
    },
  });

  const leave = () => {
    if (save.isPending || apply.isPending || !matrix || !hasPending(edits)) return;
    if (!buildUpdate(matrix, edits)) return;
    runSave(edits);
  };

  const setCell = (from: string, to: string, value: string | null) => {
    setEdits((e) => ({ ...e, cells: { ...e.cells, [cellKey(from, to)]: value } }));
  };
  const setSelf = (speakerId: string, value: string | null) => {
    setEdits((e) => ({ ...e, self: { ...e.self, [speakerId]: value } }));
  };
  const resetCell = (from: string, to: string) => {
    const next = { ...edits, cells: { ...edits.cells, [cellKey(from, to)]: null } };
    setEdits(next);
    if (!save.isPending && !apply.isPending) runSave(next);
  };
  const resetSelf = (speakerId: string) => {
    const next = { ...edits, self: { ...edits.self, [speakerId]: null } };
    setEdits(next);
    if (!save.isPending && !apply.isPending) runSave(next);
  };
  /** Sửa giới tính: lưu ngay (đợi lần lưu đang chạy nếu có) để thấy luôn các từ gọi đổi theo. */
  const changeGender = (speakerId: string, gender: SpeakerGender) => {
    const next: PendingEdits = { ...edits, genders: { ...edits.genders, [speakerId]: gender } };
    setEdits(next);
    setGenderNotes(({ [speakerId]: _old, ...rest }) => rest);
    const previous = savingRef.current;
    savingRef.current = (async () => {
      await previous;
      await save.mutateAsync(next).catch(() => undefined);
    })();
  };

  /** Có thay đổi chưa áp dụng: ô đang sửa trên trang, hoặc bản đã lưu mới hơn bản đã duyệt. */
  const unapplied = hasPending(edits) || (matrix ? matrix.approved_version !== matrix.version : false);
  const locked = busy || notReady || suggesting;
  const canApply = !locked && !applying && !apply.isPending && unapplied && !conflict;

  /**
   * Đóng ngăn kéo là xong việc: chỗ sửa chưa áp dụng được áp dụng luôn (đợi lần lưu đang chạy nếu có), phụ đề được sửa
   * theo; trang Sửa phụ đề báo kết quả.
   */
  const close = () => {
    if (canApply) apply.mutate(edits);
    else leave();
    onClose();
  };

  return (
    <Drawer
      opened={opened}
      onClose={close}
      position="right"
      size="xl"
      title="Cách xưng hô"
      aria-label="Cách xưng hô giữa các nhân vật"
      classNames={{ title: classes.drawerTitle }}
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
                <Button size="sm" onClick={() => runSave(edits)} loading={save.isPending} disabled={!hasPending(edits)}>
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
        {applying ? (
          <Notice tone="info" title="Đang sửa phụ đề theo cách xưng hô mới">
            Bạn đợi xong (thường dưới một phút) rồi đổi tiếp nhé.
          </Notice>
        ) : null}
        {actionError ? <ErrorState variant="inline" error={actionError} /> : null}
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
          <div className={classes.intro}>
            <p id="mx-drawer-title" className={classes.subtitle}>
              Mỗi hàng là một nhân vật: gọi người ở cột thế nào, ô chéo là cách tự xưng. Máy đoán sai giới tính thì
              bấm Nam hoặc Nữ, các từ gọi đổi theo ngay.
            </p>
            <div className={classes.legendRow}>
              <ul className={classes.legend} aria-label="Chú giải các ô">
                <li>
                  <span className={classes.legendSwatch} data-kind="self" aria-hidden="true" />
                  Tự xưng
                </li>
                <li>
                  <span className={classes.legendSwatch} data-kind="edited" aria-hidden="true" />
                  Bạn đã sửa
                </li>
                <li>
                  <span className={classes.legendSwatch} data-kind="none" aria-hidden="true" />
                  Không nói với nhau
                </li>
              </ul>
              {save.isPending ? (
                <span className={classes.saving} role="status">
                  <span className={classes.spin} aria-hidden="true" />
                  Đang lưu…
                </span>
              ) : null}
            </div>
          </div>
          {job?.story && !suggesting ? <StorySummary story={job.story} speakers={matrix.speakers} /> : null}
          {suggesting ? null : (
            <AddressMatrixTable
              matrix={matrix}
              edits={edits}
              disabled={locked || applying || apply.isPending}
              onCellChange={(from, to, value) => setCell(from, to, value)}
              onSelfChange={(speakerId, value) => setSelf(speakerId, value)}
              onCellReset={resetCell}
              onSelfReset={resetSelf}
              onGenderChange={changeGender}
              notes={genderNotes}
              onLeave={leave}
            />
          )}
          <div className={classes.drawerActions}>
            <p className={classes.drawerHint}>
              Bấm nút này hoặc đóng ngăn là phụ đề được sửa theo; câu bạn đã sửa tay chỉ đổi từ xưng hô.
            </p>
            <div className={classes.drawerButtons}>
              <Button variant="default" onClick={close}>
                Đóng
              </Button>
              <Button onClick={close} loading={apply.isPending} disabled={!canApply}>
                Sửa phụ đề theo bảng này
              </Button>
            </div>
          </div>
        </section>
      )}
    </Drawer>
  );
}

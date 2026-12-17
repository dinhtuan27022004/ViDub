/**
 * Hộp xác nhận ngay dưới nút (mục 5.17 của prototype, JobsGold.dc.html .cdlg) cho ba thao tác trên một video của Dự án của tôi:
 * Xoá video (DELETE), Huỷ lồng tiếng (POST cancel) và Lồng lại (POST rerun, kèm báo giá credit).
 */
import { Button, SegmentedControl } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { hasErrorCode } from '@/api/client';
import {
  cancelJob,
  capabilitiesQuery,
  deleteJob,
  estimateQuery,
  rerunJob,
  type RerunBody,
} from '@/api/jobs';
import { jobQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { JobListItem, JobStatusCounts, SourceLang } from '@/api/types';
import { ConfirmDialog } from '@/shared/components/ConfirmDialog';
import { friendlyError } from '@/shared/errors';
import { formatCredits } from '@/shared/format';
import { paths } from '@/shared/routes';

import classes from './Jobs.module.css';
import { cancelMessage, deleteMessage, type JobMessage } from './jobMessages';
import { heldCredits, refundedCredits } from './jobPresentation';
import { IconCoinMark } from './localIcons';
import { planRerun, rerunCreditText } from './rerunPlan';

export type JobActionKind = 'delete' | 'cancel' | 'rerun';

export interface JobActionDialogProps {
  item: JobListItem;
  kind: JobActionKind;
  /** status_counts của danh sách: biết tài khoản đã đủ số video đang xử lý chưa. */
  statusCounts: JobStatusCounts | null;
  onClose: () => void;
  onDone: (message: JobMessage) => void;
  /** Tiêu đề hộp là h3 trong bảng, h4 trong thẻ (thẻ đã có h3). */
  headingLevel?: 3 | 4;
}

const LANG_PICK: readonly { value: Exclude<SourceLang, 'auto'>; label: string }[] = [
  { value: 'en', label: 'Tiếng Anh' },
  { value: 'zh', label: 'Tiếng Trung' },
];

const DEFAULT_ACTIVE_PER_USER = 2;

/** Làm mới mọi thứ một thao tác trên video có thể đổi: danh sách, Trang chủ, số dư, lịch sử credit. */
function useRefreshAfterAction() {
  const client = useQueryClient();
  return (jobId: string, removed = false) => {
    if (removed) client.removeQueries({ queryKey: qk.jobs.detail(jobId) });
    else void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
    void client.invalidateQueries({ queryKey: qk.jobs.lists() });
    void client.invalidateQueries({ queryKey: qk.dashboard() });
    void client.invalidateQueries({ queryKey: qk.credits.all() });
    void client.invalidateQueries({ queryKey: qk.auth.me() });
  };
}

export function JobActionDialog(props: JobActionDialogProps) {
  switch (props.kind) {
    case 'delete':
      return <DeleteDialog {...props} />;
    case 'cancel':
      return <CancelDialog {...props} />;
    case 'rerun':
      return <RerunDialog {...props} />;
  }
}

/* ------------------------------------------------------------------ xoá */

function DeleteDialog({ item, onClose, onDone, headingLevel }: JobActionDialogProps) {
  const refresh = useRefreshAfterAction();
  const mutation = useMutation({
    mutationFn: () => deleteJob(item.id),
    onSuccess: () => {
      refresh(item.id, true);
      onDone(deleteMessage(item));
    },
    onError: (error) => {
      refresh(item.id);
      if (hasErrorCode(error, 'JOB_BUSY')) {
        onDone({
          tone: 'danger',
          title: `Chưa xoá được “${item.title}”`,
          text: 'Video đang được xử lý. Bạn huỷ lồng tiếng trước rồi xoá nhé.',
        });
        return;
      }
      const friendly = friendlyError(error);
      onDone({ tone: 'danger', title: `Chưa xoá được “${item.title}”`, text: `${friendly.title}. ${friendly.text}` });
    },
  });

  const held = heldCredits(item.billing);
  const refunded = refundedCredits(item.billing);
  let note: { tone: 'warning' | 'info'; text: string } | null = null;
  if ((item.status === 'awaiting_review' || item.status === 'awaiting_speakers') && held > 0) {
    note = {
      tone: 'warning',
      text: `Những câu bạn đã sửa (nếu có) cũng bị xoá. ${formatCredits(held)} đang giữ tạm được hoàn lại cho bạn.`,
    };
  } else if (item.credits_spent > 0) {
    note = { tone: 'info', text: `Xoá video không hoàn lại ${formatCredits(item.credits_spent)} đã dùng cho video này.` };
  } else if (refunded > 0) {
    note = {
      tone: 'info',
      text: `Số dư của bạn không đổi: ${formatCredits(refunded)} của video này đã được hoàn lại trước đó.`,
    };
  }

  return (
    <ConfirmDialog
      opened
      className={`${classes.above} ${classes.confirm}`}
      headingLevel={headingLevel}
      icon="trash"
      tone="danger"
      title={`Xoá video “${item.title}”?`}
      description="Video, phụ đề và các bản lồng tiếng sẽ bị xoá. Bạn không thể khôi phục lại."
      cancelLabel="Giữ lại"
      confirmLabel="Xoá video"
      loading={mutation.isPending}
      onCancel={onClose}
      onConfirm={() => mutation.mutate()}
    >
      {note ? (
        <div className={classes.note} data-tone={note.tone}>
          {note.text}
        </div>
      ) : null}
    </ConfirmDialog>
  );
}

/* ------------------------------------------------------------------ huỷ */

function CancelDialog({ item, onClose, onDone, headingLevel }: JobActionDialogProps) {
  const refresh = useRefreshAfterAction();
  const [stopped, setStopped] = useState(false);
  const mutation = useMutation({
    mutationFn: () => cancelJob(item.id),
    onSuccess: (res) => {
      refresh(item.id);
      const refunded = res.data.billing?.status === 'released' ? res.data.billing.credits : null;
      onDone(cancelMessage(item, res.status, refunded));
    },
    onError: (error) => {
      refresh(item.id);
      if (hasErrorCode(error, 'JOB_NOT_CANCELLABLE')) {
        setStopped(true);
        return;
      }
      const friendly = friendlyError(error);
      onDone({ tone: 'danger', title: `Chưa huỷ được “${item.title}”`, text: `${friendly.title}. ${friendly.text}` });
    },
  });

  if (stopped) {
    // Video vừa xong hoặc vừa dừng trong lúc hộp đang mở.
    return (
      <ConfirmDialog
        opened
        className={`${classes.above} ${classes.confirm}`}
        headingLevel={headingLevel}
        icon="info"
        tone="primary"
        title={`Không còn huỷ được “${item.title}”`}
        description="Video này vừa xong hoặc đã dừng nên không còn gì để huỷ."
        cancelLabel="Đóng"
        confirmLabel="Đóng"
        hideConfirm
        onCancel={onClose}
        onConfirm={onClose}
      />
    );
  }

  const held = heldCredits(item.billing);
  let description: string;
  if (item.status === 'running') {
    description = 'Hệ thống dừng trong vài giây. Phần đã làm xong được giữ lại, bạn lồng lại sau vẫn được.';
  } else if (item.status === 'queued') {
    description = 'Video chưa bắt đầu nên được huỷ ngay.';
  } else {
    description =
      'Video đang chờ bạn duyệt nên được huỷ ngay. Phụ đề và những câu bạn đã sửa vẫn được giữ để lồng lại sau.';
  }
  const waiting = item.status === 'awaiting_review' || item.status === 'awaiting_speakers';
  return (
    <ConfirmDialog
      opened
      className={`${classes.above} ${classes.confirm}`}
      headingLevel={headingLevel}
      icon="stop"
      tone="danger"
      title={`Huỷ lồng tiếng “${item.title}”?`}
      description={description}
      cancelLabel={waiting ? 'Không huỷ' : 'Tiếp tục lồng'}
      confirmLabel="Huỷ lồng tiếng"
      loading={mutation.isPending}
      onCancel={onClose}
      onConfirm={() => mutation.mutate()}
    >
      {held > 0 ? (
        <div className={classes.creditLine}>
          <span aria-hidden="true" className={`${classes.coin} ${classes.creditIcon}`}>
            <IconCoinMark size={12} />
          </span>
          <span>{formatCredits(held)} đang giữ tạm được hoàn lại cho bạn.</span>
        </div>
      ) : null}
    </ConfirmDialog>
  );
}

/* ------------------------------------------------------------------ lồng lại */

function RerunDialog({ item, statusCounts, onClose, onDone, headingLevel }: JobActionDialogProps) {
  const refresh = useRefreshAfterAction();
  const job = useQuery(jobQuery(item.id));
  const capabilities = useQuery(capabilitiesQuery());
  const [lang, setLang] = useState<Exclude<SourceLang, 'auto'> | ''>('');
  const [busyText, setBusyText] = useState<{ title: string; text: string } | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);

  const defaultAdapter = capabilities.data?.tts.engine ?? null;
  // Chờ capabilities trả về (hoặc lỗi) rồi mới lập kế hoạch: nếu lập sớm, bộ giọng mặc định còn trống nên hộp báo
  // giá và gửi rerun theo kế hoạch sai (làm lại từ đầu thay vì lồng lại bằng bộ giọng mặc định).
  const plan = job.data && !capabilities.isPending ? planRerun(job.data, defaultAdapter) : null;
  const estimate = useQuery({
    ...estimateQuery({
      job_id: item.id,
      from_stage: plan?.body.from_stage ?? null,
      tts_adapter: plan?.ttsAdapter ?? null,
    }),
    enabled: plan !== null,
  });

  const mutation = useMutation({
    mutationFn: (body: RerunBody) => rerunJob(item.id, body),
    onSuccess: (res) => {
      refresh(item.id);
      const credits = res.billing?.status === 'held' ? res.billing.credits : 0;
      onDone({
        tone: 'info',
        title: `Đã bắt đầu lồng lại “${item.title}”`,
        text: `Video sẽ bắt đầu sau vài giây. ${
          credits > 0 ? `Đã giữ tạm ${formatCredits(credits)}, chỉ bị trừ khi video lồng xong.` : 'Lần này miễn phí.'
        } Bạn có thể đóng trang, hệ thống vẫn chạy và báo khi xong.`,
      });
    },
    onError: (error) => {
      if (hasErrorCode(error, 'QUEUE_FULL')) {
        setBusyText(friendlyError(error));
        return;
      }
      if (hasErrorCode(error, 'INSUFFICIENT_CREDITS', 'PRICE_CHANGED')) {
        void estimate.refetch();
      }
      const friendly = friendlyError(error);
      setErrorText(`${friendly.title}. ${friendly.text}`);
    },
  });

  const activePerUser = capabilities.data?.limits.max_active_jobs_per_user ?? DEFAULT_ACTIVE_PER_USER;
  const active = statusCounts ? statusCounts.queued + statusCounts.running : 0;
  const userBusy = active >= activePerUser;
  const busy =
    busyText ??
    (userBusy
      ? {
          title: `Bạn đang có ${active} video đang xử lý`,
          text: 'Bạn đợi một video xong rồi lồng lại nhé, bạn chưa bị trừ credit nào.',
        }
      : null);
  const est = estimate.data;
  const short = est ? !est.enough : false;
  const loadingPlan = job.isPending || capabilities.isPending || (plan !== null && estimate.isPending);
  const failedToLoad = job.isError || estimate.isError;
  const hasConfirm = !short && !busy && !failedToLoad;
  const confirmDisabled = loadingPlan || (plan?.needLang === true && !lang);

  const confirm = () => {
    if (!plan || !est) return;
    setErrorText(null);
    const body: RerunBody = { ...plan.body, expected_credits: est.credits };
    if (plan.needLang && lang) body.options = { ...body.options, source_lang: lang };
    mutation.mutate(body);
  };

  return (
    <ConfirmDialog
      opened
      className={`${classes.above} ${classes.confirm}`}
      headingLevel={headingLevel}
      icon="rerun"
      tone="primary"
      title={`Lồng lại “${item.title}”?`}
      description={plan?.description ?? 'Đang chuẩn bị…'}
      kept={plan?.kept ?? undefined}
      cancelLabel="Để sau"
      confirmLabel={plan?.confirmLabel ?? 'Lồng lại'}
      hideConfirm={!hasConfirm}
      confirmDisabled={confirmDisabled}
      loading={mutation.isPending}
      onCancel={onClose}
      onConfirm={confirm}
      extraAction={
        plan?.voiceRetry && !short ? (
          <Button component={Link} to={paths.jobSpeakers(item.id)} variant="default">
            Chọn đoạn mẫu khác
          </Button>
        ) : undefined
      }
      footnote={hasConfirm && plan?.needLang && !lang ? 'Bạn chọn ngôn ngữ của video trước khi lồng lại nhé.' : undefined}
    >
      {plan?.note ? (
        <div className={classes.note} data-tone={plan.note.tone}>
          {plan.note.text}
        </div>
      ) : null}
      {plan?.needLang ? (
        <div>
          <div id={`lang-${item.id}`} className={classes.langLabel}>
            Ngôn ngữ trong video
          </div>
          <SegmentedControl
            aria-labelledby={`lang-${item.id}`}
            value={lang}
            onChange={(value) => setLang(value as Exclude<SourceLang, 'auto'>)}
            data={LANG_PICK.map((o) => ({ value: o.value, label: o.label }))}
          />
        </div>
      ) : null}
      {failedToLoad ? (
        <div className={classes.note} data-tone="danger">
          Chưa tải được thông tin để lồng lại. Bạn đóng hộp này rồi thử lại sau ít phút nhé.
        </div>
      ) : null}
      {est && !short && !busy ? (
        <div className={classes.creditLine}>
          <span aria-hidden="true" className={`${classes.coin} ${classes.creditIcon}`}>
            <IconCoinMark size={12} />
          </span>
          <span>{rerunCreditText(est)}</span>
        </div>
      ) : null}
      {est && short ? (
        <div className={classes.short}>
          <span className={classes.shortTitle}>
            Bạn cần {formatCredits(est.credits)}, hiện có {formatCredits(est.balance)}
          </span>
          <Button component={Link} to={paths.credits} variant="default" size="sm">
            Nạp thêm credit
          </Button>
        </div>
      ) : null}
      {busy && !short ? (
        <div className={classes.note} data-tone="warning">
          <span className={classes.noteTitle}>{busy.title}</span>
          {busy.text}
        </div>
      ) : null}
      {errorText ? (
        <div className={classes.note} data-tone="danger" role="alert">
          {errorText}
        </div>
      ) : null}
    </ConfirmDialog>
  );
}

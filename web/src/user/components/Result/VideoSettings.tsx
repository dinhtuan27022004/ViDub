import { Button, Drawer } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import { estimateQuery, rerunJob } from '@/api/jobs';
import { qk } from '@/api/queryKeys';
import type { Job, Segment, StageName } from '@/api/types';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconChevronRight, IconRefresh } from '@/shared/components/icons';
import { formatCredits } from '@/shared/format';
import { paths } from '@/shared/routes';

import { reviewSummary, type ReviewReason } from '../Editor/editorModel';
import classes from './VideoSettings.module.css';

/** Tham số URL của Duyệt phụ đề: chỉ hiện câu máy đánh dấu nên xem lại. */
export const EDITOR_REVIEW_PARAM = 'can-xem-lai';

const REASON_LABEL: Record<ReviewReason, string> = {
  missing: 'chưa có lời Việt, đang phát tiếng gốc',
  voice: 'giọng đọc chưa khớp lời',
  suggestion: 'máy có gợi ý sửa bản dịch',
  address: 'xưng hô có thể chưa khớp',
  speaker: 'người nói chưa chắc',
  hearing: 'có thể nghe nhầm lời gốc',
  too_long: 'dài so với lúc nhân vật nói',
};

const REASON_ORDER: readonly ReviewReason[] = [
  'missing',
  'voice',
  'suggestion',
  'address',
  'speaker',
  'hearing',
  'too_long',
];

/** Tổng số giây lời máy chưa nhận ra (ADR 1013), làm tròn. */
function uncoveredSeconds(job: Job): number {
  return Math.round((job.uncovered_speech ?? []).reduce((sum, span) => sum + Math.max(0, span.end - span.start), 0));
}

type RedoKind = 'diarize' | 'translate';

const REDO: Record<RedoKind, { title: string; text: string; confirm: string; from: StageName }> = {
  diarize: {
    title: 'Nhận lại nhân vật',
    text: 'Máy nhận lại ai đang nói, rồi dịch và lồng tiếng lại cả video. Câu bạn đã sửa tay được giữ nguyên.',
    confirm: 'Nhận lại và lồng lại',
    from: 'diarize',
  },
  translate: {
    title: 'Dịch lại cả video',
    text: 'Máy đọc lại kịch bản, dịch và lồng tiếng lại cả video. Câu bạn đã sửa tay được giữ nguyên.',
    confirm: 'Dịch lại và lồng lại',
    from: 'translate',
  },
};

function EditLink({ to, title, text, onClick }: { to: string; title: string; text: string; onClick: () => void }) {
  return (
    <Link to={to} className={classes.item} onClick={onClick}>
      <span className={classes.itemText}>
        <span className={classes.itemTitle}>{title}</span>
        <span className={classes.itemHint}>{text}</span>
      </span>
      <IconChevronRight size={20} />
    </Link>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={classes.section} aria-label={title}>
      <h3 className={classes.sectionTitle}>{title}</h3>
      {children}
    </section>
  );
}

function RedoAction({ jobId, kind, disabled }: { jobId: string; kind: RedoKind; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const client = useQueryClient();
  const def = REDO[kind];
  const estimate = useQuery({ ...estimateQuery({ job_id: jobId, from_stage: def.from }), enabled: open });
  const credits = estimate.data && !estimate.data.free ? estimate.data.credits : 0;
  const run = useMutation({
    mutationFn: () =>
      rerunJob(jobId, {
        from_stage: def.from,
        keep_manual_edits: true,
        ...(estimate.data ? { expected_credits: estimate.data.credits } : {}),
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
      void client.invalidateQueries({ queryKey: qk.jobs.lists() });
      void client.invalidateQueries({ queryKey: qk.credits.all() });
      navigate(paths.job(jobId));
    },
  });
  return (
    <div className={classes.redo}>
      <button
        type="button"
        className={classes.item}
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
      >
        <span className={classes.itemText}>
          <span className={classes.itemTitle}>{def.title}</span>
          <span className={classes.itemHint}>{def.text}</span>
        </span>
        <IconRefresh size={20} />
      </button>
      {open ? (
        <div className={classes.confirm}>
          <p className={classes.cost}>
            {estimate.isPending
              ? 'Đang báo giá…'
              : credits > 0
                ? `Lần này tốn ${formatCredits(credits)}.`
                : 'Miễn phí, không trừ credit.'}
          </p>
          {run.isError ? <ErrorState variant="inline" error={run.error} /> : null}
          <div className={classes.confirmActions}>
            <Button variant="default" onClick={() => setOpen(false)}>
              Thôi
            </Button>
            <Button onClick={() => run.mutate()} loading={run.isPending} disabled={estimate.isPending}>
              {def.confirm}
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export interface VideoSettingsProps {
  jobId: string;
  job: Job;
  segments: readonly Segment[];
  opened: boolean;
  onClose: () => void;
  /** Có câu sửa sau lần tạo video gần nhất. */
  stale: boolean;
  /** "miễn phí" hoặc "tốn 6 credit"; null khi chưa có báo giá. */
  cost: string | null;
  onRebuild: () => void;
  rebuilding: boolean;
}

/**
 * Ngăn kéo "Cài đặt" của trang video (docs/adr/1010): video đã lồng tiếng xong trước, mọi chức năng chỉnh sửa gom ở
 * đây: Nhân vật và giọng, Sửa phụ đề, Cách xưng hô; số câu máy đánh dấu nên xem lại; nhận lại nhân vật hay dịch lại cả
 * video; tạo lại video với các thay đổi.
 */
export function VideoSettings({ jobId, job, segments, opened, onClose, stale, cost, onRebuild, rebuilding }: VideoSettingsProps) {
  const busy = job.status === 'queued' || job.status === 'running';
  const summary = reviewSummary(segments);
  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      size="md"
      title="Cài đặt video"
      classNames={{ title: classes.drawerTitle }}
    >
      <div className={classes.body}>
        {busy ? (
          <p className={classes.busy}>Video đang được xử lý. Bạn đợi xong rồi chỉnh sửa nhé.</p>
        ) : null}
        <Section title="Chỉnh sửa">
          <EditLink
            to={paths.jobSpeakers(jobId)}
            title="Nhân vật và giọng"
            text="Đổi tên, chọn giọng, chọn lại đoạn mẫu, gộp hoặc tách nhân vật."
            onClick={onClose}
          />
          <EditLink
            to={paths.jobEditor(jobId)}
            title="Sửa phụ đề"
            text="Sửa lời Việt từng câu, nghe thử giọng mới, rút gọn câu dài."
            onClick={onClose}
          />
          <EditLink
            to={paths.jobEditorAddress(jobId)}
            title="Cách xưng hô"
            text="Sửa cách các nhân vật gọi nhau, máy dịch lại các câu liên quan."
            onClick={onClose}
          />
        </Section>

        <Section title="Câu nên xem lại">
          {uncoveredSeconds(job) > 0 ? (
            <p className={classes.muted}>
              Có khoảng {uncoveredSeconds(job)} giây lời thoại máy chưa nhận ra nên video giữ tiếng gốc ở đó.
            </p>
          ) : null}
          {summary.total === 0 ? (
            <p className={classes.muted}>Máy không thấy câu nào cần xem lại.</p>
          ) : (
            <>
              <p className={classes.reviewLead}>Máy đánh dấu {summary.total} câu nên xem lại:</p>
              <ul className={classes.reasons}>
                {REASON_ORDER.filter((r) => summary[r] > 0).map((r) => (
                  <li key={r}>
                    {summary[r]} câu {REASON_LABEL[r]}
                  </li>
                ))}
              </ul>
              <Button
                component={Link}
                to={`${paths.jobEditor(jobId)}?${EDITOR_REVIEW_PARAM}=1`}
                variant="default"
                onClick={onClose}
              >
                Xem các câu này
              </Button>
            </>
          )}
        </Section>

        <Section title="Làm lại">
          <RedoAction jobId={jobId} kind="diarize" disabled={busy} />
          <RedoAction jobId={jobId} kind="translate" disabled={busy} />
        </Section>

        <div className={classes.footer}>
          <Button fullWidth size="md" onClick={onRebuild} loading={rebuilding} disabled={!stale || busy}>
            Tạo lại video với các thay đổi{stale && cost ? ` · ${cost}` : ''}
          </Button>
          <p className={classes.muted}>
            {stale
              ? 'Chỉ câu đã sửa được đọc lại, bản hiện tại vẫn xem và tải được tới khi bản mới xong.'
              : 'Chưa có thay đổi nào. Sửa xong ở các mục trên thì bấm nút này để có video mới.'}
          </p>
        </div>
      </div>
    </Drawer>
  );
}

import { Button, Popover, Tooltip } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import { estimateQuery, rerunJob } from '@/api/jobs';
import { qk } from '@/api/queryKeys';
import type { Job, StageName } from '@/api/types';
import { ErrorState } from '@/shared/components/ErrorState';
import {
  IconRefresh,
  IconSettings,
  IconSubtitles,
  IconTranslate,
  IconUsers,
} from '@/shared/components/icons';
import { formatCredits } from '@/shared/format';
import { paths } from '@/shared/routes';

import classes from './VideoSettings.module.css';

/** Tham số URL của Duyệt phụ đề: chỉ hiện câu máy đánh dấu nên xem lại. */
export const EDITOR_REVIEW_PARAM = 'can-xem-lai';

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

function ToolIcon({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Tooltip label={label} withinPortal={false} openDelay={150}>
      {children}
    </Tooltip>
  );
}

function RedoConfirm({ jobId, kind, onCancel }: { jobId: string; kind: RedoKind; onCancel: () => void }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const def = REDO[kind];
  const estimate = useQuery(estimateQuery({ job_id: jobId, from_stage: def.from }));
  const credits = estimate.data && !estimate.data.free ? estimate.data.credits : 0;
  const run = useMutation({
    mutationFn: () =>
      rerunJob(jobId, {
        from_stage: def.from,
        keep_manual_edits: true,
        ...(estimate.data ? { expected_credits: estimate.data.credits } : {}),
      }),
    onSuccess: () => {
      void client.invalidateQueries({
        queryKey: qk.jobs.detail(jobId),
        exact: true,
      });
      void client.invalidateQueries({ queryKey: qk.jobs.lists() });
      void client.invalidateQueries({ queryKey: qk.credits.all() });
      navigate(paths.job(jobId));
    },
  });
  return (
    <div className={classes.confirm}>
      <p className={classes.confirmTitle}>{def.title}</p>
      <p className={classes.confirmText}>{def.text}</p>
      <p className={classes.cost}>
        {estimate.isPending
          ? 'Đang báo giá…'
          : credits > 0
            ? `Lần này tốn ${formatCredits(credits)}.`
            : 'Miễn phí, không trừ credit.'}
      </p>
      {run.isError ? <ErrorState variant="inline" error={run.error} /> : null}
      <div className={classes.confirmActions}>
        <Button variant="default" size="sm" onClick={onCancel}>
          Thôi
        </Button>
        <Button size="sm" onClick={() => run.mutate()} loading={run.isPending} disabled={estimate.isPending}>
          {def.confirm}
        </Button>
      </div>
    </div>
  );
}

export interface VideoSettingsProps {
  jobId: string;
  job: Job;
  opened: boolean;
  onChange: (opened: boolean) => void;
}

/**
 * Nút "Cài đặt" của trang video (docs/adr/1010): bấm vào mở một hàng icon chỉnh sửa gọn (Nhân vật và giọng, Sửa phụ
 * đề và xưng hô (docs/adr/1033); nhận lại nhân vật, dịch lại cả video), rê chuột vào icon để xem tên. Câu nên xem lại và nút tạo
 * lại video đã có ở banner của trang nên không lặp lại ở đây.
 */
export function VideoSettings({ jobId, job, opened, onChange }: VideoSettingsProps) {
  const busy = job.status === 'queued' || job.status === 'running';
  const [redo, setRedo] = useState<RedoKind | null>(null);
  const close = () => onChange(false);
  const edits = [
    {
      to: paths.jobSpeakers(jobId),
      label: 'Nhân vật và giọng',
      icon: <IconUsers size={22} />,
    },
    {
      to: paths.jobEditor(jobId),
      label: 'Sửa phụ đề và xưng hô',
      icon: <IconSubtitles size={22} />,
    },
  ];
  const redos: { kind: RedoKind; icon: ReactNode }[] = [
    { kind: 'diarize', icon: <IconRefresh size={22} /> },
    { kind: 'translate', icon: <IconTranslate size={22} /> },
  ];
  return (
    <Popover
      opened={opened}
      onChange={(v) => {
        onChange(v);
        if (!v) setRedo(null);
      }}
      position="bottom-end"
      shadow="md"
      radius="lg"
      withinPortal
    >
      <Popover.Target>
        <Button
          variant="default"
          size="md"
          leftSection={<IconSettings size={20} />}
          aria-expanded={opened}
          onClick={() => {
            onChange(!opened);
            setRedo(null);
          }}
        >
          Cài đặt
        </Button>
      </Popover.Target>
      <Popover.Dropdown className={classes.dropdown} aria-label="Chỉnh sửa video">
        {redo ? (
          <RedoConfirm jobId={jobId} kind={redo} onCancel={() => setRedo(null)} />
        ) : (
          <div className={classes.icons} role="toolbar" aria-label="Chỉnh sửa video">
            {edits.map((e) =>
              busy ? (
                <ToolIcon key={e.to} label={`${e.label} (đợi video xử lý xong)`}>
                  <button type="button" className={classes.icon} aria-label={e.label} disabled>
                    {e.icon}
                  </button>
                </ToolIcon>
              ) : (
                <ToolIcon key={e.to} label={e.label}>
                  <Link to={e.to} className={classes.icon} aria-label={e.label} onClick={close}>
                    {e.icon}
                  </Link>
                </ToolIcon>
              ),
            )}
            <span className={classes.divider} aria-hidden="true" />
            {redos.map((r) => (
              <ToolIcon key={r.kind} label={REDO[r.kind].title}>
                <button
                  type="button"
                  className={classes.icon}
                  aria-label={REDO[r.kind].title}
                  disabled={busy}
                  onClick={() => setRedo(r.kind)}
                >
                  {r.icon}
                </button>
              </ToolIcon>
            ))}
          </div>
        )}
      </Popover.Dropdown>
    </Popover>
  );
}

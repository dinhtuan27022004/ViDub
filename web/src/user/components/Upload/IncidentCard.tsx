import { Button, SegmentedControl, Select } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useId, useState } from 'react';
import { Link } from 'react-router-dom';

import { estimateQuery } from '@/api/jobs';
import type { Job, SourceLang } from '@/api/types';
import { formatDuration } from '@/shared/format';
import { paths } from '@/shared/routes';

import { IconChevronRightSmall, IconTriangleAlert } from '../Jobs/localIcons';

import { altVoiceHelp, type IncidentView } from './incident';
import classes from './Upload.module.css';

export interface IncidentCardProps {
  job: Job;
  view: IncidentView;
  lang: Exclude<SourceLang, 'auto'> | '';
  onLangChange: (lang: Exclude<SourceLang, 'auto'>) => void;
  /** "Lồng lại" trong "Lồng lại bằng giọng khác". */
  onRetryWith: (adapter: string, expectedCredits: number | null) => void;
  retrying: boolean;
}

const LANG_PICK: readonly { value: Exclude<SourceLang, 'auto'>; label: string }[] = [
  { value: 'en', label: 'Tiếng Anh' },
  { value: 'zh', label: 'Tiếng Trung' },
];

/**
 * Thẻ "Gặp sự cố" (mục 5.14 của prototype, F06, F45): tiêu đề nói chuyện gì xảy ra, lý do kèm credit được hoàn,
 * vị trí dừng và phần được giữ; "Chọn đoạn mẫu khác", "Lồng lại bằng giọng khác" hoặc chọn lại ngôn ngữ.
 */
export function IncidentCard({ job, view, lang, onLangChange, onRetryWith, retrying }: IncidentCardProps) {
  const [altOpen, setAltOpen] = useState(false);
  const firstEnabled = view.altVoices.find((v) => !v.disabled)?.value ?? '';
  const [altVoice, setAltVoice] = useState(firstEnabled);
  const voiceId = useId();
  const helpId = useId();
  const langId = useId();
  const chosen = view.altVoices.some((v) => v.value === altVoice && !v.disabled) ? altVoice : firstEnabled;
  const altEstimate = useQuery({
    ...estimateQuery({ job_id: job.id, from_stage: 'tts', tts_adapter: chosen }),
    enabled: altOpen && chosen !== '',
  });

  return (
    <section aria-labelledby="err-title" className={classes.incident}>
      <div className={classes.incidentRow}>
        <span aria-hidden="true" className={classes.incidentIcon}>
          <IconTriangleAlert size={20} />
        </span>
        <div className={classes.incidentBody}>
          <h2 id="err-title" className={classes.incidentTitle}>
            {view.title}
          </h2>
          <p className={classes.incidentReason}>{view.reason}</p>
          {view.where || view.kept ? (
            <p className={classes.incidentWhere}>
              {view.where ? (
                <>
                  Video dừng ở câu lúc <span className="vd-mono">{formatDuration(view.where.time)}</span> của{' '}
                  {view.where.speaker}.{' '}
                </>
              ) : null}
              {view.kept}
            </p>
          ) : null}
          {view.needLang ? (
            <div className={classes.incidentLang}>
              <div id={langId} className={classes.fieldLabel}>
                Ngôn ngữ trong video
              </div>
              <SegmentedControl
                aria-labelledby={langId}
                value={lang}
                onChange={(value) => onLangChange(value as Exclude<SourceLang, 'auto'>)}
                data={LANG_PICK.map((o) => ({ value: o.value, label: o.label }))}
              />
            </div>
          ) : null}
          {view.voiceProblem ? (
            <div className={classes.incidentActions}>
              <Button
                component={Link}
                to={paths.jobSpeakers(job.id)}
                variant="default"
                state={view.speakerId ? { speakerId: view.speakerId } : undefined}
              >
                Chọn đoạn mẫu khác
              </Button>
              {view.altVoices.length > 0 ? (
                <Button
                  variant="default"
                  aria-expanded={altOpen}
                  aria-controls="alt-panel"
                  leftSection={
                    <IconChevronRightSmall className={classes.chevron} data-open={altOpen} />
                  }
                  onClick={() => setAltOpen((open) => !open)}
                >
                  Lồng lại bằng giọng khác
                </Button>
              ) : null}
            </div>
          ) : null}
          {altOpen ? (
            <div id="alt-panel" className={classes.altPanel}>
              <div className={classes.altField}>
                <label htmlFor={voiceId} className={classes.fieldLabel}>
                  Giọng lồng tiếng
                </label>
                <Select
                  id={voiceId}
                  aria-describedby={helpId}
                  value={chosen || null}
                  allowDeselect={false}
                  onChange={(value) => {
                    if (value) setAltVoice(value);
                  }}
                  data={view.altVoices.map((v) => ({ value: v.value, label: v.label, disabled: v.disabled }))}
                />
              </div>
              <Button
                variant="default"
                disabled={chosen === '' || altEstimate.isPending || altEstimate.data?.enough === false}
                loading={retrying}
                onClick={() => onRetryWith(chosen, altEstimate.data?.credits ?? null)}
              >
                Lồng lại
              </Button>
              <p id={helpId} className={classes.altHelp} data-warn={chosen === job.options.tts.adapter}>
                {altEstimate.data?.enough === false
                  ? 'Bạn chưa đủ credit cho lần lồng lại này. Bạn nạp thêm credit rồi thử lại nhé.'
                  : altVoiceHelp(
                      chosen,
                      job.options.tts.adapter,
                      view.where?.speaker ?? null,
                      altEstimate.data ? (altEstimate.data.free ? 0 : altEstimate.data.credits) : null,
                    )}
              </p>
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}

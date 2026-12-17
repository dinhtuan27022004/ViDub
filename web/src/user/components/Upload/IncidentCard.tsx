import { Select } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useId, useRef, useState, type KeyboardEvent } from 'react';
import { Link } from 'react-router-dom';

import { estimateQuery } from '@/api/jobs';
import type { Job, SourceLang } from '@/api/types';
import { formatDuration } from '@/shared/format';
import { paths } from '@/shared/routes';

import { altVoiceHelp, type IncidentView } from './incident';
import { IconChevron, IconMic, IconWarnTriangle } from './uploadIcons';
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

type PickedLang = Exclude<SourceLang, 'auto'>;

/** Nhóm hai lựa chọn ngôn ngữ dạng radio (artboard .seg): ô trắng trượt sang lựa chọn đang chọn, phím mũi tên đổi. */
function LangPicker({ labelId, value, onChange }: { labelId: string; value: PickedLang | ''; onChange: (v: PickedLang) => void }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const index = LANG_PICK.findIndex((o) => o.value === value);
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
    event.preventDefault();
    const step = event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? -1 : 1;
    const next = (Math.max(index, 0) + step + LANG_PICK.length) % LANG_PICK.length;
    const option = LANG_PICK[next];
    if (!option) return;
    onChange(option.value);
    refs.current[next]?.focus();
  };
  return (
    <div role="radiogroup" aria-labelledby={labelId} className={classes.seg} onKeyDown={onKeyDown}>
      <span
        aria-hidden="true"
        className={classes.segIndicator}
        style={{ opacity: index >= 0 ? 1 : 0, transform: `translateX(${Math.max(index, 0) * 100}%)` }}
      />
      {LANG_PICK.map((o, i) => (
        <button
          key={o.value}
          ref={(el) => {
            refs.current[i] = el;
          }}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          tabIndex={value === o.value || (index < 0 && i === 0) ? 0 : -1}
          className={classes.segOption}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/**
 * Thẻ "Gặp sự cố" (artboard UploadGold.dc.html, F06, F45): vạch đỏ bên trái, biểu tượng rung khi hiện; tiêu đề nói
 * chuyện gì xảy ra, lý do kèm credit được hoàn, vị trí dừng và phần được giữ; "Chọn đoạn mẫu khác", "Lồng lại bằng
 * giọng khác" (mở khung chọn bộ giọng) hoặc chọn lại ngôn ngữ.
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
  const altShort = altEstimate.data?.enough === false;
  const altWarn = !altShort && chosen === job.options.tts.adapter;

  return (
    <section aria-labelledby="err-title" className={`${classes.card} ${classes.incident} ${classes.fadeUp}`}>
      <div className={classes.incidentRow}>
        <span aria-hidden="true" className={classes.incidentIcon}>
          <IconWarnTriangle size={26} />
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
                  Video dừng ở câu lúc{' '}
                  <span className={`${classes.incidentTime} vd-mono vd-num`}>{formatDuration(view.where.time)}</span> của{' '}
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
              <LangPicker labelId={langId} value={lang} onChange={onLangChange} />
            </div>
          ) : null}
          {view.voiceProblem ? (
            <div className={classes.incidentActions}>
              <Link
                to={paths.jobSpeakers(job.id)}
                className={classes.btnSecondary}
                state={view.speakerId ? { speakerId: view.speakerId } : undefined}
              >
                <IconMic />
                Chọn đoạn mẫu khác
              </Link>
              {view.altVoices.length > 0 ? (
                <button
                  type="button"
                  className={classes.btnSecondary}
                  aria-expanded={altOpen}
                  aria-controls="alt-panel"
                  onClick={() => setAltOpen((open) => !open)}
                >
                  <IconChevron size={18} className={classes.chevron} data-open={altOpen} />
                  Lồng lại bằng giọng khác
                </button>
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
                  size="lg"
                  aria-describedby={helpId}
                  value={chosen || null}
                  allowDeselect={false}
                  onChange={(value) => {
                    if (value) setAltVoice(value);
                  }}
                  data={view.altVoices.map((v) => ({ value: v.value, label: v.label, disabled: v.disabled }))}
                />
              </div>
              <button
                type="button"
                className={classes.btnSecondary}
                data-size="tall"
                disabled={chosen === '' || altEstimate.isPending || altShort || retrying}
                aria-busy={retrying || undefined}
                onClick={() => onRetryWith(chosen, altEstimate.data?.credits ?? null)}
              >
                {retrying ? <span className={classes.spin} aria-hidden="true" /> : null}
                Lồng lại
              </button>
              <p id={helpId} className={classes.altHelp} data-warn={altWarn}>
                {altShort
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

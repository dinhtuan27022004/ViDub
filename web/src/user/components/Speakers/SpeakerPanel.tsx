import { Button, TextInput } from '@mantine/core';
import { useRef, useState, type KeyboardEvent } from 'react';

import type { SpeakerMergeResponse, Voice } from '@/api/speakers';
import type { Segment, Speaker, VoiceMode } from '@/api/types';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { ToneBadge } from '@/shared/components/ToneBadge';

import { MiniPlayer } from './AudioChannel';
import { MergeTool, type MergeCandidate } from './MergeTool';
import { SamplePicker } from './SamplePicker';
import { SaveAsVoice } from './SaveAsVoice';
import { SpeakerAvatar } from './SpeakerAvatar';
import {
  fallbackName,
  noisySampleSegments,
  sampleCaption,
  speakerInitials,
  speakerMetaLine,
  SPEAKER_NAME_MAX,
  VOICE_MODES,
  type SpeakerDraft,
  type VoiceUse,
} from './speakerModel';
import classes from './Speakers.module.css';
import { TryListen } from './TryListen';
import { VoiceGallery } from './VoiceGallery';

export interface SpeakerPanelProps {
  jobId: string;
  jobTitle: string;
  /** Ngôn ngữ gốc (lang của lời gốc). */
  sourceLang: string | null;
  speaker: Speaker;
  /** Vị trí của nhân vật trên trang (màu vòng tròn). */
  colorIndex: number;
  /** Tên đang hiện (bản nháp, trống thì tên mặc định). */
  name: string;
  draft: SpeakerDraft;
  dirty: boolean;
  use: VoiceUse;
  hidden: boolean;
  onDraft: (patch: Partial<SpeakerDraft>) => void;
  onRevert: () => void;
  /** Câu của nhân vật (đoạn mẫu, câu gợi ý nghe thử); undefined khi đang tải. */
  clips: readonly Segment[] | undefined;
  voices: readonly Voice[] | undefined;
  voicesLoading: boolean;
  voicesError: unknown;
  onRetryVoices: () => void;
  /** Thư viện giọng có (không thì ẩn lựa chọn "Chọn một giọng có sẵn"). */
  voiceLibrary: boolean;
  /** Video dùng Giọng đọc chuẩn (adapter không clone): ba chế độ bị khoá. */
  standardVoice: boolean;
  needsRefText: boolean;
  /** Video đang được xử lý: chưa sửa được. */
  readOnly: boolean;
  others: readonly MergeCandidate[];
  savedVoice: Voice | null;
  onMerged: (result: SpeakerMergeResponse, info: { source: string; target: string; moved: number }) => void;
}

/** Biểu tượng ↺ của nút "Hoàn tác". */
function IconUndo() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 12a8 8 0 1 0 2.4-5.7" />
      <path d="M4 4v4.5h4.5" />
    </svg>
  );
}

/**
 * Thẻ của một nhân vật (tabpanel) theo artboard: vòng tròn lớn và tên, ô tên (gợi ý chỉ cho trình đọc màn hình), ba
 * chế độ Giọng Việt dạng thẻ radio (mô tả ở title), trình phát giọng gốc (chú thích đoạn mẫu ở title), thư viện giọng,
 * chọn đoạn mẫu, nghe thử, lưu giọng và gộp.
 */
export function SpeakerPanel({
  jobId,
  jobTitle,
  sourceLang,
  speaker,
  colorIndex,
  name,
  draft,
  dirty,
  use,
  hidden,
  onDraft,
  onRevert,
  clips,
  voices,
  voicesLoading,
  voicesError,
  onRetryVoices,
  voiceLibrary,
  standardVoice,
  needsRefText,
  readOnly,
  others,
  savedVoice,
  onMerged,
}: SpeakerPanelProps) {
  const [refMessage, setRefMessage] = useState<string | null>(null);
  const pickerHeading = useRef<HTMLHeadingElement>(null);
  const noisy = clips ? noisySampleSegments(speaker.ref, clips) : [];
  const sampleBad = !standardVoice && use.usesSample && noisy.length > 0;
  const modes = VOICE_MODES.filter((m) => m.value !== 'voice' || voiceLibrary || draft.voice_mode === 'voice');
  const ref = speaker.ref;
  const refUrl = ref?.audio_url
    ? `${ref.audio_url}${ref.audio_url.includes('?') ? '&' : '?'}v=${encodeURIComponent(
        `${ref.source}-${ref.duration ?? 0}-${ref.spans.map((s) => s.start).join('_')}`,
      )}`
    : null;
  const tryText = clips?.find((c) => c.vi?.trim())?.vi?.trim() ?? '';

  const openRepick = () => {
    const heading = pickerHeading.current;
    if (!heading) return;
    heading.scrollIntoView({ behavior: 'smooth', block: 'start' });
    heading.focus({ preventScroll: true });
  };

  const modeLabelId = `giong-lbl-${speaker.id}`;
  const caption = sampleCaption(ref, name);
  const modeDisabled = standardVoice || readOnly;
  const checkedIndex = Math.max(
    0,
    modes.findIndex((m) => m.value === draft.voice_mode),
  );

  const pickMode = (mode: VoiceMode) => {
    if (mode === draft.voice_mode) return;
    onDraft({ voice_mode: mode, voice_id: mode === 'voice' ? draft.voice_id : null });
  };

  // Nhóm radio: mũi tên chuyển và chọn luôn chế độ kế bên (ARIA radiogroup).
  const onModeKey = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const step =
      e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
    if (step === 0) return;
    e.preventDefault();
    const nextIndex = (index + step + modes.length) % modes.length;
    const next = modes[nextIndex];
    if (!next) return;
    pickMode(next.value);
    const group = e.currentTarget.parentElement;
    group?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[nextIndex]?.focus();
  };

  return (
    <section
      id={`nv-${speaker.id}`}
      role="tabpanel"
      aria-labelledby={`tab-${speaker.id}`}
      tabIndex={0}
      hidden={hidden}
      className={classes.panel}
    >
      <div className={classes.panelHead}>
        <SpeakerAvatar text={speakerInitials(name)} colorIndex={colorIndex} size={68} />
        <div className={classes.panelTitleWrap}>
          <h2 className={classes.panelTitle}>{name}</h2>
          <p className={`${classes.meta} vd-num`}>{speakerMetaLine(speaker)}</p>
        </div>
        {dirty ? (
          <span className={classes.dirty}>
            <ToneBadge tone="warning" size="md" dot>
              Chưa lưu
            </ToneBadge>
            <button
              type="button"
              className={classes.linkAction}
              aria-label={`Hoàn tác thay đổi chưa lưu của ${name}`}
              onClick={onRevert}
            >
              <IconUndo />
              Hoàn tác
            </button>
          </span>
        ) : null}
      </div>

      <section aria-label="Tên và giọng gốc" className={classes.section}>
        <div className={`${classes.field} ${classes.nameField}`}>
          <TextInput
            id={`ten-${speaker.id}`}
            label="Tên nhân vật"
            size="lg"
            classNames={{ label: classes.label, description: 'vd-sr-only' }}
            value={draft.name}
            maxLength={SPEAKER_NAME_MAX}
            placeholder={fallbackName(speaker)}
            description={
              draft.name.trim()
                ? 'Tên hiện trong phụ đề và danh sách câu thoại.'
                : `Để trống thì hiện là “${fallbackName(speaker)}”.`
            }
            disabled={readOnly}
            onChange={(e) => onDraft({ name: e.currentTarget.value })}
          />
        </div>

        <div className={classes.field}>
          <span className={classes.label} id={modeLabelId}>
            Giọng Việt
          </span>
          <div className={classes.modes} role="radiogroup" aria-labelledby={modeLabelId}>
            {modes.map((m, index) => {
              const checked = m.value === draft.voice_mode;
              return (
                <button
                  key={m.value}
                  type="button"
                  role="radio"
                  aria-checked={checked}
                  tabIndex={index === checkedIndex ? 0 : -1}
                  title={m.description}
                  className={classes.mode}
                  disabled={modeDisabled}
                  onClick={() => pickMode(m.value)}
                  onKeyDown={(e) => onModeKey(e, index)}
                >
                  <span aria-hidden="true" className={classes.radio} />
                  <span className={classes.modeText}>
                    <strong className={classes.modeTitle}>{m.title}</strong>
                    {m.badge ? <ToneBadge tone="info">{m.badge}</ToneBadge> : null}
                    <span className="vd-sr-only">{m.description}</span>
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {!standardVoice && draft.voice_mode === 'clone_per_line' ? (
          <Notice tone="info" role="none" title="Giọng gốc theo từng câu">
            Câu quá ngắn hoặc ồn sẽ dùng đoạn mẫu chung bên dưới.
          </Notice>
        ) : null}

        <div className={classes.original}>
          {refUrl ? (
            <MiniPlayer
              sourceKey={`goc:${speaker.id}`}
              url={refUrl}
              durationHint={ref?.duration ?? null}
              title={`Giọng gốc của ${name}`}
              playLabel={`Nghe giọng gốc của ${name}`}
              pauseLabel={`Tạm dừng giọng gốc của ${name}`}
              tooltip={caption}
            />
          ) : null}
          <p className="vd-sr-only">{caption}</p>
          {refMessage ? <Notice tone="success" title={refMessage} /> : null}
        </div>

        {sampleBad ? (
          <Notice
            tone="warning"
            role="none"
            title="Đoạn mẫu có tiếng ồn, lời chưa rõ"
            actions={
              <Button variant="default" size="sm" onClick={openRepick} disabled={readOnly}>
                Chọn đoạn mẫu khác
              </Button>
            }
          >
            Giọng Việt của {name} có thể bị rè. Bạn chọn đoạn mẫu khác rõ lời hơn nhé.
          </Notice>
        ) : null}
      </section>

      {!standardVoice && draft.voice_mode === 'voice' ? (
        <section aria-label="Giọng Việt" className={classes.section}>
          <VoiceGallery
            speakerId={speaker.id}
            name={name}
            voices={voices}
            loading={voicesLoading}
            error={voicesError}
            onRetry={onRetryVoices}
            selectedId={draft.voice_id}
            onSelect={(voiceId) => onDraft({ voice_mode: 'voice', voice_id: voiceId })}
            needsRefText={needsRefText}
            disabled={readOnly}
          />
        </section>
      ) : null}

      <section aria-label="Công cụ khác" className={`${classes.section} ${classes.tools}`}>
        {draft.voice_mode !== 'clone_per_line' || standardVoice ? (
          clips ? (
            <SamplePicker
              jobId={jobId}
              speaker={speaker}
              name={name}
              clips={clips}
              sourceLang={sourceLang}
              disabled={readOnly}
              onReplaced={setRefMessage}
              headingRef={pickerHeading}
            />
          ) : (
            <LoadingState variant="inline" label="Đang tải các câu của nhân vật…" />
          )
        ) : null}

        <TryListen
          key={tryText ? 'co-cau' : 'trong'}
          jobId={jobId}
          speakerId={speaker.id}
          mode={draft.voice_mode}
          voiceId={draft.voice_id}
          use={use}
          initialText={tryText}
        />

        <div className={classes.toolsGrid}>
          <SaveAsVoice
            jobId={jobId}
            jobTitle={jobTitle}
            speakerId={speaker.id}
            name={name}
            savedVoice={savedVoice}
            disabled={readOnly}
          />

          <MergeTool
            jobId={jobId}
            speaker={speaker}
            name={name}
            colorIndex={colorIndex}
            dirty={dirty}
            others={others}
            disabled={readOnly}
            onMerged={onMerged}
          />
        </div>
      </section>
    </section>
  );
}

import { Button, Select, TextInput } from '@mantine/core';
import { useRef, useState } from 'react';

import type { SpeakerMergeResponse, Voice } from '@/api/speakers';
import type { Segment, Speaker, VoiceMode } from '@/api/types';
import { IconRefresh } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { ToneBadge } from '@/shared/components/ToneBadge';

import { MiniPlayer } from './AudioChannel';
import { MergeTool, type MergeCandidate } from './MergeTool';
import { SamplePicker } from './SamplePicker';
import { SaveAsVoice } from './SaveAsVoice';
import {
  fallbackName,
  noisySampleSegments,
  sampleCaption,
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

/** Thẻ của một nhân vật (tabpanel): tên, giọng gốc, Giọng Việt, chọn đoạn mẫu, thử nghe, lưu giọng, gộp. */
export function SpeakerPanel({
  jobId,
  jobTitle,
  sourceLang,
  speaker,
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
        <div className={classes.panelTitleWrap}>
          <h2 className={classes.panelTitle}>{name}</h2>
          <p className={classes.meta}>{speakerMetaLine(speaker)}</p>
        </div>
        {dirty ? (
          <span className={classes.dirty}>
            <ToneBadge tone="warning">Chưa lưu</ToneBadge>
            <Button
              variant="subtle"
              size="sm"
              leftSection={<IconRefresh size={16} />}
              aria-label={`Hoàn tác thay đổi chưa lưu của ${name}`}
              onClick={onRevert}
            >
              Hoàn tác
            </Button>
          </span>
        ) : null}
      </div>

      <section aria-label="Tên và giọng gốc" className={classes.section}>
        <div className={classes.fields}>
          <TextInput
            className={classes.nameField}
            id={`ten-${speaker.id}`}
            label="Tên nhân vật"
            value={draft.name}
            maxLength={SPEAKER_NAME_MAX}
            placeholder={fallbackName(speaker)}
            description={
              draft.name.trim()
                ? 'Tên hiện trong phụ đề và danh sách câu thoại.'
                : `Để trống thì hiện là “${fallbackName(speaker)}”.`
            }
            inputWrapperOrder={['label', 'input', 'description']}
            disabled={readOnly}
            onChange={(e) => onDraft({ name: e.currentTarget.value })}
          />
          <Select
            className={classes.modeField}
            id={`giong-sel-${speaker.id}`}
            label="Giọng Việt"
            data={modes.map((m) => ({ value: m.value, label: m.title }))}
            value={draft.voice_mode}
            allowDeselect={false}
            checkIconPosition="right"
            disabled={standardVoice || readOnly}
            comboboxProps={{ withinPortal: true }}
            renderOption={({ option }) => {
              const mode = VOICE_MODES.find((m) => m.value === option.value);
              return (
                <span className={classes.optionRow}>
                  <span>{option.label}</span>
                  {mode?.badge ? <ToneBadge tone="info">{mode.badge}</ToneBadge> : null}
                </span>
              );
            }}
            onChange={(value) => {
              if (!value || value === draft.voice_mode) return;
              const mode = value as VoiceMode;
              onDraft({ voice_mode: mode, voice_id: mode === 'voice' ? draft.voice_id : null });
            }}
          />
        </div>

        {!standardVoice && draft.voice_mode === 'clone_per_line' ? (
          <Notice className={classes.notice} tone="info" title="Giọng gốc theo từng câu">
            Mỗi câu lấy chính đoạn âm thanh gốc của câu đó làm giọng mẫu, nên giọng Việt theo sát sắc thái từng câu. Câu
            quá ngắn hoặc ồn thì dùng đoạn mẫu chung của {name} bên dưới.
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
            />
          ) : null}
          <p className={classes.caption}>{sampleCaption(ref, name)}</p>
          {refMessage ? (
            <Notice tone="success" title={refMessage} />
          ) : null}
        </div>

        {sampleBad ? (
          <Notice
            className={classes.notice}
            tone="warning"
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

      <section aria-label="Công cụ khác" className={classes.section}>
        <div className={classes.stack}>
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
            name={name}
            mode={draft.voice_mode}
            voiceId={draft.voice_id}
            use={use}
            initialText={tryText}
          />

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

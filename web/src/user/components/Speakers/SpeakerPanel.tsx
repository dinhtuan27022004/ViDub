import { Button, Checkbox, Menu, TextInput } from '@mantine/core';
import { useRef, useState, type KeyboardEvent } from 'react';

import type { SpeakerEditResponse, SpeakerMergeResponse, SpeakerPatch, Voice } from '@/api/speakers';
import type { Segment, Speaker } from '@/api/types';
import { IconChevronDown, IconClose } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';

import { MiniPlayer } from './AudioChannel';
import { MergeTool, type MergeCandidate } from './MergeTool';
import { SaveAsVoice } from './SaveAsVoice';
import { SpeakerAvatar } from './SpeakerAvatar';
import { SpeakerLines } from './SpeakerLines';
import {
  fallbackName,
  nameToSave,
  noisySampleSegments,
  PER_LINE_HINT,
  PER_LINE_TITLE,
  sampleCaption,
  speakerInitials,
  speakerMetaLine,
  SPEAKER_NAME_MAX,
  voiceSourceOf,
  voiceUse,
  VOICE_SOURCES,
  type VoiceSource,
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
  hidden: boolean;
  /** Câu của nhân vật theo thời gian; undefined khi đang tải. */
  lines: readonly Segment[] | undefined;
  voices: readonly Voice[] | undefined;
  voicesLoading: boolean;
  voicesError: unknown;
  onRetryVoices: () => void;
  /** Thư viện giọng có (không thì ẩn lựa chọn "Giọng có sẵn"). */
  voiceLibrary: boolean;
  /** Video dùng Giọng đọc chuẩn (adapter không clone): chưa chọn được giọng riêng. */
  standardVoice: boolean;
  needsRefText: boolean;
  /** Video đang được xử lý: chưa sửa được. */
  readOnly: boolean;
  /** Đang lưu một thay đổi của nhân vật này. */
  saving: boolean;
  others: readonly MergeCandidate[];
  savedVoice: Voice | null;
  /** Lưu ngay một thay đổi tên hoặc giọng (PATCH). */
  onPatch: (body: SpeakerPatch) => void;
  /** Báo một việc đã xong (đổi đoạn mẫu). */
  onNotice: (text: string) => void;
  onMerged: (result: SpeakerMergeResponse, info: { source: string; target: string; moved: number }) => void;
  onMoved: (result: SpeakerEditResponse, message: string) => void;
}

type Tool = 'merge' | 'save';

/**
 * Chi tiết một nhân vật (tabpanel, UC07 bước 3–5), từ trên xuống:
 * - đầu thẻ: tên sửa tại chỗ (lưu khi rời ô hoặc Enter), giới tính, số câu, thời gian nói; menu "Thêm" mở Gộp vào nhân
 *   vật khác và Lưu vào Giọng đọc ngay dưới đầu thẻ;
 * - Giọng Việt: giọng gốc của nhân vật (đoạn mẫu, ô tích lấy mẫu theo từng câu) hoặc giọng có sẵn; chọn là lưu ngay,
 *   riêng "Giọng có sẵn" chỉ lưu khi đã chọn một giọng; nghe thử một câu bằng giọng đang chọn;
 * - Câu thoại: tích câu để làm đoạn mẫu, chuyển sang nhân vật khác hoặc tách thành nhân vật mới.
 */
export function SpeakerPanel({
  jobId,
  jobTitle,
  sourceLang,
  speaker,
  colorIndex,
  hidden,
  lines,
  voices,
  voicesLoading,
  voicesError,
  onRetryVoices,
  voiceLibrary,
  standardVoice,
  needsRefText,
  readOnly,
  saving,
  others,
  savedVoice,
  onPatch,
  onNotice,
  onMerged,
  onMoved,
}: SpeakerPanelProps) {
  const name = speaker.name;
  // null: ô tên hiện tên đã lưu (đổi theo khi lưu xong, hoàn tác hay SSE); chuỗi: đang gõ.
  const [typed, setTyped] = useState<string | null>(null);
  const nameInput = typed ?? name;
  // Đã bấm "Giọng có sẵn" mà chưa chọn giọng nào: chưa lưu gì; lưu giọng xong thì tự hết.
  const [libraryClicked, setLibraryClicked] = useState(false);
  const pickingLibrary = libraryClicked && speaker.voice_mode !== 'voice';
  const [tool, setTool] = useState<Tool | null>(null);
  const linesHeading = useRef<HTMLHeadingElement>(null);
  /** Esc: bỏ chữ đang gõ, lần rời ô ngay sau đó không lưu. */
  const cancelName = useRef(false);

  const source: VoiceSource = pickingLibrary ? 'library' : voiceSourceOf(speaker.voice_mode);
  const choice = pickingLibrary ? { voice_mode: 'voice' as const, voice_id: null } : speaker;
  const use = voiceUse(choice, name, voices, standardVoice);
  const sources = VOICE_SOURCES.filter((m) => m.value !== 'library' || voiceLibrary || source === 'library');
  const locked = standardVoice || readOnly;
  const noisy = lines ? noisySampleSegments(speaker.ref, lines) : [];
  const sampleBad = !standardVoice && source === 'original' && noisy.length > 0;
  const ref = speaker.ref;
  const refUrl = ref?.audio_url
    ? `${ref.audio_url}${ref.audio_url.includes('?') ? '&' : '?'}v=${encodeURIComponent(
        `${ref.source}-${ref.duration ?? 0}-${ref.spans.map((s) => s.start).join('_')}`,
      )}`
    : null;
  const caption = sampleCaption(ref, name);
  const tryText = lines?.find((c) => c.vi?.trim())?.vi?.trim() ?? '';

  const commitName = () => {
    if (cancelName.current) {
      cancelName.current = false;
      return;
    }
    const next = nameToSave(nameInput, speaker);
    setTyped(null);
    if (next !== name) onPatch({ name: next });
  };

  const pickSource = (value: VoiceSource) => {
    if (value === source) return;
    if (value === 'library') {
      setLibraryClicked(true);
      return;
    }
    setLibraryClicked(false);
    if (speaker.voice_mode === 'voice') onPatch({ voice_mode: 'clone', voice_id: null });
  };

  // Nhóm radio: mũi tên chuyển và chọn luôn nguồn kế bên (ARIA radiogroup).
  const onSourceKey = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const step =
      e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
    if (step === 0) return;
    e.preventDefault();
    const nextIndex = (index + step + sources.length) % sources.length;
    const next = sources[nextIndex];
    if (!next) return;
    pickSource(next.value);
    e.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[nextIndex]?.focus();
  };

  const toLines = () => {
    const heading = linesHeading.current;
    if (!heading) return;
    heading.scrollIntoView({ behavior: 'smooth', block: 'start' });
    heading.focus({ preventScroll: true });
  };

  const sourceLabelId = `giong-lbl-${speaker.id}`;
  const checkedIndex = Math.max(
    0,
    sources.findIndex((m) => m.value === source),
  );

  return (
    <section
      id={`nv-${speaker.id}`}
      role="tabpanel"
      aria-labelledby={`tab-${speaker.id}`}
      hidden={hidden}
      className={classes.panel}
    >
      <div className={classes.panelHead}>
        <SpeakerAvatar text={speakerInitials(name)} colorIndex={colorIndex} size={44} />
        <div className={classes.panelTitleWrap}>
          <TextInput
            id={`ten-${speaker.id}`}
            label="Tên nhân vật"
            size="md"
            classNames={{ label: 'vd-sr-only', input: classes.nameInput }}
            value={nameInput}
            maxLength={SPEAKER_NAME_MAX}
            placeholder={fallbackName(speaker)}
            disabled={readOnly}
            onChange={(e) => setTyped(e.currentTarget.value)}
            onBlur={commitName}
            onKeyDown={(e) => {
              if (e.key === 'Enter') e.currentTarget.blur();
              if (e.key === 'Escape') {
                cancelName.current = true;
                setTyped(null);
                e.currentTarget.blur();
              }
            }}
          />
          <p className={`${classes.meta} vd-num`}>
            {speakerMetaLine(speaker)}
            {saving ? <span className={classes.savingNote}> · Đang lưu…</span> : null}
          </p>
        </div>
        <Menu position="bottom-end" withinPortal shadow="md">
          <Menu.Target>
            <Button variant="default" size="sm" rightSection={<IconChevronDown size={16} />} disabled={readOnly}>
              Thêm
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item disabled={others.length === 0} onClick={() => setTool('merge')}>
              Gộp vào nhân vật khác…
            </Menu.Item>
            <Menu.Item onClick={() => setTool('save')}>Lưu giọng vào Giọng đọc…</Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </div>

      {tool ? (
        <section aria-label={tool === 'merge' ? 'Gộp nhân vật' : 'Lưu vào Giọng đọc'} className={classes.toolBox}>
          <button
            type="button"
            className={classes.toolClose}
            aria-label="Đóng"
            onClick={() => setTool(null)}
          >
            <IconClose size={18} />
          </button>
          {tool === 'merge' ? (
            <MergeTool
              jobId={jobId}
              speaker={speaker}
              name={name}
              colorIndex={colorIndex}
              others={others}
              disabled={readOnly}
              onMerged={(result, info) => {
                setTool(null);
                onMerged(result, info);
              }}
            />
          ) : (
            <SaveAsVoice
              jobId={jobId}
              jobTitle={jobTitle}
              speakerId={speaker.id}
              name={name}
              savedVoice={savedVoice}
              disabled={readOnly}
            />
          )}
        </section>
      ) : null}

      <section aria-label="Giọng Việt" className={classes.section}>
        <div className={classes.field}>
          <span className={classes.label} id={sourceLabelId}>
            Giọng Việt
          </span>
          <div className={classes.modes} role="radiogroup" aria-labelledby={sourceLabelId}>
            {sources.map((m, index) => (
              <button
                key={m.value}
                type="button"
                role="radio"
                aria-checked={m.value === source}
                tabIndex={index === checkedIndex ? 0 : -1}
                className={classes.mode}
                disabled={locked || saving}
                onClick={() => pickSource(m.value)}
                onKeyDown={(e) => onSourceKey(e, index)}
              >
                <span aria-hidden="true" className={classes.radio} />
                <span className={classes.modeText}>
                  <strong className={classes.modeTitle}>{m.title}</strong>
                  <span className={classes.modeDesc}>{m.description}</span>
                </span>
              </button>
            ))}
          </div>
        </div>

        {source === 'original' ? (
          <div className={classes.original}>
            {refUrl ? (
              <MiniPlayer
                sourceKey={`goc:${speaker.id}`}
                url={refUrl}
                durationHint={ref?.duration ?? null}
                title={`Đoạn mẫu giọng của ${name}`}
                playLabel={`Nghe đoạn mẫu giọng của ${name}`}
                pauseLabel={`Tạm dừng đoạn mẫu giọng của ${name}`}
                tooltip={caption}
              />
            ) : (
              <Notice tone="warning" role="none" title={`${name} chưa có đoạn mẫu giọng`}>
                Bạn tích vài câu rõ lời ở mục Câu thoại rồi bấm Dùng làm đoạn mẫu, hoặc chọn Giọng có sẵn.
              </Notice>
            )}
            <p className="vd-sr-only">{caption}</p>
            {sampleBad ? (
              <Notice
                tone="warning"
                role="none"
                title="Đoạn mẫu có tiếng ồn, lời chưa rõ"
                actions={
                  <Button variant="default" size="sm" onClick={toLines} disabled={readOnly}>
                    Chọn đoạn mẫu khác
                  </Button>
                }
              >
                Giọng Việt của {name} có thể bị rè. Bạn chọn đoạn mẫu khác rõ lời hơn nhé.
              </Notice>
            ) : null}
            {!standardVoice ? (
              <Checkbox
                className={classes.perLine}
                label={PER_LINE_TITLE}
                description={PER_LINE_HINT}
                checked={speaker.voice_mode === 'clone_per_line'}
                disabled={locked || saving}
                onChange={(e) =>
                  onPatch({ voice_mode: e.currentTarget.checked ? 'clone_per_line' : 'clone', voice_id: null })
                }
              />
            ) : null}
          </div>
        ) : (
          <VoiceGallery
            speakerId={speaker.id}
            name={name}
            voices={voices}
            loading={voicesLoading}
            error={voicesError}
            onRetry={onRetryVoices}
            selectedId={speaker.voice_mode === 'voice' ? speaker.voice_id : null}
            onSelect={(voiceId) => onPatch({ voice_mode: 'voice', voice_id: voiceId })}
            needsRefText={needsRefText}
            disabled={locked || saving}
          />
        )}

        <TryListen
          key={tryText ? 'co-cau' : 'trong'}
          jobId={jobId}
          speakerId={speaker.id}
          mode={choice.voice_mode}
          voiceId={choice.voice_id}
          use={use}
          initialText={tryText}
        />
      </section>

      <section aria-label="Câu thoại" className={classes.section}>
        {lines ? (
          <SpeakerLines
            jobId={jobId}
            speaker={speaker}
            name={name}
            lines={lines}
            sourceLang={sourceLang}
            others={others.map((o) => ({ id: o.speaker.id, name: o.name, colorIndex: o.colorIndex }))}
            disabled={readOnly}
            onSampleReplaced={onNotice}
            onMoved={onMoved}
            headingRef={linesHeading}
          />
        ) : (
          <LoadingState variant="inline" label="Đang tải các câu của nhân vật…" />
        )}
      </section>
    </section>
  );
}

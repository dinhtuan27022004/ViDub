import { Link } from 'react-router-dom';

import { apiPath, apiUrl } from '@/api/client';
import type { Voice } from '@/api/speakers';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconInfo, IconWarning } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { ToneBadge } from '@/shared/components/ToneBadge';
import { paths } from '@/shared/routes';

import { MiniPlayer, PlayToggle } from './AudioChannel';
import { useAudioChannel } from './audioChannel';
import { secondsLabel, voiceDescription } from './speakerModel';
import classes from './Speakers.module.css';

export interface VoiceGalleryProps {
  speakerId: string;
  name: string;
  voices: readonly Voice[] | undefined;
  loading: boolean;
  error: unknown;
  onRetry: () => void;
  selectedId: string | null;
  onSelect: (voiceId: string) => void;
  /** Adapter TTS của video cần lời của đoạn mẫu (bản nhanh): giọng thiếu ref_text không chọn được. */
  needsRefText: boolean;
  disabled: boolean;
}

function voiceAudioUrl(voiceId: string): string {
  return apiUrl(apiPath`/voices/${voiceId}/audio`);
}

/** "Chọn một giọng có sẵn": thẻ giọng có nút "Nghe thử" (F20, GET /voices, GET /voices/{id}/audio). */
export function VoiceGallery({
  speakerId,
  name,
  voices,
  loading,
  error,
  onRetry,
  selectedId,
  onSelect,
  needsRefText,
  disabled,
}: VoiceGalleryProps) {
  const { state } = useAudioChannel();
  const headId = `kho-${speakerId}`;
  const chosen = selectedId ? voices?.find((v) => v.id === selectedId) : undefined;
  const prefix = `voice:${speakerId}:`;
  const listened = state.key?.startsWith(prefix) ? voices?.find((v) => `${prefix}${v.id}` === state.key) : undefined;

  return (
    <div className={classes.stack}>
      <div className={classes.galleryHead}>
        <h3 id={headId} className={classes.subhead}>
          Chọn giọng cho {name}
        </h3>
        <Link to={paths.voices} className={classes.manageLink}>
          Quản lý giọng đọc
        </Link>
      </div>
      {!selectedId ? (
        <p className={classes.hintWarn}>
          <IconWarning size={18} />
          <span>Bạn chọn một giọng bên dưới cho {name} nhé. Nghe thử trước khi chọn cũng được.</span>
        </p>
      ) : null}
      {loading ? <LoadingState variant="inline" /> : null}
      {error ? <ErrorState variant="inline" error={error} onRetry={onRetry} /> : null}
      {voices?.length === 0 ? (
        <p className={classes.hintMuted}>
          <IconInfo size={18} />
          <span>Chưa có giọng nào trong Giọng đọc. Bạn thêm giọng ở mục Quản lý giọng đọc nhé.</span>
        </p>
      ) : null}
      {voices && voices.length > 0 ? (
        <div role="group" aria-labelledby={headId} className={classes.gallery}>
          {voices.map((voice) => {
            const selected = voice.id === selectedId;
            const unusable = needsRefText && !voice.ref_text;
            return (
              <div
                key={voice.id}
                className={classes.voiceCard}
                data-selected={selected}
                data-disabled={unusable && !selected}
              >
                <button
                  type="button"
                  className={classes.voicePick}
                  aria-pressed={selected}
                  disabled={disabled || (unusable && !selected)}
                  onClick={() => onSelect(voice.id)}
                >
                  <span aria-hidden="true" className={classes.radioDot} />
                  <span className={classes.voiceText}>
                    <span className={classes.voiceTitleRow}>
                      <span className={classes.voiceTitle}>{voice.name}</span>
                      {!voice.is_builtin ? <ToneBadge tone="info">Giọng của bạn</ToneBadge> : null}
                    </span>
                    <span className={classes.voiceDesc}>
                      {unusable
                        ? 'Chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu'
                        : voiceDescription(voice)}
                    </span>
                    <span className={classes.voiceMeta}>Đoạn mẫu {secondsLabel(voice.duration)}</span>
                  </span>
                </button>
                <div className={classes.voiceActions}>
                  <PlayToggle
                    sourceKey={`${prefix}${voice.id}`}
                    url={voiceAudioUrl(voice.id)}
                    durationHint={voice.duration}
                    playLabel={`Nghe thử giọng ${voice.name}`}
                    pauseLabel={`Dừng nghe giọng ${voice.name}`}
                    text={{ play: 'Nghe thử', pause: 'Dừng nghe' }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      ) : null}
      {chosen ? (
        <p className={classes.hintMuted}>
          <IconInfo size={18} />
          <span>
            Quyền dùng giọng {chosen.name}: {chosen.consent_note}
          </span>
        </p>
      ) : null}
      {listened ? (
        <MiniPlayer
          sourceKey={`${prefix}${listened.id}`}
          url={voiceAudioUrl(listened.id)}
          title={`Đoạn mẫu của giọng ${listened.name}`}
          durationHint={listened.duration}
          playLabel={`Nghe lại giọng ${listened.name}`}
          pauseLabel="Dừng nghe thử"
        />
      ) : null}
    </div>
  );
}

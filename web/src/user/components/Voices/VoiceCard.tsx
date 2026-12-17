import { Button, TextInput } from '@mantine/core';
import { useId, type ReactNode } from 'react';

import { voiceAudioUrl, type Voice, type VoiceGender } from '@/api/voices';
import { ToneBadge } from '@/shared/components/ToneBadge';
import { IconWarning } from '@/shared/components/icons';
import { initials } from '@/shared/format';

import { WavePlayer } from './Player';
import { SlideTabs } from './SlideTabs';
import { IconPerson, IconVolume } from './voiceIcons';
import classes from './Voices.module.css';
import {
  FAST_NOTE,
  GENDER_OPTIONS,
  voiceDescription,
  voiceGroup,
  voiceMeta,
  voiceSourceLine,
} from './voiceLogic';

export interface VoiceEditState {
  name: string;
  gender: VoiceGender | '';
  /** Đã bấm Lưu khi tên trống. */
  invalid: boolean;
  saving: boolean;
  /** Lỗi khi lưu (câu dễ hiểu). */
  error: ReactNode;
}

export interface VoiceCardProps {
  voice: Voice;
  isNew: boolean;
  /** Câu "Đang dùng cho … trong video …" (biết được sau khi máy chủ báo giọng đang dùng). */
  inUseText?: string | null;
  edit: VoiceEditState | null;
  /** Hộp xác nhận xoá (ConfirmDialog) khi đang mở, null khi đóng. */
  deleteDialog: ReactNode | null;
  onTry: () => void;
  onStartEdit: () => void;
  onEditChange: (patch: Partial<Pick<VoiceEditState, 'name' | 'gender'>>) => void;
  onEditSave: () => void;
  onEditCancel: () => void;
  onAskDelete: () => void;
}

/** Thẻ một giọng: tên, nghe mẫu, nguồn và quyền dùng giọng; giọng của bạn có Đổi tên và Xoá. */
export function VoiceCard({
  voice,
  isNew,
  inUseText,
  edit,
  deleteDialog,
  onTry,
  onStartEdit,
  onEditChange,
  onEditSave,
  onEditCancel,
  onAskDelete,
}: VoiceCardProps) {
  const titleId = useId();
  const nameId = useId();
  const own = voiceGroup(voice) === 'own';
  const editing = own && edit !== null;
  const deleting = own && deleteDialog !== null;
  const fromSpeaker = voice.source.type === 'speaker';
  const state = editing ? 'editing' : deleting ? 'deleting' : isNew ? 'new' : undefined;
  const nameInvalid = editing && edit.invalid && edit.name.trim() === '';

  return (
    <article aria-labelledby={titleId} className={classes.voice} data-state={state}>
      <div className={classes.voiceHead}>
        <span
          aria-hidden="true"
          className={classes.avatar}
          data-kind={fromSpeaker ? 'initials' : own ? 'own' : 'builtin'}
        >
          {fromSpeaker ? initials(voice.name) : <IconVolume />}
        </span>
        <div className={classes.grow}>
          <div className={classes.voiceTitleRow}>
            <h4 id={titleId} className={classes.voiceName}>
              {voice.name}
            </h4>
            {isNew ? (
              <ToneBadge tone="success" className="vd-pop">
                Mới
              </ToneBadge>
            ) : null}
          </div>
          <div className={classes.voiceMeta}>{voiceMeta(voice)}</div>
        </div>
      </div>

      {!editing && !deleting ? (
        <>
          <p className={classes.voiceDesc}>{voiceDescription(voice)}</p>
          <WavePlayer
            trackKey={`voice:${voice.id}`}
            src={voiceAudioUrl(voice.id)}
            duration={voice.duration}
            seed={voice.id}
            playLabel={`Nghe giọng ${voice.name}`}
            pauseLabel={`Tạm dừng giọng ${voice.name}`}
          />
          {voice.ref_text === null ? (
            <p className={classes.lineNote} data-tone="warning">
              <IconWarning size={16} />
              <span>{FAST_NOTE}</span>
            </p>
          ) : null}
          {inUseText ? (
            <p className={classes.lineNote} data-tone="info">
              <IconPerson />
              <span>{inUseText}</span>
            </p>
          ) : null}
          <div className={classes.facts}>
            <span>{voiceSourceLine(voice)}</span>
            <span>Quyền dùng giọng: {voice.consent_note}</span>
          </div>
          <div className={classes.voiceActions}>
            <Button variant="subtle" size="sm" className={classes.tryBtn} onClick={onTry}>
              Nghe thử với câu của bạn<span className="vd-sr-only">: {voice.name}</span>
            </Button>
            <span aria-hidden="true" className={classes.spacer} />
            {own ? (
              <>
                <Button variant="default" size="sm" onClick={onStartEdit}>
                  Đổi tên<span className="vd-sr-only"> giọng {voice.name}</span>
                </Button>
                <Button variant="outline" color="red" size="sm" onClick={onAskDelete}>
                  Xoá<span className="vd-sr-only"> giọng {voice.name}</span>
                </Button>
              </>
            ) : null}
          </div>
        </>
      ) : null}

      {editing ? (
        <form
          className={`${classes.editBox} ${classes.dlg}`}
          onSubmit={(event) => {
            event.preventDefault();
            onEditSave();
          }}
        >
          <TextInput
            id={nameId}
            label="Tên giọng"
            value={edit.name}
            maxLength={80}
            disabled={edit.saving}
            onChange={(event) => onEditChange({ name: event.currentTarget.value })}
            error={nameInvalid ? 'Bạn đặt tên cho giọng nhé.' : undefined}
            description={nameInvalid ? undefined : 'Tên này hiện khi bạn chọn giọng cho nhân vật.'}
            inputWrapperOrder={['label', 'input', 'description', 'error']}
            data-autofocus
          />
          <div className={classes.fieldGroup}>
            <span className={classes.fieldLabel} id={`${nameId}-loai`}>
              Loại giọng
            </span>
            <SlideTabs
              kind="radio"
              size="sm"
              aria-labelledby={`${nameId}-loai`}
              disabled={edit.saving}
              value={edit.gender === '' ? 'none' : edit.gender}
              onChange={(value) => onEditChange({ gender: value === 'none' ? '' : value })}
              options={GENDER_OPTIONS.map((o) => ({ value: o.value === '' ? ('none' as const) : o.value, label: o.label }))}
            />
          </div>
          {edit.error ? (
            <p role="alert" className={classes.reason} data-error="true">
              {edit.error}
            </p>
          ) : null}
          <div className={classes.editButtons}>
            <Button variant="default" size="sm" onClick={onEditCancel} disabled={edit.saving}>
              Huỷ
            </Button>
            <Button type="submit" size="sm" loading={edit.saving}>
              Lưu
            </Button>
          </div>
        </form>
      ) : null}

      {deleting ? deleteDialog : null}
    </article>
  );
}

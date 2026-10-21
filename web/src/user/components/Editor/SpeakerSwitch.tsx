import { Menu } from '@mantine/core';

import { IconCheck } from '@/shared/components/icons';

import type { SpeakerInfo } from './editorModel';
import classes from './Editor.module.css';
import { IconSpinner } from './mediaIcons';
import { SPEAKER_SPLIT_ACTION, SPEAKER_SPLIT_HINT, SPEAKER_SWITCH_TIP, SPEAKER_SWITCH_TITLE } from './speakerEdit';

export interface SpeakerSwitchProps {
  who: SpeakerInfo;
  speakers: readonly SpeakerInfo[];
  /** Đang lồng tiếng, chỉ đọc hoặc câu đang chạy task: chỉ hiện tên. */
  disabled: boolean;
  busy: boolean;
  onAssign: (speakerId: string) => void;
  onSplit: () => void;
}

/**
 * Tên nhân vật ở đầu thẻ câu đang sửa. Bấm vào để chọn lại người nói của câu (POST speakers/{id}/assign) hoặc tách
 * câu thành một nhân vật mới (POST speakers/split). Khi không sửa được thì giữ nguyên dáng tiêu đề cũ.
 */
export function SpeakerSwitch({ who, speakers, disabled, busy, onAssign, onSplit }: SpeakerSwitchProps) {
  const label = (
    <>
      <span aria-hidden="true" className={classes.dot} />
      <span className={classes.cardWhoName}>{who.name}</span>
    </>
  );
  if (disabled) {
    return (
      <h3 id="ed-title" className={classes.cardWho} data-spk={who.palette}>
        {label}
      </h3>
    );
  }
  return (
    <h3 id="ed-title" className={classes.cardWho} data-spk={who.palette}>
      <Menu position="bottom-start" withinPortal shadow="md">
        <Menu.Target>
          <button
            type="button"
            className={classes.whoSwitch}
            title={SPEAKER_SWITCH_TIP}
            aria-label={`${who.name}. ${SPEAKER_SWITCH_TIP}`}
            aria-busy={busy}
            disabled={busy}
          >
            {label}
            {busy ? (
              <IconSpinner size={15} className={classes.spin} />
            ) : (
              <span aria-hidden="true" className={classes.whoCaret}>
                ▾
              </span>
            )}
          </button>
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Label>{SPEAKER_SWITCH_TITLE}</Menu.Label>
          {speakers.map((speaker) => {
            const current = speaker.id === who.id;
            return (
              <Menu.Item
                key={speaker.id}
                disabled={current}
                leftSection={<span aria-hidden="true" className={classes.dot} data-spk={speaker.palette} />}
                rightSection={current ? <IconCheck size={16} strokeWidth={2.8} /> : null}
                onClick={() => onAssign(speaker.id)}
              >
                {speaker.name}
              </Menu.Item>
            );
          })}
          <Menu.Divider />
          <Menu.Item onClick={onSplit} title={SPEAKER_SPLIT_HINT}>
            {SPEAKER_SPLIT_ACTION}
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </h3>
  );
}

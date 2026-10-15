import type { CSSProperties } from 'react';

import classes from './SpeakerAvatar.module.css';
import { speakerColor } from './speakerModel';

/** Cỡ chữ theo đường kính, như artboard (40 → 14px, 68 → 22px). */
const FONT_SIZE: Record<SpeakerAvatarSize, number> = { 24: 10, 28: 11, 34: 13, 38: 13, 40: 14, 44: 15, 68: 22 };

export type SpeakerAvatarSize = 24 | 28 | 34 | 38 | 40 | 44 | 68;

export interface SpeakerAvatarProps {
  /** Chữ trong vòng tròn ("LT", "N2", "··"). */
  text: string;
  /** Vị trí của nhân vật trong danh sách (chọn màu); "group" là cột Cả nhóm. */
  colorIndex: number | 'group';
  size?: SpeakerAvatarSize;
  className?: string;
}

/** Vòng tròn màu của nhân vật (tab, Tóm tắt, gộp, ma trận xưng hô). */
export function SpeakerAvatar({ text, colorIndex, size = 40, className }: SpeakerAvatarProps) {
  const style: CSSProperties = {
    width: size,
    height: size,
    fontSize: FONT_SIZE[size],
    background: speakerColor(colorIndex),
  };
  return (
    <span aria-hidden="true" className={className ? `${classes.avatar} ${className}` : classes.avatar} style={style}>
      {text}
    </span>
  );
}

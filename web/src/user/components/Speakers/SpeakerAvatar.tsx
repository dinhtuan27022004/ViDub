import classes from './SpeakerAvatar.module.css';

export interface SpeakerAvatarProps {
  /** Chữ trong vòng tròn ("LT", "N2", "··"). */
  text: string;
  /** Vị trí của nhân vật trong danh sách (chọn màu); "group" là cột Cả nhóm. */
  colorIndex: number | 'group';
  size?: 24 | 28 | 32;
}

/** Vòng tròn màu của nhân vật (tab, Tóm tắt, ma trận xưng hô): màu theo thứ tự nhân vật như prototype. */
export function SpeakerAvatar({ text, colorIndex, size = 32 }: SpeakerAvatarProps) {
  const color = colorIndex === 'group' ? 'group' : String(colorIndex % 6);
  return (
    <span aria-hidden="true" className={classes.avatar} data-color={color} data-size={size}>
      {text}
    </span>
  );
}

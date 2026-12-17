import classes from '../MosPage.module.css';

export interface ProgressTicksProps {
  /** Đã lưu hay chưa, theo thứ tự bài. */
  flags: readonly boolean[];
  /** Vị trí bài đang làm (viền xanh), -1 khi không có. */
  current: number;
  label: string;
  valueText: string;
}

/** Thanh 30 vạch: vạch xanh là câu đã lưu, vạch viền là câu đang làm. */
export function ProgressTicks({ flags, current, label, valueText }: ProgressTicksProps) {
  const saved = flags.filter(Boolean).length;
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={flags.length}
      aria-valuenow={saved}
      aria-valuetext={valueText}
      className={classes.ticks}
    >
      {flags.map((on, i) => (
        <span
          key={i}
          aria-hidden="true"
          className={classes.tick}
          data-saved={on || undefined}
          data-current={i === current || undefined}
        />
      ))}
    </div>
  );
}

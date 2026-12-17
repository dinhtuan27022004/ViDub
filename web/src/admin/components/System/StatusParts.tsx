import classes from './System.module.css';
import type { SysTone } from './systemModel';

/** Chấm trạng thái: xanh lá hoạt động, xanh dương đang bận (nhấp nháy), cam chậm, đỏ mất kết nối, xám chưa có. */
export function Dot({ tone, size }: { tone: SysTone; size?: 'sm' }) {
  return <span aria-hidden="true" className={classes.dot} data-tone={tone} data-size={size} />;
}

/** Nhãn bo tròn có chấm: "Đang bận", "Còn nhiều chỗ", "12 trên 14 bộ đã cài". */
export function Pill({ tone, label, dot = true }: { tone: SysTone | 'info'; label: string; dot?: boolean }) {
  return (
    <span className={classes.pill} data-tone={tone}>
      {dot && tone !== 'info' ? <Dot tone={tone} size="sm" /> : null}
      {label}
    </span>
  );
}

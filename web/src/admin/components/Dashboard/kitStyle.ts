/** Phần không phải component của AdminKit (tách riêng để Fast Refresh của Vite chạy đúng). */
import type { CSSProperties } from 'react';

import kit from './AdminKit.module.css';

/** Trễ hiện dần (ms ở tốc độ chuẩn) cho class vd-fade-up / vd-pop, nhân --vd-motion-k. */
export function delay(ms: number): CSSProperties {
  return { animationDelay: `calc(var(--vd-motion-k) * ${ms}ms)` };
}

export { kit };

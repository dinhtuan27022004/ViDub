import { useEffect, useRef, useState } from 'react';

/** Người dùng chọn giảm chuyển động ở hệ điều hành: số hiện ngay giá trị cuối. */
function prefersReducedMotion(): boolean {
  try {
    return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

/** Chậm dần về cuối (cubic out), giống `ease()` của prototype. */
function easeOut(p: number): number {
  const t = Math.max(0, Math.min(1, p));
  return 1 - (1 - t) ** 3;
}

export interface CountUpOptions {
  /** Thời lượng (ms) ở tốc độ chuẩn; prototype dùng 1100ms cho ô số liệu. */
  duration?: number;
  /** Chờ trước khi bắt đầu đếm (ms), để khớp nhịp hiện dần của ô. */
  delay?: number;
}

/**
 * Số đếm lên từ 0 tới `target` khi mới hiện (prototype AdminDashboardGold: "số đếm lên"), và trượt từ số cũ sang
 * số mới khi dữ liệu làm mới. Trả về số thực; nơi gọi tự làm tròn và định dạng. Tôn trọng prefers-reduced-motion.
 */
export function useCountUp(target: number, { duration = 1100, delay = 0 }: CountUpOptions = {}): number {
  const [reduced] = useState(prefersReducedMotion);
  const [value, setValue] = useState(() => (reduced ? target : 0));
  const shown = useRef(reduced ? target : 0);

  useEffect(() => {
    if (reduced || !Number.isFinite(target)) {
      shown.current = target;
      const raf = requestAnimationFrame(() => setValue(target));
      return () => cancelAnimationFrame(raf);
    }
    const from = shown.current;
    if (from === target) return undefined;
    let raf = 0;
    const start = performance.now() + delay;
    const step = (now: number) => {
      const p = duration > 0 ? (now - start) / duration : 1;
      const next = p <= 0 ? from : from + (target - from) * easeOut(p);
      shown.current = next;
      setValue(next);
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, duration, delay, reduced]);

  return value;
}

import { useEffect, useRef, useState } from 'react';

function reducedMotion(): boolean {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

/** Hệ số thời lượng chuyển động (--vd-motion-k trên :root, mặc định 1). */
function motionK(): number {
  try {
    const k = Number.parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--vd-motion-k'));
    return Number.isFinite(k) && k > 0 ? k : 1;
  } catch {
    return 1;
  }
}

/**
 * Số đếm dần tới `target` (ease-out bậc 3, khoảng 900 ms nhân --vd-motion-k), như số dư ở prototype
 * DashboardGold.dc.html: lần đầu đếm từ 0, sau đó đếm từ số đang hiện tới số mới. Người dùng chọn giảm chuyển động
 * thì hiện ngay số cuối.
 */
export function useCountUp(target: number, durationMs = 900): number {
  const [shown, setShown] = useState(() => (reducedMotion() ? target : 0));
  // Số đang hiện, cập nhật trong khung hình (không đọc state cũ trong effect).
  const last = useRef<number | null>(null);

  useEffect(() => {
    const from = last.current ?? (reducedMotion() ? target : 0);
    const duration = reducedMotion() ? 0 : durationMs * motionK();
    let start: number | null = null;
    let raf = 0;
    const step = (now: number) => {
      start ??= now;
      const p = duration > 0 ? Math.min(1, (now - start) / duration) : 1;
      const value = Math.round(from + (target - from) * (1 - (1 - p) ** 3));
      last.current = value;
      setShown(value);
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    // Tab chạy nền không có khung hình: vẫn hiện đúng số cuối.
    const done = window.setTimeout(() => {
      last.current = target;
      setShown(target);
    }, duration + 200);
    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(done);
    };
  }, [target, durationMs]);

  return shown;
}

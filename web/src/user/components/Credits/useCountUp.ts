/**
 * Số đếm lên của thẻ số dư (artboard CreditsGold): lần đầu đếm từ 0, sau đó mỗi lần số dư đổi thì đếm từ số đang
 * hiện tới số mới trong khoảng 1 giây (nhân --vd-motion-k), dịu dần ở cuối. Người dùng bật giảm chuyển động thì hiện
 * ngay số cuối.
 */
import { useEffect, useRef, useState } from 'react';

const DURATION_MS = 1000;

function motionFactor(): number {
  if (typeof window === 'undefined') return 1;
  const raw = getComputedStyle(document.documentElement).getPropertyValue('--vd-motion-k');
  const k = Number.parseFloat(raw);
  return Number.isFinite(k) && k > 0 ? k : 1;
}

function reducedMotion(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
    : false;
}

/** Trả số đang hiện; `target` null khi chưa có số dư (giữ 0). */
export function useCountUp(target: number | null): number {
  const [shown, setShown] = useState(0);
  const shownRef = useRef(0);

  useEffect(() => {
    if (target === null) return undefined;
    const from = shownRef.current;
    if (from === target) return undefined;
    const set = (value: number) => {
      shownRef.current = value;
      setShown(value);
    };
    // Giảm chuyển động: thời lượng 0, khung hình đầu tiên đã là số cuối.
    const duration = reducedMotion() ? 0 : DURATION_MS * motionFactor();
    const start = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const p = duration > 0 ? Math.min(1, (now - start) / duration) : 1;
      const eased = 1 - (1 - p) ** 3;
      set(Math.round(from + (target - from) * eased));
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => {
      cancelAnimationFrame(raf);
      // Bị ngắt giữa chừng (số dư đổi tiếp hoặc rời trang): lần sau đếm tiếp từ số đang hiện.
    };
  }, [target]);

  return shown;
}

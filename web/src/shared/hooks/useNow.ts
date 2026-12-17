import { useEffect, useState } from 'react';

/** Thời điểm hiện tại (ms), cập nhật mỗi `intervalMs` khi `enabled` (đếm ngược, "3 giây trước"). */
export function useNow(intervalMs = 1000, enabled = true): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!enabled) return undefined;
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs, enabled]);
  return now;
}

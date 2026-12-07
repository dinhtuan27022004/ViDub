/**
 * Tiện ích giao diện cho e2e: đợi trang đứng yên trước khi bấm vào menu hay danh sách thả xuống. Khi máy bận, cuộn
 * mượt (đưa câu đang mở vào giữa màn hình) và hiệu ứng mở khung kéo dài hơn bình thường; bấm lúc trang còn đang
 * cuộn thì điểm bấm rơi vào phần tử khác và menu đóng lại.
 */
import type { Page } from '@playwright/test';

/** Đợi trang và các vùng cuộn thôi cuộn, rồi đợi các hiệu ứng có hồi kết (bỏ qua vòng quay chờ lặp vô hạn) chạy xong. */
export async function settle(page: Page): Promise<void> {
  await page.evaluate(async () => {
    const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    const position = () => {
      const boxes = Array.from(document.querySelectorAll<HTMLElement>('[role="list"], [role="menu"], [role="listbox"]'));
      return boxes.reduce((sum, el) => sum + el.scrollTop, window.scrollX * 7 + window.scrollY);
    };
    let last = Number.NaN;
    let still = 0;
    for (let i = 0; i < 300 && still < 4; i += 1) {
      await frame();
      const now = position();
      still = now === last ? still + 1 : 0;
      last = now;
    }
    const finite = document
      .getAnimations()
      .filter((animation) => animation.effect?.getComputedTiming().iterations !== Infinity);
    await Promise.all(finite.map((animation) => animation.finished.catch(() => undefined)));
  });
}

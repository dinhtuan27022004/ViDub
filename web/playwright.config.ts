import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { defineConfig, devices } from '@playwright/test';

const here = path.dirname(fileURLToPath(import.meta.url));

// Trình duyệt Playwright luôn nằm trong repo (.cache/playwright), không ghi ra ổ hệ thống.
process.env.PLAYWRIGHT_BROWSERS_PATH ??= path.resolve(here, '../.cache/playwright');

/** Cổng riêng cho e2e để không đụng dev server 15173 đang chạy. */
const PORT = Number(process.env.E2E_PORT ?? 15183);
const BASE_URL = `http://127.0.0.1:${PORT}`;

export default defineConfig({
  testDir: './e2e',
  // e2e/live chạy với API thật qua cấu hình riêng (e2e/live/playwright.live.config.ts), không chạy ở đây.
  testIgnore: ['live/**'],
  timeout: 30_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: BASE_URL,
    locale: 'vi-VN',
    timezoneId: 'Asia/Ho_Chi_Minh',
    // public/sw.js trả trang điều hướng thay trình duyệt, page.route không thấy request đó: tắt trong test.
    serviceWorkers: 'block',
    // Không chờ hiệu ứng mở dropdown (pop 220 ms) khi máy đang tải nặng: bấm option trong lúc dropdown còn chạy
    // hiệu ứng làm test chập chờn. Giao diện tôn trọng prefers-reduced-motion (theme.respectReducedMotion).
    reducedMotion: 'reduce',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `npx vite --host 127.0.0.1 --port ${PORT} --strictPort`,
    url: BASE_URL,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    // Mọi request /api trong e2e phải được page.route giả lập; request lọt ra ngoài rơi vào cổng chết (502)
    // thay vì gọi nhầm API thật đang chạy trên máy dev.
    env: { DUB_API_URL: 'http://127.0.0.1:9' },
  },
});

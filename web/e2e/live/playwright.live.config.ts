import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { defineConfig, devices } from '@playwright/test';

const here = path.dirname(fileURLToPath(import.meta.url));

// Trình duyệt Playwright nằm trong repo (.cache/playwright), không ghi ra ổ hệ thống.
process.env.PLAYWRIGHT_BROWSERS_PATH ??= path.resolve(here, '../../../.cache/playwright');

/**
 * Cấu hình chạy e2e trên stack thật (API + worker + web đã khởi sẵn, xem docs/dev/run-local.md):
 *   LIVE_BASE_URL=http://127.0.0.1:15173 npx playwright test -c e2e/live/playwright.live.config.ts
 * Không tự khởi web server, không giả lập API. Khâu thật chạy lâu nên timeout tính bằng phút
 * (LIVE_TIMEOUT_MIN, mặc định 30 phút cho profile dev; model thật cần 60–90 phút).
 */
export default defineConfig({
  testDir: here,
  testMatch: /.*\.spec\.ts$/,
  timeout: Number(process.env.LIVE_TIMEOUT_MIN ?? 30) * 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: 'list',
  outputDir: path.resolve(here, '../../test-results/live'),
  use: {
    baseURL: process.env.LIVE_BASE_URL ?? 'http://127.0.0.1:15173',
    locale: 'vi-VN',
    timezoneId: 'Asia/Ho_Chi_Minh',
    // public/sw.js trả trang điều hướng thay trình duyệt, page.route không thấy request đó: tắt trong test.
    serviceWorkers: 'block',
    acceptDownloads: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});

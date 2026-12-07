import { test } from '@playwright/test';

import { adminStats, MINH_ANH, HOANG_LONG, usersPage } from './fixtures/admin1';
import { adminRoutes, billingRoutes, CAPABILITIES, health, MOS_SETS, mosResultsHandler, STATS, systemStatus } from './fixtures/admin2';
import { mockApi } from './mockApi';

/**
 * Ảnh chụp mọi màn quản trị với API giả lập, để soát giao diện bằng mắt. Ảnh nằm trong thư mục kết quả của test
 * (test-results/…, xoá mỗi lần chạy); đặt E2E_SHOTS_DIR để ghi vào thư mục khác.
 */
function shot(name: string): string {
  const dir = process.env.E2E_SHOTS_DIR;
  return dir ? `${dir}/${name}.png` : test.info().outputPath(`${name}.png`);
}

test.use({ viewport: { width: 1440, height: 900 } });

const pages: [string, string][] = [
  ['dashboard', '/admin'],
  ['users', '/admin/users'],
  ['billing-overview', '/admin/billing'],
  ['billing-tx', '/admin/billing?tab=transactions'],
  ['billing-pricing', '/admin/billing?tab=pricing'],
  ['billing-packs', '/admin/billing?tab=packs'],
  ['eval-overview', '/admin/eval'],
  ['eval-share', '/admin/eval?tab=share'],
  ['eval-results', '/admin/eval?tab=results'],
  ['eval-voices', '/admin/eval?tab=voices'],
  ['sys-overview', '/admin/system'],
  ['sys-machine', '/admin/system?tab=machine'],
  ['sys-queue', '/admin/system?tab=queue'],
  ['sys-engines', '/admin/system?tab=engines'],
  ['sys-storage', '/admin/system?tab=storage'],
];
for (const [name, url] of pages) {
  test(name, async ({ page }) => {
    await mockApi(page, {
      ...billingRoutes(),
      ...adminRoutes({
        'GET /api/v1/eval/mos/sets': { body: MOS_SETS },
        'GET /api/v1/eval/mos/results': mosResultsHandler,
        'GET /api/v1/system/status': () => ({ body: systemStatus(new Date(), { gpuOnline: name !== 'sys-overview' }) }),
        'GET /api/v1/health': () => ({ body: health(name === 'sys-overview' ? { gpu_worker: 'offline' } : {}) }),
        'GET /api/v1/system/capabilities': { body: CAPABILITIES },
        'GET /api/v1/admin/stats': { body: name === 'dashboard' || name === 'users' ? adminStats() : STATS },
        'GET /api/v1/admin/users': { body: usersPage([MINH_ANH, HOANG_LONG]) },
      }),
    });
    await page.goto(url);
    await page.waitForTimeout(3000);
    await page.screenshot({ path: shot(name), fullPage: true });
  });
}
test('mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockApi(page, billingRoutes());
  await page.goto('/admin/billing?tab=transactions');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: shot('mobile-tx'), fullPage: true });
});

test('login', async ({ page }) => {
  await mockApi(page, { 'GET /api/v1/admin/auth/me': { status: 401, body: { error: { code: 'UNAUTHORIZED', message: 'x', details: {} } } } });
  await page.goto('/admin/login');
  await page.waitForTimeout(1200);
  await page.screenshot({ path: shot('login'), fullPage: true });
});

import { test } from '@playwright/test';

import { adminRoutes, billingRoutes, CAPABILITIES, health, MOS_SETS, mosResultsHandler, STATS, systemStatus } from './fixtures/admin2';
import { mockApi } from './mockApi';

const OUT = '/tmp/claude-1000/-data-hdd-Project-ViDub/ee1fe65e-581f-48ce-b6e6-840fb0eb6ff3/scratchpad/shots';
test.use({ viewport: { width: 1440, height: 900 } });

const pages: [string, string][] = [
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
        'GET /api/v1/admin/stats': { body: STATS },
      }),
    });
    await page.goto(url);
    await page.waitForTimeout(1500);
    await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true });
  });
}
test('mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockApi(page, billingRoutes());
  await page.goto('/admin/billing?tab=transactions');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/mobile-tx.png`, fullPage: true });
});

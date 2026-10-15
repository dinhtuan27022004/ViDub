// Sinh icon PNG cho PWA từ public/icons/icon.svg và icon-maskable.svg bằng Chromium của Playwright
// (.cache/playwright). Chạy lại khi đổi logo: node scripts/gen-icons.mjs
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { chromium } from '@playwright/test';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
process.env.PLAYWRIGHT_BROWSERS_PATH ??= path.resolve(root, '../.cache/playwright');
const icons = path.join(root, 'public', 'icons');

/** @type {Array<[source: string, target: string, size: number]>} svg nguồn, PNG đích, cạnh px */
const TARGETS = [
  ['icon.svg', 'icon-192.png', 192],
  ['icon.svg', 'icon-512.png', 512],
  ['icon-maskable.svg', 'icon-maskable-512.png', 512],
  ['icon-maskable.svg', 'apple-touch-icon.png', 180],
];

const browser = await chromium.launch();
try {
  for (const [source, target, size] of TARGETS) {
    const svg = readFileSync(path.join(icons, source), 'utf8');
    const page = await browser.newPage({ viewport: { width: size, height: size } });
    await page.setContent(
      `<style>html,body{margin:0}svg{display:block;width:${size}px;height:${size}px}</style>${svg}`,
    );
    await page.screenshot({ path: path.join(icons, target), omitBackground: false });
    await page.close();
    console.log(`${target} ${size}x${size}`);
  }
} finally {
  await browser.close();
}

// Chụp SVG thành PNG bằng Chromium của Playwright, có font Be Vietnam Pro của ứng dụng.
const path = require('node:path');
const fs = require('node:fs');
const { chromium } = require(process.env.PW_MODULE);
const dir = process.argv[2];
const fontDir = process.env.FONT_DIR;
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ deviceScaleFactor: 1 });
  for (const file of fs.readdirSync(dir).filter((f) => f.endsWith('.svg')).sort()) {
    const svg = fs.readFileSync(path.join(dir, file), 'utf8');
    const w = Number(/width="(\d+)"/.exec(svg)[1]);
    const h = Number(/height="(\d+)"/.exec(svg)[1]);
    await page.setViewportSize({ width: w, height: h });
    const links = [400, 500, 600, 700, 800]
      .map((wt) => `<link rel="stylesheet" href="file://${fontDir}/${wt}.css">`)
      .join('');
    const html = path.join(dir, file.replace('.svg', '.html'));
    fs.writeFileSync(html, `<!doctype html><html><head><meta charset="utf-8">${links}
      <style>html,body{margin:0;padding:0;background:#fff}</style></head><body>${svg}</body></html>`);
    await page.goto('file://' + html, { waitUntil: 'load' });
    await page.evaluate(async () => { await document.fonts.ready; });
    await page.waitForTimeout(150);
    await page.screenshot({ path: path.join(dir, file.replace('.svg', '.png')), clip: { x: 0, y: 0, width: w, height: h } });
    console.log('ok', file, w, h);
  }
  await browser.close();
})();

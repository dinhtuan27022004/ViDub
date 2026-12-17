// Dựng PNG từ tệp draw.io bằng chính bộ vẽ của draw.io: node drawio_render.cjs <tệp.drawio> <tệp.png>
// DRAWIO_WEBAPP: thư mục webapp của draw.io (có js/viewer-static.min.js); mặc định lấy từ extension draw.io của VS Code.
// PW_MODULE: gói playwright (ví dụ web/node_modules/playwright). Trang chạy cục bộ, chặn mọi truy cập mạng.
const fs = require("fs");
const os = require("os");
const path = require("path");
const { chromium } = require(process.env.PW_MODULE || "playwright");

const webapp = process.env.DRAWIO_WEBAPP || (() => {
  for (const d of [".vscode", ".antigravity"].map((x) => path.join(os.homedir(), x, "extensions"))) {
    const e = fs.existsSync(d) && fs.readdirSync(d).filter((n) => n.startsWith("hediet.vscode-drawio-")).sort().pop();
    if (e) return path.join(d, e, "drawio/src/main/webapp");
  }
  throw new Error("Không thấy draw.io, hãy đặt DRAWIO_WEBAPP");
})();

// Roboto thường và đậm; dải ký tự của từng tệp lấy từ excalidraw_render.cjs để không chép hai nơi.
const FONT_DIR = path.join(__dirname, "..", "fonts", "roboto");
const ranges = [...fs.readFileSync(path.join(__dirname, "excalidraw_render.cjs"), "utf8")
  .matchAll(/\["(roboto-[\w-]+)-400-normal\.woff2", "([^"]+)"\]/g)];
const css = [400, 700].flatMap((w) => ranges.map(([, f, r]) =>
  `@font-face{font-family:Roboto;font-weight:${w};src:url(data:font/woff2;base64,${
    fs.readFileSync(path.join(FONT_DIR, `${f}-${w}-normal.woff2`)).toString("base64")}) format("woff2");unicode-range:${r}}`)).join("\n");

const [, , src, out] = process.argv;
(async () => {
  const xml = fs.readFileSync(src, "utf8");
  const [w, h] = ["pageWidth", "pageHeight"].map((k) => +xml.match(new RegExp(`${k}="(\\d+)"`))[1]);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 2.5 });
  await page.route(/^https?:/, (r) => r.abort());
  page.on("pageerror", (e) => console.error("pageerror", e.message));
  await page.setContent(`<style>${css}\nbody{margin:0;background:#fff}#g{position:absolute;left:0;top:0;width:${w}px;height:${h}px;overflow:hidden}</style>
    <div id="g"></div>`);
  await page.evaluate(() => Promise.all([...document.fonts].map((f) => f.load())));
  await page.addScriptTag({ path: path.join(webapp, "js/viewer-static.min.js") });
  const info = await page.evaluate((x) => {
    const doc = mxUtils.parseXml(x);
    const model = doc.getElementsByTagName("mxGraphModel")[0];
    const g = new Graph(document.getElementById("g"));
    g.setEnabled(false);
    new mxCodec(doc).decode(model, g.getModel());
    g.view.scaleAndTranslate(1, 0, 0);
    g.refresh();
    document.getElementById("g").scrollTo(0, 0);
    // chữ tràn khỏi ô
    const over = [];
    for (const c of Object.values(g.getModel().cells)) {
      const s = g.view.getState(c);
      if (!s || !c.vertex || !s.text || !s.text.node) continue;
      const el = s.text.node.querySelector("foreignObject div div div") || s.text.node;
      const b = el.getBoundingClientRect();
      const r = document.createRange(); r.selectNodeContents(el);
      const q = r.getBoundingClientRect();
      if (q.width > s.width - 4 || q.height > s.height + 1) over.push([el.textContent.slice(0, 40), q.width | 0, s.width | 0, q.height | 0, s.height | 0]);
    }
    const fonts = [...new Set([...document.querySelectorAll("#g foreignObject div div div")].map((e) => getComputedStyle(e).fontFamily))];
    return { over, fonts, b: g.getGraphBounds() };
  }, xml);
  await page.waitForTimeout(500);
  await page.screenshot({ path: out });
  console.log(JSON.stringify(info));
  await browser.close();
})();

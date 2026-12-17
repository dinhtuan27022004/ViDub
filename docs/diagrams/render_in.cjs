// Chụp SVG thành PNG để in: chữ Roboto nhúng sẵn, ảnh ra rộng khoảng 3 200 điểm (hơn 500 dpi ở khổ 16 cm).
// node render_in.cjs <thư mục có .svg>   (cần PW_MODULE trỏ tới web/node_modules/playwright)
const fs = require("fs"), path = require("path");
const { chromium } = require(process.env.PW_MODULE || "playwright");
const FONT_DIR = path.join(__dirname, "fonts", "roboto");
const ranges = [...fs.readFileSync(path.join(__dirname, "chuong-2", "excalidraw_render.cjs"), "utf8")
  .matchAll(/\["(roboto-[\w-]+)-400-normal\.woff2", "([^"]+)"\]/g)];
const css = [400, 700].flatMap((w) => ranges.map(([, f, r]) =>
  `@font-face{font-family:Roboto;font-weight:${w};src:url(data:font/woff2;base64,${
    fs.readFileSync(path.join(FONT_DIR, `${f}-${w}-normal.woff2`)).toString("base64")}) format("woff2");unicode-range:${r}}`)).join("\n");
(async () => {
  const dir = process.argv[2], browser = await chromium.launch();
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith(".svg")).sort()) {
    const svg = fs.readFileSync(path.join(dir, f), "utf8");
    const [w, h] = ["width", "height"].map((k) => Math.ceil(+new RegExp(`${k}="([\\d.]+)"`).exec(svg)[1]));
    const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 3200 / w });
    await page.setContent(`<meta charset=utf-8><style>${css}\nhtml,body{margin:0;background:#fff}svg{display:block}</style>${svg}`);
    await page.evaluate(() => Promise.all([...document.fonts].map((x) => x.load())));
    await page.waitForTimeout(150);
    await page.screenshot({ path: path.join(dir, f.replace(".svg", ".png")), clip: { x: 0, y: 0, width: w, height: h } });
    console.log(f, w, h, "cỡ chữ in = px ×", (453.5 / w).toFixed(3), "pt; cao", (16 * h / w).toFixed(1), "cm");
    await page.close();
  }
  await browser.close();
})();

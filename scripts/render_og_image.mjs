// Run from the repo root: node scripts/render_og_image.mjs
// Renders public/og-image.png (1200x630), the link-preview image index.html
// names: the Point mark (public/icons/aleph-icon.svg's drawing), the wordmark and
// the landing page's headline, in the app's own self-hosted fonts. Uses the
// lockfile's Playwright and Chrome for Testing (PW_CHROMIUM_PATH may select it).
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
const frontend = new URL("../src/aleph/web/frontend/", import.meta.url);
const require = createRequire(new URL("package.json", frontend));
const { chromium } = require("@playwright/test");
const font = async (pkg, file) =>
  (await readFile(new URL(`node_modules/@fontsource-variable/${pkg}/files/${file}`, frontend))).toString("base64");
const literata = await font("literata", "literata-latin-wght-normal.woff2");
const instrument = await font("instrument-sans", "instrument-sans-latin-wght-normal.woff2");
const html = `<style>
@font-face{font-family:Literata;src:url(data:font/woff2;base64,${literata}) format("woff2");font-weight:300 900}
@font-face{font-family:Instrument;src:url(data:font/woff2;base64,${instrument}) format("woff2");font-weight:400 700}
html,body{margin:0;width:1200px;height:630px;background:#11161b;color:#ebe6da}
main{box-sizing:border-box;height:630px;padding:84px 96px;display:flex;flex-direction:column;justify-content:space-between}
.lockup{display:flex;align-items:center;gap:22px;font:500 46px/1 Literata;letter-spacing:-0.01em}
svg{width:68px;height:68px;color:#56b3ab}
h1{margin:0;max-width:930px;font:500 66px/1.1 Literata;letter-spacing:-0.015em;text-wrap:balance}
p{margin:0;font:400 28px/1.4 Instrument;color:#a5a89f}
</style><main>
<div class="lockup"><svg viewBox="103 97 306 306"><g fill="none" stroke="currentColor" stroke-width="28"><circle cx="256" cy="250" r="136" stroke-opacity="0.3"/><circle cx="256" cy="296" r="90" stroke-opacity="0.6"/></g><circle cx="256" cy="338" r="62" fill="currentColor"/></svg>Aleph</div>
<h1>Name a topic. Aleph writes a path that teaches it, one lesson at a time.</h1>
<p>Short lessons, Quick checks and a tutor, from any topic, link or paper.</p>
</main>`;
const browser = await chromium.launch({ executablePath: process.env.PW_CHROMIUM_PATH || undefined });
try {
  const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 });
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: fileURLToPath(new URL("public/og-image.png", frontend)) });
  console.log(`Rendered og-image.png with Chromium ${browser.version()}`);
} finally {
  await browser.close();
}

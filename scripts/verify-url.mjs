import { chromium } from 'playwright';

const url = process.argv[2];
if (!url) {
  console.error('Usage: node verify-url.mjs <url>');
  process.exit(2);
}

const pageErrors = [];
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
page.on('console', (msg) => {
  if (msg.type() === 'error') pageErrors.push(`console: ${msg.text()}`);
});
page.on('pageerror', (err) => pageErrors.push(`pageerror: ${err.message}`));

const response = await page.goto(url, { waitUntil: 'networkidle', timeout: 180000 });
const status = response?.status() ?? 0;
await page.waitForTimeout(8000);
const webglOk = await page.evaluate(() => {
  const c = document.querySelector('canvas');
  if (!c) return { hasCanvas: false, gl: false };
  const gl = c.getContext('webgl') || c.getContext('webgl2');
  return { hasCanvas: true, gl: !!gl, drawingBufferWidth: gl?.drawingBufferWidth };
});
await browser.close();

console.log(JSON.stringify({ url, httpStatus: status, webgl: webglOk, pageErrors }, null, 2));
process.exit(status === 200 && webglOk.gl && pageErrors.length === 0 ? 0 : 1);
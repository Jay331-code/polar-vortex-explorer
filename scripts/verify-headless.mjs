import { chromium } from 'playwright';
import { createServer } from 'http';
import { readFile } from 'fs/promises';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const port = 8765;

function staticServer() {
  return createServer(async (req, res) => {
    const url = new URL(req.url || '/', `http://127.0.0.1:${port}`);
  let path = url.pathname === '/' ? '/index.html' : url.pathname;
    try {
      const body = await readFile(join(root, path));
      const ext = path.split('.').pop();
      const ct =
        ext === 'html' ? 'text/html; charset=utf-8' :
        ext === 'js' ? 'application/javascript' :
        ext === 'css' ? 'text/css' : 'application/octet-stream';
      res.writeHead(200, { 'Content-Type': ct });
      res.end(body);
    } catch {
      res.writeHead(404);
      res.end('Not found');
    }
  });
}

const server = staticServer();
await new Promise((r) => server.listen(port, '127.0.0.1', r));

const errors = [];
const pageErrors = [];

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  viewport: { width: 1280, height: 900 },
});
const page = await context.newPage();

page.on('console', (msg) => {
  if (msg.type() === 'error') pageErrors.push(`console: ${msg.text()}`);
});
page.on('pageerror', (err) => pageErrors.push(`pageerror: ${err.message}`));

const url = `http://127.0.0.1:${port}/`;
const response = await page.goto(url, { waitUntil: 'networkidle', timeout: 120000 });
const status = response?.status() ?? 0;

await page.waitForTimeout(8000);

const webglOk = await page.evaluate(() => {
  const c = document.querySelector('canvas');
  if (!c) return { hasCanvas: false, gl: false };
  const gl = c.getContext('webgl') || c.getContext('webgl2');
  if (!gl) return { hasCanvas: true, gl: false };
  return { hasCanvas: true, gl: true, drawingBufferWidth: gl.drawingBufferWidth };
});

await page.screenshot({ path: join(root, 'desktop-globe.png'), fullPage: false });
await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight * 0.45));
await page.waitForTimeout(500);
await page.screenshot({ path: join(root, 'desktop-lower.png'), fullPage: false });

await browser.close();
server.close();

const summary = {
  httpStatus: status,
  webgl: webglOk,
  pageErrors,
};

console.log(JSON.stringify(summary, null, 2));
if (status !== 200) errors.push(`HTTP ${status}`);
if (!webglOk.hasCanvas) errors.push('No canvas element');
if (!webglOk.gl) errors.push('WebGL context missing');
if (pageErrors.length) errors.push(`${pageErrors.length} console/page errors`);

process.exit(errors.length ? 1 : 0);
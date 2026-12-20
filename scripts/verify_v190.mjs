import { chromium, devices } from "playwright";
import { createServer } from "http";
import { readFile } from "fs/promises";
import { join, dirname } from "path";
import { fileURLToPath } from "url";
import { mkdir } from "fs/promises";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const artifacts = "/opt/cursor/artifacts/polar-vortex-v190";
const port = 8777;

function staticServer() {
  return createServer(async (req, res) => {
    const url = new URL(req.url || "/", `http://127.0.0.1:${port}`);
    let path = url.pathname === "/" ? "dist/index.html" : url.pathname.replace(/^\//, "");
    try {
      const body = await readFile(join(root, path));
      const ct = path.endsWith(".html") ? "text/html; charset=utf-8" : "application/octet-stream";
      res.writeHead(200, { "Content-Type": ct });
      res.end(body);
    } catch {
      res.writeHead(404);
      res.end("not found");
    }
  });
}

async function monitorPage(page) {
  const pageErrors = [];
  const bigNoaa = [];
  page.on("console", (m) => { if (m.type() === "error") pageErrors.push(m.text()); });
  page.on("pageerror", (e) => pageErrors.push(e.message));
  page.on("response", async (r) => {
    const u = r.url();
    if (!/noaa-gfs|noaa-gefs|ecmwf/i.test(u)) return;
    try {
      const len = Number(r.headers()["content-length"] || 0);
      if (len > 20_000_000) bigNoaa.push(len);
    } catch (_) {}
  });
  return { pageErrors, bigNoaa };
}

await mkdir(artifacts, { recursive: true });
const server = staticServer();
await new Promise((r) => server.listen(port, "127.0.0.1", r));
const url = `http://127.0.0.1:${port}/`;
const browser = await chromium.launch({ headless: true });

const dCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
const dPage = await dCtx.newPage();
const dMon = await monitorPage(dPage);
const dResp = await dPage.goto(url, { waitUntil: "networkidle", timeout: 180000 });
await dPage.waitForTimeout(8000);
const dWebgl = await dPage.evaluate(() => {
  const c = document.querySelector("canvas");
  const gl = c && (c.getContext("webgl") || c.getContext("webgl2"));
  return { gl: !!gl, hasCanvas: !!c };
});
const stamps = await dPage.evaluate(() => document.querySelector(".pv190-cycles")?.innerText || "");
await dPage.screenshot({ path: join(artifacts, "desktop-v190-globe.png") });
await dPage.evaluate(() => window.scrollTo(0, 1100));
await dPage.waitForTimeout(500);
await dPage.screenshot({ path: join(artifacts, "desktop-v190-charts.png") });
await dCtx.close();

const iCtx = await browser.newContext(devices["iPhone 12"]);
const iPage = await iCtx.newPage();
const iMon = await monitorPage(iPage);
const iResp = await iPage.goto(url, { waitUntil: "networkidle", timeout: 180000 });
await iPage.waitForTimeout(6000);
await iPage.evaluate(() => document.getElementById("mapStage")?.scrollIntoView({ block: "start" }));
await iPage.waitForTimeout(1500);
const tooltipDismiss = await iPage.evaluate(async () => {
  const hv = document.querySelector(".pv186-hover");
  if (!hv) return null;
  hv.textContent = "Test chart detail banner";
  hv.hidden = false;
  const box = hv.closest(".pv186-info");
  if (box) box.hidden = false;
  await new Promise((r) => setTimeout(r, 50));
  window.scrollBy(0, 400);
  window.dispatchEvent(new Event("scroll"));
  await new Promise((r) => setTimeout(r, 150));
  return !hv.textContent.trim() && hv.hidden;
});
await iPage.screenshot({ path: join(artifacts, "iphone-v190.png"), fullPage: true });
await iCtx.close();
await browser.close();
server.close();

const summary = {
  desktop: { http: dResp?.status(), webgl: dWebgl, errors: dMon.pageErrors, stamps, auto105mb: dMon.bigNoaa },
  iphone: { http: iResp?.status(), tooltipDismiss, errors: iMon.pageErrors },
};
console.log(JSON.stringify(summary, null, 2));
const ok = summary.desktop.http === 200 && summary.desktop.webgl.gl && !summary.desktop.errors.length &&
  !summary.desktop.auto105mb.length && summary.iphone.http === 200 && summary.iphone.tooltipDismiss === true;
process.exit(ok ? 0 : 1);
import { chromium, devices } from "playwright";
import { createServer } from "http";
import { readFile } from "fs/promises";
import { join, dirname } from "path";
import { fileURLToPath } from "url";
import { mkdir } from "fs/promises";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const artifacts = "/opt/cursor/artifacts/polar-vortex-v190-fixed";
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

const desktopChecks = await dPage.evaluate(() => {
  const pvG = typeof PVGrib2;
  const pvR = typeof window.PVRefresh;
  const refreshOk = pvG !== "undefined" && pvR !== "undefined";
  const c = document.querySelector("canvas");
  const gl = c && (c.getContext("webgl") || c.getContext("webgl2"));
  const autoChk = document.getElementById("chkAutoRefresh");
  const btn = document.getElementById("btnRefresh");
  const status = document.getElementById("pvRefreshStatus")?.textContent || "";
  let mapHours = [];
  try {
    const pv = JSON.parse(document.getElementById("pv-data").textContent);
    mapHours = pv.map_hours || [];
  } catch (_) {}
  const daily = mapHours.filter((h) => h % 24 === 0);
  const shiftCells = [...document.querySelectorAll("#faShiftTable tbody td")].map((td) => td.textContent.trim());
  const realShift = shiftCells.filter((t) => t && t !== "—" && /^[\d.+−-]/.test(t));
  const faSectionText = document.getElementById("forecastAccuracy")?.innerText || "";
  const faMae3Alt = document.getElementById("faMae3Alt")?.textContent || "";
  const faMae7Alt = document.getElementById("faMae7Alt")?.textContent || "";
  let expectedWin = "";
  try {
    const fa = JSON.parse(document.getElementById("fa-data").textContent);
    const vw = fa.verification_window || {};
    function fmtUtc(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return "";
      return new Intl.DateTimeFormat("en-US", {
        timeZone: "UTC",
        month: "short",
        day: "numeric",
        year: "numeric",
      }).format(d);
    }
    if (vw.start_utc && vw.end_utc) {
      expectedWin = `${fmtUtc(vw.start_utc)}–${fmtUtc(vw.end_utc)}`;
    }
  } catch (_) {}
  const faStaleText = /Nov 30|Nov 20[\u2013-]30/.test(
    faSectionText + faMae3Alt + faMae7Alt,
  );
  const faSubtitlesLive = expectedWin
    ? faMae3Alt.includes(expectedWin) && faMae7Alt.includes(expectedWin)
    : faMae3Alt.includes("verifying 00Z mornings") && !faStaleText;
  const kpiCards = document.querySelectorAll("#kpis .card.kpi");
  const card4Alt = kpiCards[3]?.querySelector(".alt")?.textContent || "";
  const dupDate = /·\s*\w{3} \w{3} \d+.*\(\w{3} \w{3} \d+,/.test(card4Alt);
  return {
    refreshOk,
    pvGrib2: pvG,
    pvRefresh: pvR,
    webgl: !!gl,
    autoCheckbox: !!autoChk,
    btnLabel: btn?.textContent || "",
    statusHasRefreshGFS: /Refresh GFS now/i.test(status) || /built-in/i.test(status),
    mapHourCount: daily.length,
    mapHours: daily,
    shiftRealCount: realShift.length,
    faHasNov30: /Nov 30/.test(faSectionText),
    faStaleText,
    faMae3Alt,
    faMae7Alt,
    expectedWinLabel: expectedWin,
    faSubtitlesLive,
    card4Alt,
    card4Dup: dupDate,
  };
});

await dPage.evaluate(() => window.scrollTo(0, 0));
await dPage.screenshot({ path: join(artifacts, "desktop-v190-header-fixed.png") });
await dPage.evaluate(() => document.getElementById("forecastAccuracy")?.scrollIntoView({ block: "start" }));
await dPage.waitForTimeout(800);
await dPage.screenshot({ path: join(artifacts, "desktop-v190-accuracy-fixed.png") });
await mkdir("/opt/cursor/artifacts", { recursive: true });
await dPage.screenshot({ path: "/opt/cursor/artifacts/desktop-v190-accuracy-fixed2.png" });
await dCtx.close();

const iCtx = await browser.newContext({
  viewport: { width: 390, height: 844 },
  hasTouch: true,
  userAgent: devices["iPhone 12"].userAgent,
});
const iPage = await iCtx.newPage();
const iMon = await monitorPage(iPage);
const iResp = await iPage.goto(url, { waitUntil: "networkidle", timeout: 180000 });
await iPage.waitForTimeout(6000);
await iPage.locator("#windChart").scrollIntoViewIfNeeded();
await iPage.waitForTimeout(400);
const windBox = await iPage.locator("#windChart").boundingBox();
if (windBox) {
  await iPage.touchscreen.tap(
    windBox.x + windBox.width * 0.55,
    windBox.y + windBox.height * 0.35,
  );
}
await iPage.waitForTimeout(350);
const chartTipScrollDismiss = await iPage.evaluate(async () => {
  const tipOpen = (t) =>
    t && (t.style.opacity === "1" || getComputedStyle(t).opacity === "1");
  let tip = document.querySelector(".pv-chart-tip");
  if (!tipOpen(tip)) {
    const canvas = document.getElementById("windChart");
    const chart = window.Chart && canvas && Chart.getChart(canvas);
    if (!chart) return null;
    const ds = chart.data.datasets.findIndex((d) => d.pvKind === "forecast");
    const di = ds >= 0 ? ds : 3;
    const idx = Math.min(10, Math.max(0, (chart.data.labels?.length || 1) - 1));
    const rect = canvas.getBoundingClientRect();
    chart.setActiveElements([{ datasetIndex: di, index: idx }]);
    if (chart.tooltip?.setActiveElements) {
      chart.tooltip.setActiveElements([{ datasetIndex: di, index: idx }], {
        x: rect.width * 0.55,
        y: rect.height * 0.35,
      });
    }
    chart.update("none");
    tip = document.querySelector(".pv-chart-tip");
  }
  if (!tipOpen(tip)) return false;
  window.scrollBy(0, 500);
  await new Promise((r) => setTimeout(r, 250));
  return tip.style.opacity === "0";
});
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
const scaleExempt = await iPage.evaluate(async () => {
  const scale = document.querySelector(".pv-scale");
  const hv = document.querySelector(".pv186-hover");
  if (!scale || !hv) return null;
  hv.textContent = "Should stay";
  hv.hidden = false;
  scale.dispatchEvent(new TouchEvent("touchmove", { bubbles: true, cancelable: true }));
  await new Promise((r) => setTimeout(r, 100));
  return hv.textContent.trim() === "Should stay";
});
await iCtx.close();
await browser.close();
server.close();

const summary = {
  desktop: {
    http: dResp?.status(),
    errors: dMon.pageErrors,
    auto105mb: dMon.bigNoaa,
    ...desktopChecks,
  },
  iphone: {
    http: iResp?.status(),
    chartTipScrollDismiss,
    tooltipDismiss,
    scaleExempt,
    errors: iMon.pageErrors,
  },
};

console.log(JSON.stringify(summary, null, 2));

const ok =
  summary.desktop.http === 200 &&
  summary.desktop.refreshOk &&
  summary.desktop.webgl &&
  !summary.desktop.errors.length &&
  !summary.desktop.auto105mb.length &&
  !summary.desktop.autoCheckbox &&
  summary.desktop.btnLabel === "Refresh GFS now" &&
  summary.desktop.mapHourCount === 11 &&
  summary.desktop.shiftRealCount > 4 &&
  !summary.desktop.faHasNov30 &&
  !summary.desktop.faStaleText &&
  summary.desktop.faSubtitlesLive === true &&
  !summary.desktop.card4Dup &&
  summary.iphone.http === 200 &&
  summary.iphone.chartTipScrollDismiss === true &&
  summary.iphone.tooltipDismiss === true &&
  summary.iphone.scaleExempt === true;

process.exit(ok ? 0 : 1);
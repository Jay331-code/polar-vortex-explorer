// Verify v1.13.0 focus mode across desktop, iPad landscape, iPad portrait, and phone.
// Usage: node scripts/verify_focus_mode.mjs
async function loadChromium() {
  const candidates = ['playwright', '/usr/local/lib/pnpm/5/.pnpm/playwright@1.63.0-alpha-2026-08-31/node_modules/playwright/index.mjs'];
  for (const c of candidates) {
    try { return (await import(c)).chromium; } catch (_) {}
  }
  throw new Error('playwright not found');
}
const chromium = await loadChromium();
import { createServer } from 'http';
import { readFile, mkdir } from 'fs/promises';
import { join, dirname, extname } from 'path';
import { fileURLToPath } from 'url';
import { existsSync } from 'fs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const shots = join(root, 'verify-shots');
await mkdir(shots, { recursive: true });

const server = createServer(async (req, res) => {
  const url = new URL(req.url || '/', 'http://127.0.0.1');
  let p = decodeURIComponent(url.pathname);
  if (p === '/') p = '/index.html';
  try {
    const body = await readFile(join(root, p));
    const ct = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.json': 'application/json' }[extname(p)] || 'application/octet-stream';
    res.writeHead(200, { 'Content-Type': ct });
    res.end(body);
  } catch { res.writeHead(404); res.end('Not found'); }
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const base = 'http://127.0.0.1:' + server.address().port + '/index.html';

const chromePath = ['/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser'].find((p) => existsSync(p));
const browser = await chromium.launch(chromePath ? { headless: true, executablePath: chromePath } : { headless: true });

const viewports = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'ipad-landscape', width: 1024, height: 768 },
  { name: 'ipad-portrait', width: 768, height: 1024 },
  { name: 'phone', width: 390, height: 844 },
];

let pass = 0, fail = 0;
const failures = [];
function check(cond, msg) {
  if (cond) pass++;
  else { fail++; failures.push(msg); console.log('  FAIL ' + msg); }
}

const results = {};

async function overflow(page) {
  return page.evaluate(() => ({
    doc: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    body: document.body.scrollWidth - document.body.clientWidth,
    overlay: (() => { const o = document.getElementById('pvFocusOverlay'); return o && !o.hidden ? o.scrollWidth - o.clientWidth : 0; })(),
    fbody: (() => { const b = document.getElementById('pvFocusBody'); return b && b.offsetParent !== null ? b.scrollWidth - b.clientWidth : 0; })(),
  }));
}

async function canvasBox(page, sel) {
  return page.evaluate((s) => {
    const el = document.querySelector(s);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    let blank = null;
    if (el.tagName === 'CANVAS') {
      try {
        const c = el.getContext('2d');
        if (c) {
          const d = c.getImageData(0, 0, el.width, el.height).data;
          let nz = 0;
          for (let i = 3; i < d.length; i += 4 * 97) if (d[i] !== 0) { nz++; }
          blank = nz === 0;
        } else blank = false; // WebGL canvas: can't read 2d pixels
      } catch (_) { blank = false; }
    }
    return { w: Math.round(r.width), h: Math.round(r.height), blank, inFocus: !!el.closest('#pvFocusBody') };
  }, sel);
}

async function isOpen(page) {
  return page.evaluate(() => { const o = document.getElementById('pvFocusOverlay'); return !!o && !o.hidden; });
}

async function openBy(page, locator) {
  await locator.scrollIntoViewIfNeeded();
  await page.waitForTimeout(150);
  const y = await page.evaluate(() => window.scrollY);
  await locator.click();
  await page.waitForTimeout(800);
  return y;
}

for (const vp of viewports) {
  console.log('\n=== ' + vp.name + ' ' + vp.width + 'x' + vp.height + ' ===');
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, hasTouch: vp.name !== 'desktop', deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const consoleErrors = [], pageErrors = [];
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', (e) => pageErrors.push(String(e && e.message || e)));
  await page.goto(base, { waitUntil: 'load' });
  await page.waitForTimeout(4500);

  const R = results[vp.name] = { cards: {}, visuals: {} };
  check((await page.title()).includes('v1.13.0'), vp.name + ': title shows v1.13.0');

  if (vp.name === 'desktop') await page.screenshot({ path: join(shots, 'desktop-normal.png') });

  const ov0 = await overflow(page);
  check(ov0.doc <= 0 && ov0.body <= 0, vp.name + ': normal view horizontal overflow ' + JSON.stringify(ov0));

  // Buttons exist and are >= 32px, visible ones don't overlap their card label text
  const btns = await page.evaluate(() => [...document.querySelectorAll('.pv-focus-btn')].map((b) => {
    const r = b.getBoundingClientRect();
    const host = b.parentElement;
    const lab = host.querySelector(':scope > .label, :scope > .lbl');
    let overlapLabel = false;
    if (lab && r.width) {
      const lr = lab.getBoundingClientRect();
      overlapLabel = !(r.left >= lr.right || r.right <= lr.left || r.top >= lr.bottom || r.bottom <= lr.top);
    }
    return { key: b.dataset.focusKey, label: b.getAttribute('aria-label'), title: b.getAttribute('title'), w: Math.round(r.width), h: Math.round(r.height), visible: r.width > 0 && r.height > 0, overlapLabel, svg: !!b.querySelector('svg') };
  }));
  const heroN = await page.locator('#kpis .kpi > .pv-focus-btn').count();
  const faN = await page.locator('.fa-kpis .kpi > .pv-focus-btn').count();
  const gasN = await page.locator('#gasTotal .gas-chip > .pv-focus-btn').count();
  R.cards = { hero: heroN, forecastAccuracy: faN, hddSummary: gasN };
  check(heroN === 4, vp.name + ': 4 hero KPI expand buttons (got ' + heroN + ')');
  check(faN === 3, vp.name + ': 3 forecast accuracy expand buttons (got ' + faN + ')');
  check(gasN >= 1, vp.name + ': HDD summary expand button (got ' + gasN + ')');
  const visualKeys = ['globe', 'windLive', 'windHist', 'hist3d', 'gefsPlumeChart', 'fluxChart', 'sswTrendChart', 'gasHddChart', 'gasCityChart', 'faErrorChart', 'faVsChart', 'vertical'];
  for (const k of visualKeys) check(btns.some((b) => b.key === k), vp.name + ': expand button for ' + k);
  for (const b of btns) {
    check(b.svg && /^Expand /.test(b.label || '') && b.title === 'Expand to full screen', vp.name + ': button attrs ' + b.key);
    if (b.visible) {
      check(b.w >= 32 && b.h >= 32, vp.name + ': button >=32px ' + b.key + ' ' + b.w + 'x' + b.h);
      check(!b.overlapLabel, vp.name + ': button overlaps label ' + b.label);
    }
  }

  // Cards: open each, check enlarged text, close via alternating methods
  const cardLocs = [
    ...Array.from({ length: heroN }, (_, i) => ['hero' + (i + 1), page.locator('#kpis .kpi > .pv-focus-btn').nth(i)]),
    ...Array.from({ length: faN }, (_, i) => ['fa' + (i + 1), page.locator('.fa-kpis .kpi > .pv-focus-btn').nth(i)]),
    ...Array.from({ length: gasN }, (_, i) => ['hdd' + (i + 1), page.locator('#gasTotal .gas-chip > .pv-focus-btn').nth(i)]),
  ];
  const closeMethods = ['x', 'esc', 'backdrop'];
  let ci = 0;
  for (const [name, loc] of cardLocs) {
    const srcSize = await loc.evaluate((b) => { const v = b.parentElement.querySelector('.value, .gas-big'); return v ? parseFloat(getComputedStyle(v).fontSize) : 0; });
    const y = await openBy(page, loc);
    const info = await page.evaluate(() => {
      const c = document.querySelector('#pvFocusBody .pv-focus-card');
      if (!c) return null;
      const v = c.querySelector('.value, .gas-big');
      return { text: c.innerText.replace(/\s+/g, ' ').trim(), font: v ? parseFloat(getComputedStyle(v).fontSize) : 0, title: document.getElementById('pvFocusTitle').textContent, locked: document.body.classList.contains('pv-focus-lock') };
    });
    check(await isOpen(page), vp.name + ': ' + name + ' opens');
    check(info && info.text.length > 0 && info.font > srcSize, vp.name + ': ' + name + ' enlarged non-empty card (' + (info && info.font) + 'px vs ' + srcSize + 'px)');
    check(info && info.locked, vp.name + ': ' + name + ' locks background scroll');
    const ov = await overflow(page);
    check(ov.doc <= 0 && ov.overlay <= 0 && ov.fbody <= 0, vp.name + ': ' + name + ' focus overflow ' + JSON.stringify(ov));
    if (vp.name === 'desktop' && name === 'hero1') await page.screenshot({ path: join(shots, 'desktop-focus-kpi.png') });
    const m = closeMethods[ci++ % 3];
    if (m === 'x') await page.click('#pvFocusClose');
    else if (m === 'esc') await page.keyboard.press('Escape');
    else await page.mouse.click(3, Math.round(vp.height / 2));
    await page.waitForTimeout(500);
    const yAfter = await page.evaluate(() => window.scrollY);
    check(!(await isOpen(page)), vp.name + ': ' + name + ' closes via ' + m);
    check(Math.abs(yAfter - y) <= 1, vp.name + ': ' + name + ' scroll restored (' + y + ' -> ' + yAfter + ') via ' + m);
    R.cards[name] = { fontBefore: srcSize, fontFocus: info && info.font, close: m };
  }

  // Visuals
  const visuals = [
    ['globe', '.pv-focus-btn[data-focus-key="globe"]', '#globeHolderA'],
    ['windLive', '.pv-focus-btn[data-focus-key="windLive"]', '#windChart'],
    ['gefsPlumeChart', '.pv-focus-btn[data-focus-key="gefsPlumeChart"]', '#gefsPlumeChart'],
    ['fluxChart', '.pv-focus-btn[data-focus-key="fluxChart"]', '#fluxChart'],
    ['sswTrendChart', '.pv-focus-btn[data-focus-key="sswTrendChart"]', '#sswTrendChart'],
    ['gasHddChart', '.pv-focus-btn[data-focus-key="gasHddChart"]', '#gasHddChart'],
    ['gasCityChart', '.pv-focus-btn[data-focus-key="gasCityChart"]', '#gasCityChart'],
    ['faErrorChart', '.pv-focus-btn[data-focus-key="faErrorChart"]', '#faErrorChart'],
    ['faVsChart', '.pv-focus-btn[data-focus-key="faVsChart"]', '#faVsChart'],
    ['vertical', '.pv-focus-btn[data-focus-key="vertical"]', '#vvCanvas'],
  ];
  for (const [name, bsel, csel] of visuals) {
    const loc = page.locator(bsel);
    const before = await canvasBox(page, csel);
    const y = await openBy(page, loc);
    const during = await canvasBox(page, csel);
    const open = await isOpen(page);
    const ov = await overflow(page);
    check(open && during && during.inFocus, vp.name + ': ' + name + ' opens in focus view');
    const grew = during && before && during.w > 0 && during.h > 0 && (during.w > before.w + 2 || during.h > before.h + 2) && during.w >= before.w - 2 && during.h >= before.h - 2;
    check(grew, vp.name + ': ' + name + ' grows in focus (' + JSON.stringify(before) + ' -> ' + JSON.stringify(during) + ')');
    check(during && during.blank !== true, vp.name + ': ' + name + ' not blank in focus');
    check(ov.doc <= 0 && ov.overlay <= 0 && ov.fbody <= 0, vp.name + ': ' + name + ' focus overflow ' + JSON.stringify(ov));
    if (vp.name === 'desktop' && name === 'windLive') await page.screenshot({ path: join(shots, 'desktop-focus-chart.png') });
    if (vp.name === 'desktop' && name === 'globe') await page.screenshot({ path: join(shots, 'desktop-focus-globe.png') });
    if (vp.name === 'ipad-landscape' && name === 'windLive') await page.screenshot({ path: join(shots, 'ipad-landscape-focus-chart.png') });
    const m = closeMethods[ci++ % 3];
    if (m === 'x') await page.click('#pvFocusClose');
    else if (m === 'esc') await page.keyboard.press('Escape');
    else await page.mouse.click(3, Math.round(vp.height / 2));
    await page.waitForTimeout(700);
    const after = await canvasBox(page, csel);
    const yAfter = await page.evaluate(() => window.scrollY);
    check(!(await isOpen(page)), vp.name + ': ' + name + ' closes via ' + m);
    check(after && !after.inFocus && Math.abs(after.w - before.w) <= 2 && Math.abs(after.h - before.h) <= 2, vp.name + ': ' + name + ' restored size ' + JSON.stringify(before) + ' -> ' + JSON.stringify(after));
    check(after && after.blank !== true, vp.name + ': ' + name + ' not blank after close');
    check(Math.abs(yAfter - y) <= 1, vp.name + ': ' + name + ' scroll restored (' + y + ' -> ' + yAfter + ')');
    R.visuals[name] = { before: before && [before.w, before.h], focus: during && [during.w, during.h], after: after && [after.w, after.h], close: m };
  }

  // Historical mode: wind historical chart + historical vortex globe
  await page.click('#btnWindHist');
  await page.waitForTimeout(1500);
  check(await page.locator('.pv-focus-btn[data-focus-key="windLive"]').isHidden(), vp.name + ': live wind expand button hidden in Historical mode');
  for (const [name, bsel, csel] of [
    ['windHist', '.pv-focus-btn[data-focus-key="windHist"]', '#windHistChart'],
    ['hist3d', '.pv-focus-btn[data-focus-key="hist3d"]', '#hist3dCanvas'],
  ]) {
    const loc = page.locator(bsel);
    check(await loc.isVisible(), vp.name + ': ' + name + ' expand button visible in Historical mode');
    const before = await canvasBox(page, csel);
    const y = await openBy(page, loc);
    const during = await canvasBox(page, csel);
    const ov = await overflow(page);
    check((await isOpen(page)) && during && during.inFocus, vp.name + ': ' + name + ' opens in focus view');
    const grew = during && before && during.w > 0 && during.h > 0 && (during.w > before.w + 2 || during.h > before.h + 2) && during.w >= before.w - 2 && during.h >= before.h - 2;
    check(grew, vp.name + ': ' + name + ' grows in focus (' + JSON.stringify(before) + ' -> ' + JSON.stringify(during) + ')');
    check(ov.doc <= 0 && ov.overlay <= 0 && ov.fbody <= 0, vp.name + ': ' + name + ' focus overflow ' + JSON.stringify(ov));
    await page.keyboard.press('Escape');
    await page.waitForTimeout(800);
    const after = await canvasBox(page, csel);
    const yAfter = await page.evaluate(() => window.scrollY);
    check(!(await isOpen(page)), vp.name + ': ' + name + ' closes via esc');
    check(after && !after.inFocus && Math.abs(after.w - before.w) <= 2 && Math.abs(after.h - before.h) <= 2, vp.name + ': ' + name + ' restored size ' + JSON.stringify(before) + ' -> ' + JSON.stringify(after));
    check(Math.abs(yAfter - y) <= 1, vp.name + ': ' + name + ' scroll restored (' + y + ' -> ' + yAfter + ')');
    R.visuals[name] = { before: before && [before.w, before.h], focus: during && [during.w, during.h], after: after && [after.w, after.h], close: 'esc' };
  }
  // Return to live and confirm buttons re-wire after KPI re-render (unit toggle)
  await page.click('#btnWindLive');
  await page.waitForTimeout(800);
  await page.click('#btnUnitMs');
  await page.waitForTimeout(800);
  const heroAfter = await page.locator('#kpis .kpi > .pv-focus-btn').count();
  check(heroAfter === 4, vp.name + ': hero KPI buttons survive unit toggle re-render (got ' + heroAfter + ')');
  await page.click('#btnUnitMph');
  await page.waitForTimeout(500);

  check(consoleErrors.length === 0, vp.name + ': console errors ' + JSON.stringify(consoleErrors));
  check(pageErrors.length === 0, vp.name + ': page errors ' + JSON.stringify(pageErrors));
  R.consoleErrors = consoleErrors;
  R.pageErrors = pageErrors;
  await ctx.close();
}

await browser.close();
server.close();
console.log('\nRESULTS ' + JSON.stringify(results, null, 1));
console.log('\nSUMMARY ' + pass + '/' + (pass + fail) + ' checks passed, ' + fail + ' failed');
if (failures.length) console.log(failures.join('\n'));
process.exit(fail ? 1 : 0);

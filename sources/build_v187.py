# Polar Vortex Explorer v1.8.7 build script (patches v1.8.6)
# Jay-approved scope, Dec 16, 2026: (1) automatic refresh on open, saved between sessions, one run date page-wide;
# (2) better zoom; (3) vortex shape by the Seviour, Mitchell and Gray (2013) method with day counts;
# (4) Option A: newest built-in map run per model only; (5) Option D: next-frame preload; (6) globe paused off-screen;
# (7) "Data as of" banner. Files used: pv186.js (embedded copy to replace), pv187.js, early187.js, wiring187.js.
import sys, os, re, json, zlib, base64, struct
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else "Polar Vortex Explorer v1.8.6 2026-12-15.html"
OUT = sys.argv[2] if len(sys.argv) > 2 else "Polar Vortex Explorer v1.8.7 2026-12-16.html"
s = open(SRC, encoding="utf-8").read()
log = []
def rd(n): return open(os.path.join(HERE, n), encoding="utf-8").read()
def rep(tag, old, new, count=1):
    global s
    n = s.count(old)
    if n != count:
        raise SystemExit("[%s] expected %d match(es), found %d: %r" % (tag, count, n, old[:90]))
    s = s.replace(old, new); log.append("%s: %d replaced" % (tag, n))

# ---------- versions ----------
rep("ver-title", "<title>Polar Vortex Explorer v1.8.6</title>", "<title>Polar Vortex Explorer v1.8.7</title>")
rep("ver-kicker", '<div class="kicker">Polar Vortex Explorer · v1.8.6</div>', '<div class="kicker">Polar Vortex Explorer · v1.8.7</div>')
rep("ver-globe", "/* Polar Vortex Explorer v1.8.6 globe", "/* Polar Vortex Explorer v1.8.7 globe")

# ---------- (1) early script: saved data from this browser ----------
a = s.find("<script>\n// v1.5: if Refresh stored live GFS data for this browser tab"); b = s.find("</script>", a)
if a < 0 or s.count("// v1.5: if Refresh stored live GFS data for this browser tab") != 1: raise SystemExit("[early] marker")
s = s[:a] + "<script>" + rd("early187.js") + s[b:]; log.append("early: replaced")
rep("boot-maps",
    """      if (window.__PV_LIVE_MAPS) {
        try {
          let lb = b64ToBytes(window.__PV_LIVE_MAPS.b64);
          if (window.__PV_LIVE_MAPS.z) lb = await inflateDeflate(lb);
          parseMapRecords(lb, new DataView(lb.buffer), 0, window.__PV_LIVE_MAPS.n, true);
          uiCycle = newestCycle("gfs");
        } catch (e) { console.warn("Live map slices ignored: " + e.message); }
      }""",
    """      if (window.__PV_LIVE_MAPS) {
        try {
          let lb;
          if (window.__PV_LIVE_MAPS.idb) {   // v1.8.7: saved maps live in IndexedDB
            const rec = window.PV187DB ? await PV187DB.get() : null;
            if (!rec || rec.init_utc !== window.__PV_LIVE_MAPS.init_utc || !rec.bytes) throw new Error("saved maps not found");
            lb = new Uint8Array(rec.bytes);
            if (rec.z) lb = await inflateDeflate(lb);
          } else {
            lb = b64ToBytes(window.__PV_LIVE_MAPS.b64);
            if (window.__PV_LIVE_MAPS.z) lb = await inflateDeflate(lb);
          }
          parseMapRecords(lb, new DataView(lb.buffer), 0, window.__PV_LIVE_MAPS.n, true);
          uiCycle = newestCycle("gfs");
        } catch (e) {
          console.warn("Live map slices ignored: " + e.message);
          // v1.8.7: put back the built-in run label so the maps never claim a run they do not show
          const B = window.__PV_MAPRUN_BAKED;
          if (B && PV.map_runs && PV.map_runs.gfs) { if (B.rec) PV.map_runs.gfs[B.cycle] = B.rec; else delete PV.map_runs.gfs[B.cycle]; }
          uiCycle = newestCycle("gfs"); window.__PV_LIVE_MAPS_FAIL = e.message;
        }
      }""")
rep("gas-reader", 'var live = null; try { live = JSON.parse(sessionStorage.getItem("pv15-live") || "null"); } catch (e) {}',
    "var live = window.__PV_STORE || null;   // v1.8.7: the saved data chosen before the page drew")
rep("run-newer",
    "    const cy = await findCycle(ctx, now, cfg.cycle);\n    const init = new Date(Date.UTC(+cy.date.slice(0, 4), +cy.date.slice(4, 6) - 1, +cy.date.slice(6, 8), +cy.cycle));\n",
    "    const cy = await findCycle(ctx, now, cfg.cycle);\n    const init = new Date(Date.UTC(+cy.date.slice(0, 4), +cy.date.slice(4, 6) - 1, +cy.date.slice(6, 8), +cy.cycle));\n"
    "    if (cfg.newerThan && init.getTime() <= Date.parse(cfg.newerThan)) { const e = new Error(\"no newer GFS run yet\"); e.noNewer = true; throw e; }   // v1.8.7 auto check\n")
a = s.find("// ---- v1.5 refresh button wiring ----\n"); b = s.find("</script>", a)
if a < 0 or s.count("// ---- v1.5 refresh button wiring ----\n") != 1: raise SystemExit("[wiring] marker")
s = s[:a] + rd("wiring187.js") + "\n" + s[b:]; log.append("wiring: replaced")

# ---------- (2) zoom and (6) off-screen, in the globe bundle ----------
rep("zoom-wheel",
    'function q_(i){if(T.mode!=="globe")return;let t=Lt.zoomTarget,e=Math.max(1,Math.min(2.5,t*Math.exp(-i.deltaY*(i.ctrlKey?.01:.0015))));Math.abs(e-t)<1e-4||(i.preventDefault(),_c(e,!1))}',
    'function q_(i){if(T.mode!=="globe")return;i.preventDefault();let t=Lt.zoomTarget,d=i.deltaY*(i.deltaMode===1?16:i.deltaMode===2?400:1),e=Math.max(1,Math.min(2.5,t*Math.exp(-d*(i.ctrlKey?.01:.0015))));Math.abs(e-t)<1e-4||(window.PV187&&PV187.zoomToward&&PV187.zoomToward(i,t,e),_c(e,!1))}')
rep("hook-expose", "window.PVGX={T:T,en:function(){en()},",
    "window.PVGX={T:T,Lt:Lt,pt:function(e,i){return H_(e,i)},wheel:function(e){q_(e)},zoomTo:function(z){_c(z,!1)},en:function(){en()},")
rep("offscreen-spin", 'function fc(){return T.mode==="globe"&&T.spinUser&&!Ri()&&performance.now()>=T.idleUntil&&!T.dragging&&!T.inertia}',
    'function fc(){return T.mode==="globe"&&T.spinUser&&!Ri()&&performance.now()>=T.idleUntil&&!T.dragging&&!T.inertia&&!T.offscreen}')
rep("offscreen-draw", "window.PV185&&PV185.tick(i,t)&&(e=!0),_s(),", "window.PV185&&PV185.tick(i,t)&&(e=!0),T.offscreen&&!T.dragging||_s(),")
rep("css-scroll", ".globe-tools #btnSaveImg.is-done { color: var(--accent); }",
    ".globe-tools #btnSaveImg.is-done { color: var(--accent); }\n"
    "/* v1.8.7: the page does not scroll or zoom while the pointer is over the globe area */\n"
    "#mapStage { overscroll-behavior: contain; }\n"
    ".globe-tools button:disabled { opacity: 0.4; cursor: default; }\n"
    "/* v1.8.7: Data as of banner, Update automatically switch, Not updated tags */\n"
    "#pvAsOf .pv187-old { color: #F3B267; }\n"
    "#pvAsOf .pv187-x { display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 0; flex-basis: 100%; }\n"
    "#pvAsOf .pv187-chip { font: 500 12px/1.4 \"Roboto Mono\", ui-monospace, monospace; color: #F3B267; border: 1px solid rgba(243,178,103,0.45); border-radius: 999px; padding: 2px 10px; }\n"
    ".pv187-auto { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--muted); cursor: pointer; }\n"
    ".pv187-auto input { accent-color: var(--accent); }\n"
    ".pv187-nu { color: #F3B267; font-weight: 600; }\n"
    ".pv187-soon { color: var(--muted); }\n"
    "#btnApply187 { margin-left: 6px; }")

# ---------- feature script ----------
old_js, new_js = rd("pv186.js"), rd("pv187.js")
if "</script" in new_js: raise SystemExit("pv187.js must not contain </script")
rep("js", "<script>\n" + old_js + "\n</script>", "<script>\n" + new_js + "\n</script>")

# ---------- (4) Option A: newest built-in map run per model ----------
i = s.find('<script id="pv-maps" type="text/plain">'); j = s.index(">", i) + 1; e = s.index("</script>", j)
raw = zlib.decompress(base64.b64decode(s[j:e]))
NY1, NX1, NY, NX, NY4, NX4 = 181, 360, 91, 180, 46, 90
RS = 49 + NY1 * NX1 + NY * NX * 2 + NY4 * NX4 * 2
assert raw[:4] == b"PV14" and raw[4] == 3
n = struct.unpack_from("<H", raw, 5)[0]; off = 7; recs = []
for k in range(n):
    recs.append((raw[off], raw[off + 1], raw[off:off + RS])); off += RS
assert off == len(raw)
pj = s.find('<script id="pv-data" type="application/json">'); pjs = s.index(">", pj) + 1; pje = s.index("</script>", pjs)
pvtxt = s[pjs:pje]; k0 = pvtxt.index('"map_runs":') + len('"map_runs":')
runs, k1 = json.JSONDecoder().raw_decode(pvtxt, k0)
MODELS = ["gfs", "ifs", "aifs"]; keep_cyc = {}
for m, r in runs.items():
    newest = max(r, key=lambda c: r[c]["init_utc"]); keep_cyc[m] = int(newest)
    runs[m] = {newest: r[newest]}
kept = [b for (m, c, b) in recs if keep_cyc.get(MODELS[m]) == c]
newraw = raw[:5] + struct.pack("<H", len(kept)) + b"".join(kept)
nb64 = base64.b64encode(zlib.compress(newraw, 9)).decode("ascii")
s = s[:j] + nb64 + s[e:]
log.append("optionA: maps %d -> %d slices (%s), map text %.2f -> %.2f MB" % (n, len(kept), keep_cyc, (e - j) / 1e6, len(nb64) / 1e6))
pj = s.find('<script id="pv-data" type="application/json">'); pjs = s.index(">", pj) + 1; pje = s.index("</script>", pjs)
pvtxt = s[pjs:pje]; k0 = pvtxt.index('"map_runs":') + len('"map_runs":'); _, k1 = json.JSONDecoder().raw_decode(pvtxt, k0)
s = s[:pjs] + pvtxt[:k0] + json.dumps(runs, separators=(",", ":")) + pvtxt[k1:] + s[pje:]
json.loads(s[pjs:s.index("</script>", pjs)])   # still valid JSON
log.append("optionA: map_runs now %s" % json.dumps(runs)[:160])

open(OUT, "w", encoding="utf-8").write(s)
print("\n".join(log)); print("wrote", OUT, len(s.encode("utf-8")), "bytes")

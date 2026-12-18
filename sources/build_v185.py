# Polar Vortex Explorer v1.8.5 build script (patches v1.8.4) - reconstructed Dec 16, 2026 from the Dec 15 build.
# Jay-approved scope, Dec 15, 2026: Item 18 Option B, V1 temperature colors, V2 isotherms, V3 vortex edge,
# V4 smoother rendering, V5 sharper coastlines and edge glow, wind flow, version labels.
import sys, os
SRC = sys.argv[1] if len(sys.argv) > 1 else "Polar Vortex Explorer v1.8.4 2026-12-15.html"
OUT = sys.argv[2] if len(sys.argv) > 2 else "Polar Vortex Explorer v1.8.5 2026-12-15.html"
JS = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "pv185.js")
s = open(SRC, encoding="utf-8").read()
log = []
def rep(tag, old, new, count=1):
    global s
    n = s.count(old)
    if n != count:
        raise SystemExit("[%s] expected %d match(es), found %d: %r" % (tag, count, n, old[:90]))
    s = s.replace(old, new); log.append("%s: %d replaced" % (tag, n))
SMOOTH_OFF = r"/[?&]smooth=0\b/.test(location.search)"
rep("ver-title", "<title>Polar Vortex Explorer v1.8.4</title>", "<title>Polar Vortex Explorer v1.8.5</title>")
rep("ver-kicker", '<div class="kicker">Polar Vortex Explorer · v1.8.4</div>', '<div class="kicker">Polar Vortex Explorer · v1.8.5</div>')
rep("ver-globe", "/* Polar Vortex Explorer v1.8.3 globe", "/* Polar Vortex Explorer v1.8.5 globe")
rep("I18-drop", "  if (!live || !live.series || !live.series.length) return;\n",
    "  if (!live || !live.series || !live.series.length) return;\n"
    "  // v1.8.5 item 18 (Option B): a session saved before v1.8.5 without a complete heat-flux record is cleared,\n"
    "  // so every card shows one run (the built-in data) until Refresh runs again.\n"
    "  var fluxOk = !!(live.flux && Array.isArray(live.flux.series) && live.flux.series.length && live.flux.cycle && live.flux.cycle.init_iso_utc);\n"
    "  if (!live.ver && !fluxOk) {\n"
    "    try { sessionStorage.removeItem(\"pv15-live\"); } catch (e) {}\n"
    "    window.__PV_LIVE_OLD = \"Saved Refresh data came from an older version and was cleared. Click Refresh for the latest run.\";\n"
    "    return;\n"
    "  }\n")
rep("I18-status", '} else if (window.__PV_LIVE_ERROR) { st.textContent = window.__PV_LIVE_ERROR; st.classList.add("err"); }',
    '} else if (window.__PV_LIVE_ERROR) { st.textContent = window.__PV_LIVE_ERROR; st.classList.add("err"); }\n'
    '  else if (window.__PV_LIVE_OLD) { st.textContent = window.__PV_LIVE_OLD; }   // v1.8.5 item 18')
rep("I18-ver", "var store = { date: out.date,", 'var store = { ver: "1.8.5", date: out.date,')
rep("hook-expose", "ready:!1};function qt(i){",
    "ready:!1};window.PVGX={T:T,en:function(){en()},zoom:function(){return Lt.zoom},three:function(){return{Geo:Ne,Attr:oe,LS:ks,LBM:ts}}};function qt(i){")
rep("hook-tick", "T.globes.forEach(n=>{n&&(n.fadeMs=T.playing?600:250,n.step(i),n.fading()&&(e=!0))}),_s(),",
    "T.globes.forEach(n=>{n&&(n.fadeMs=T.playing?600:250,n.step(i),n.fading()&&(e=!0))}),window.PV185&&PV185.tick(i,t)&&(e=!0),_s(),")
rep("hook-render", "(i.render(),R_(t))", "(i.render(),R_(t),window.PV185&&PV185.afterRender(t,i))")
rep("hook-slot", "function Xu(i){let t=T.globes[i],e=T.slots[i];if(!t)return;",
    "function Xu(i){let t=T.globes[i],e=T.slots[i];if(!t)return;window.PV185&&PV185.slotChanged(i);")
rep("V4-uniform", '"uniform float mixT; uniform float rhoMax; uniform float ovR; uniform vec3 baseColor; uniform vec3 lightDir;",',
    '"uniform float mixT; uniform float rhoMax; uniform float ovR; uniform vec3 baseColor; uniform vec3 lightDir; uniform float smoothOn;",')
rep("V4-funcs", '"vec3 dataColor(sampler2D f,',
    '"float crTap(sampler2D f, vec3 geo, float gx, float gy) { return texture2D(f, vec2((gx + 0.5) / geo.x, (clamp(gy, 0.0, geo.y - 1.0) + 0.5) / geo.y)).r; }",'
    '"vec4 crW(float t) { float t2 = t * t; float t3 = t2 * t; return vec4(-0.5 * t3 + t2 - 0.5 * t, 1.5 * t3 - 2.5 * t2 + 1.0, -1.5 * t3 + 2.0 * t2 + 0.5 * t, 0.5 * t3 - 0.5 * t2); }",'
    '"float crRow(sampler2D f, vec3 geo, float x0, float gy, vec4 w) { return w.x * crTap(f, geo, x0 - 1.0, gy) + w.y * crTap(f, geo, x0, gy) + w.z * crTap(f, geo, x0 + 1.0, gy) + w.w * crTap(f, geo, x0 + 2.0, gy); }",'
    '"float fieldCR(sampler2D f, vec3 geo, float lat, float lon) {",'
    '"  float x = lon / geo.z; float y = (90.0 - lat) / geo.z; float x0 = floor(x); float y0 = floor(y);",'
    '"  vec4 wx = crW(x - x0); vec4 wy = crW(y - y0);",'
    '"  return clamp(wy.x * crRow(f, geo, x0, y0 - 1.0, wx) + wy.y * crRow(f, geo, x0, y0, wx) + wy.z * crRow(f, geo, x0, y0 + 1.0, wx) + wy.w * crRow(f, geo, x0, y0 + 2.0, wx), 0.0, 1.0);",'
    '"}",'
    '"vec3 dataColor(sampler2D f,')
rep("V4-sample", '"  float t = texture2D(f, vec2(u, v)).r;",',
    '"  float t = smoothOn > 0.5 ? fieldCR(f, geo, lat, lon) : texture2D(f, vec2(u, v)).r;",')
rep("V4-uvalue", "mixT:{value:1},", "mixT:{value:1},smoothOn:{value:" + SMOOTH_OFF + "?0:1},")
rep("V4-dpr", "this.renderer.setPixelRatio(Math.min(2,window.devicePixelRatio||1))",
    "this.renderer.setPixelRatio(" + SMOOTH_OFF + "?Math.min(2,window.devicePixelRatio||1):2)")
rep("V5-coast", "this.addSegs(r,1.0015,16777215,.55,.75)", "this.addSegs(r,1.0012,526602,.45,2.4),this.addSegs(r,1.0015,16777215,.85,1.1)")
rep("V5-rim", '"  gl_FragColor = vec4(col * shade, 1.0);",',
    '"  float rim = pow(1.0 - clamp(normalize(vNView).z, 0.0, 1.0), 3.0);",'
    '"  gl_FragColor = vec4(col * shade + vec3(0.37, 0.78, 0.91) * rim * 0.22, 1.0);",')
rep("V5-glow", "    box-shadow: 0 0 24px 0 rgba(94,200,232,0.25); }", "    box-shadow: 0 0 30px 2px rgba(94,200,232,0.32); }   /* v1.8.5 V5 */")
rep("V1-stops",
    "const TMP_STOPS = [\n      { t: 0.00, c: [8, 8, 48] },\n      { t: 0.18, c: [20, 40, 150] },\n      { t: 0.38, c: [20, 160, 220] },\n"
    "      { t: 0.55, c: [180, 235, 255] },\n      { t: 0.70, c: [255, 230, 120] },\n      { t: 0.85, c: [245, 130, 50] },\n      { t: 1.00, c: [200, 30, 60] }\n    ];",
    "// v1.8.5 V1: same fixed range; more distinct hues from t 0.40 to 0.85, where about 80% of the 10 hPa globe falls\n"
    "    const TMP_STOPS = [\n      { t: 0.00, c: [16, 8, 56] },\n      { t: 0.12, c: [38, 30, 150] },\n      { t: 0.24, c: [30, 84, 210] },\n"
    "      { t: 0.34, c: [22, 140, 235] },\n      { t: 0.42, c: [20, 190, 220] },\n      { t: 0.49, c: [40, 200, 160] },\n"
    "      { t: 0.56, c: [110, 205, 90] },\n      { t: 0.63, c: [200, 215, 60] },\n      { t: 0.70, c: [250, 200, 60] },\n"
    "      { t: 0.77, c: [248, 150, 50] },\n      { t: 0.85, c: [230, 90, 50] },\n      { t: 0.93, c: [200, 40, 60] },\n      { t: 1.00, c: [140, 20, 70] }\n    ];")
rep("css", "#btnCities.is-dim { opacity: 0.45; }",
    "#btnCities.is-dim { opacity: 0.45; }\n"
    "/* v1.8.5: overlay buttons dim when they don't apply; isotherm labels */\n"
    ".toggle button.is-dim { opacity: 0.45; }\n"
    ".toggle button.is-dim[aria-pressed=\"true\"] { background: transparent; box-shadow: none; color: var(--muted); }\n"
    ".iso185-labels { position: absolute; left: 0; top: 0; width: 100%; height: 100%; pointer-events: none; overflow: hidden; z-index: 2; }\n"
    ".iso185-lab { position: absolute; left: 0; top: 0; font: 500 10px/1 \"Roboto Mono\", ui-monospace, monospace; color: rgba(238,243,248,0.92);\n"
    "  text-shadow: 0 0 2px #08090a, 0 0 3px #08090a, 0 0 4px #08090a; white-space: nowrap; will-change: transform; }\n"
    ".iso185-lab[hidden] { display: none; }")
js = open(JS, encoding="utf-8").read()
if "</script" in js: raise SystemExit("feature script must not contain </script")
rep("js", "<script>\n  (function () {\n    const errBox", "<script>\n" + js + "\n</script>\n<script>\n  (function () {\n    const errBox")
open(OUT, "w", encoding="utf-8").write(s)
print("\n".join(log)); print("wrote", OUT, len(s.encode("utf-8")), "bytes")

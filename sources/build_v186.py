# Polar Vortex Explorer v1.8.6 build script (patches v1.8.5)
# Jay-approved scope, Dec 15, 2026: F1 edge wind on first load, F2 edge wind under the color scale, static wind arrows
# hidden while the flow runs, vortex shape readout, Save image, color bar hover, version labels.
# Every patch is an exact-text replacement that must match exactly once. pv186.js replaces the embedded pv185.js.
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else "Polar Vortex Explorer v1.8.5 2026-12-15.html"
OUT = sys.argv[2] if len(sys.argv) > 2 else "Polar Vortex Explorer v1.8.6 2026-12-15.html"
s = open(SRC, encoding="utf-8").read()
log = []
def rep(tag, old, new, count=1):
    global s
    n = s.count(old)
    if n != count:
        raise SystemExit("[%s] expected %d match(es), found %d: %r" % (tag, count, n, old[:90]))
    s = s.replace(old, new); log.append("%s: %d replaced" % (tag, n))

# 7. version labels
rep("ver-title", "<title>Polar Vortex Explorer v1.8.5</title>", "<title>Polar Vortex Explorer v1.8.6</title>")
rep("ver-kicker", '<div class="kicker">Polar Vortex Explorer · v1.8.5</div>', '<div class="kicker">Polar Vortex Explorer · v1.8.6</div>')
rep("ver-globe", "/* Polar Vortex Explorer v1.8.5 globe", "/* Polar Vortex Explorer v1.8.6 globe")
rep("ver-store", 'var store = { ver: "1.8.5",', 'var store = { ver: "1.8.6",')

# globe hooks: a fresh frame for Save image, and value formatting that matches the hover tag
rep("hook-expose", "window.PVGX={T:T,en:function(){en()},",
    "window.PVGX={T:T,en:function(){en()},paint:function(){_s()},fmt:function(s,v){return ic.fmt($u(s,v),s.scale.unit)},")

# 3 + 6. shader: arrows switch (ovOn) and color bar highlight (hlT, hlW); ?smooth=0 is unchanged
rep("sh-uni", "uniform float smoothOn;", "uniform float smoothOn; uniform float ovOn; uniform float hlT; uniform float hlW;")
rep("sh-ov", '"    c = mix(c, o.rgb, o.a);",', '"    c = mix(c, o.rgb, o.a * ovOn);",')
rep("sh-hl", '"  return c;",',
    '"  if (hlT >= 0.0) { float hk = 1.0 - smoothstep(hlW, hlW + 0.015, abs(t - hlT)); c = mix(c * 0.22, c, hk); }",'
    '"  return c;",')
rep("sh-val", "smoothOn:{value:/[?&]smooth=0\\b/.test(location.search)?0:1},",
    "smoothOn:{value:/[?&]smooth=0\\b/.test(location.search)?0:1},ovOn:{value:1},hlT:{value:-1},hlW:{value:.025},")

# 3. help text
rep("help-arrows", "Wind speed (with faint speed-weighted flow arrows)",
    "Wind speed (with faint speed-weighted flow arrows when Wind flow is off)")

# CSS
rep("css", ".iso185-lab[hidden] { display: none; }",
    ".iso185-lab[hidden] { display: none; }\n"
    "/* v1.8.6: readout under the color scale, color bar hover, Save image */\n"
    ".pv186-info { margin: 12px 0 0; max-width: 220px; font: 500 12px/1.45 \"Roboto Mono\", ui-monospace, monospace; color: var(--muted); }\n"
    ".pv-scale.is-h .pv186-info { max-width: none; text-align: center; }\n"
    ".pv186-info[hidden], .pv186-hover[hidden] { display: none; }\n"
    ".pv186-hover { color: var(--text); margin: 0 0 8px; }\n"
    ".pv186-blk + .pv186-blk { margin-top: 8px; }\n"
    ".pv186-h { text-transform: uppercase; font-size: 11px; letter-spacing: 0.12em; font-weight: 600; color: var(--muted); font-family: inherit; }\n"
    ".pv186-blk div:not(.pv186-h) { color: var(--text); }\n"
    ".pv186-tag { color: #F3B267; font-weight: 600; }\n"
    ".pv-scale canvas { touch-action: none; cursor: crosshair; }\n"
    ".globe-tools #btnSaveImg.is-done { color: var(--accent); }")

# feature script: replace the embedded v1.8.5 copy
old_js = open(os.path.join(HERE, "pv185.js"), encoding="utf-8").read()
new_js = open(os.path.join(HERE, "pv186.js"), encoding="utf-8").read()
if "</script" in new_js: raise SystemExit("pv186.js must not contain </script")
rep("js", "<script>\n" + old_js + "\n</script>", "<script>\n" + new_js + "\n</script>")

open(OUT, "w", encoding="utf-8").write(s)
print("\n".join(log)); print("wrote", OUT, len(s.encode("utf-8")), "bytes")

#!/usr/bin/env python3
"""Build Polar Vortex Explorer v1.12.0 index.html from data/ + v1.8.7 template."""
from __future__ import annotations

import base64
import json
import re
import struct
import zlib
from pathlib import Path

import sys

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from map_pack import map_runs_meta, pack_maps_blob, trim_blob_option_a

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TEMPLATE = ROOT / "templates" / "index.v187.html"
PATCHES = Path(__file__).resolve().parent / "patches"
DIST = ROOT / "dist"
OUT_INDEX = ROOT / "index.html"
HIST_JSON = ROOT / "sources" / "historical_60n_10hpa_1958-2025.json"
OZONE_JSON = DATA / "current_season_ozonewatch.json"


def load_json(name: str) -> dict:
    p = DATA / name
    if not p.exists():
        raise SystemExit(f"Missing {p} — run scripts/refresh_all.py first")
    return json.loads(p.read_text())


def replace_script_json(html: str, script_id: str, payload: dict) -> str:
    pat = re.compile(
        rf'(<script id="{re.escape(script_id)}" type="application/json">)(.*?)(</script>)',
        re.S,
    )
    m = pat.search(html)
    if not m:
        raise SystemExit(f"script #{script_id} not found")
    blob = json.dumps(payload, separators=(",", ":"))
    blob = blob.replace("</", "<\\/")
    return html[: m.start()] + m.group(1) + blob + m.group(3) + html[m.end() :]


def replace_pv_maps(html: str, b64: str) -> str:
    pat = re.compile(r'(<script id="pv-maps" type="text/plain">)(.*?)(</script>)', re.S)
    m = pat.search(html)
    if not m:
        raise SystemExit("pv-maps not found")
    return html[: m.start()] + m.group(1) + b64 + m.group(3) + html[m.end() :]


def merge_pv_data(pv: dict, gfs: dict, v14: dict, manifest: dict) -> dict:
    pv["title"] = "Polar Vortex Forecast Explorer — v1.12.0"
    for k in ("cycle", "series", "kpis", "fetched_at_ct", "fetched_at_utc", "source"):
        if k in gfs:
            pv[k] = gfs[k]
    pv["source"]["note"] = (
        "Built-in snapshot from NOAA/ECMWF open data via GitHub Actions. "
        "The page does not contact NOAA or ECMWF on open; use Refresh GFS now for a manual live download."
    )
    mr = map_runs_meta(v14)
    pv["map_runs"] = mr
    pv["map_hours"] = v14.get("hours", list(range(0, 241, 24)))
    pv["maps_fetched_at_ct"] = v14.get("fetched_at_ct")
    pv["maps_fetched_at_utc"] = v14.get("fetched_at_utc")
    pv["maps_note"] = v14.get("note")
    pv["data_refresh_utc"] = manifest.get("refreshed_at_utc")
    return pv


def cycle_stamps_from_manifest(manifest: dict, gfs_wind: dict) -> dict:
    ds = manifest.get("datasets", {})
    out: dict = {}
    if gfs_wind.get("cycle"):
        out["gfs"] = gfs_wind["cycle"]
    v14 = ds.get("v14_data.json", {})
    cyc = v14.get("cycles") or {}
    for m in ("ifs", "aifs"):
        keys = cyc.get(m) or []
        if not keys:
            continue
        rk = keys[-1]
        if "T" in rk:
            d, h = rk.split("T")
            h = h.replace("z", "")
        else:
            continue
        out[m] = {
            "date": d,
            "hour_utc": int(h),
            "init_iso_utc": f"{d[:4]}-{d[4:6]}-{d[6:8]}T{h}:00:00Z",
            "label_utc": f"{d[:4]}-{d[4:6]}-{d[6:8]} {h}:00 UTC",
        }
    if "ssw_flux_data.json" in ds and "gefs_cycle" in ds["ssw_flux_data.json"]:
        out["gefs"] = ds["ssw_flux_data.json"]["gefs_cycle"]
    return out


def apply_version_strings(html: str) -> str:
    for old in ("1.8.7", "1.9.0", "1.10.0", "1.11.0"):
        html = html.replace(f"Polar Vortex Explorer v{old}", "Polar Vortex Explorer v1.12.0")
        html = html.replace(f"Polar Vortex Explorer · v{old}", "Polar Vortex Explorer · v1.12.0")
        html = html.replace(f"/* Polar Vortex Explorer v{old} globe", "/* Polar Vortex Explorer v1.12.0 globe")
        html = html.replace(f'ver: "{old}"', 'ver: "1.12.0"')
    return html


def replace_wiring(html: str) -> str:
    start = html.find("// ---- v1.8.7 refresh:")
    if start < 0:
        start = html.find("// ---- v1.9.0 refresh wiring:")
    if start < 0:
        raise SystemExit("refresh wiring block not found (expected // ---- v1.8.7 refresh: or v1.9.0)")
    script_close = html.find("</script>", start)
    if script_close < 0:
        raise SystemExit("refresh wiring script close not found")
    end_iife = html.rfind("})();", start, script_close)
    if end_iife < 0:
        raise SystemExit("refresh wiring IIFE end not found")
    end = end_iife + len("})();")
    wiring = (PATCHES / "wiring190.js").read_text(encoding="utf-8")
    return html[:start] + wiring + html[end:]


PATCH190_JS = r"""// v1.9.0 — dismiss chart detail banners on scroll / outside tap (iPhone fix)
(function () {
  function dismissChartDetail() {
    document.querySelectorAll(".pv-chart-tip").forEach(function (el) {
      el.style.opacity = "0";
    });
    if (window.Chart && Chart.instances) {
      Object.values(Chart.instances).forEach(function (c) {
        try {
          c.setActiveElements([]);
          if (c.tooltip && typeof c.tooltip.setActiveElements === "function") {
            c.tooltip.setActiveElements([], { x: 0, y: 0 });
          }
          c.update("none");
        } catch (_) {}
      });
    }
    document.querySelectorAll(".vv-tooltip, #vvTooltip").forEach(function (el) {
      el.hidden = true;
    });
    document.querySelectorAll(".pv186-hover").forEach(function (el) {
      el.textContent = "";
      el.hidden = true;
    });
    document.querySelectorAll(".pv186-info").forEach(function (box) {
      var hv = box.querySelector(".pv186-hover");
      var vx = box.querySelector(".pv186-vx");
      if (!hv || hv.hidden) box.hidden = true;
      else if (vx && !vx.children.length) box.hidden = !hv.textContent;
    });
    if (window.PV187Scale && typeof PV187Scale.offScale === "function") PV187Scale.offScale();
  }
  function onScrollLike(ev) {
    if (ev.type === "touchmove") {
      var t = ev.target;
      if (t && t.closest && t.closest(".pv-scale")) return;
    }
    dismissChartDetail();
  }
  ["scroll", "touchmove", "wheel"].forEach(function (ev) {
    window.addEventListener(ev, onScrollLike, { passive: true, capture: true });
  });
  document.addEventListener("touchstart", function (e) {
    if (!e.target.closest(".pv-scale") && !e.target.closest("canvas")) dismissChartDetail();
  }, { passive: true, capture: true });
  document.addEventListener("pointerdown", function (e) {
    if (!e.target.closest(".pv-scale") && !e.target.closest("canvas")) dismissChartDetail();
  }, { capture: true });
})();"""


def inject_patch190(html: str) -> str:
    block = f'<script>\n{PATCH190_JS}\n</script>\n'
    if "pv190-touch-dismiss" in html:
        return html
    return html.replace("</body>", block + "</body>", 1)


def patch_fa_static_html(html: str, fa: dict) -> str:
    runs = fa.get("runs") or []
    latest = sorted(runs, key=lambda r: r.get("init_utc", ""))[-4:]
    labels = [r.get("label", "") for r in latest if r.get("label")]
    if labels:
        cap = (
            "The four most recent GFS runs ("
            + ", ".join(labels)
            + ") at the same valid times. A tight spread means a stable forecast."
        )
        html = re.sub(
            r'<p class="desc one">The four Nov 30 GFS runs at the same valid times\..*?</p>',
            f'<p class="desc one">{cap}</p>',
            html,
            count=1,
            flags=re.S,
        )
        ths = "".join(f'<th scope="col">{lb}</th>' for lb in labels)
        html = re.sub(
            r"<thead>\s*<tr>\s*<th scope=\"col\">Valid time</th>.*?</tr>\s*</thead>",
            f"<thead><tr><th scope=\"col\">Valid time</th>{ths}<th scope=\"col\">Run spread</th></tr></thead>",
            html,
            count=1,
            flags=re.S,
        )
        shift_desc = (
            "The table below compares the four most recent consecutive GFS runs ("
            + ", ".join(labels)
            + ") at the same valid times (dProg/dt). A tight cluster means the forecast has been stable; "
            "a growing spread means later days are less settled."
        )
        html = html.replace(
            '<h3>Run-to-run shift (dProg/dt)</h3><p class="desc">The table below compares the four consecutive GFS runs on Nov 30 (00Z, 06Z, 12Z, and 18Z) at the same 00Z valid times. Forecasters call this dProg/dt — in plain English, “how the forecast shifted from one run to the next.” A tight cluster means the forecast has been stable; a growing spread means later days are less settled.</p>',
            f'<h3>Run-to-run shift (dProg/dt)</h3><p class="desc">{shift_desc}</p>',
        )
    return html


def patch_forecast_accuracy(html: str) -> str:
    fa190 = (PATCHES / "fa190.js").read_text(encoding="utf-8")
    anchor = (
        '    $("faBiasAlt").textContent = "Average of " + nBias + '
        '" scored forecasts at 3-, 5-, and 7-day leads.";\n'
    )
    if anchor not in html:
        raise SystemExit("FA inject anchor (after faBiasAlt) not found")
    html = html.replace(anchor, anchor + "\n" + fa190 + "\n", 1)

    html = re.sub(r'\n    \$\("faMae3Alt"\)\.textContent = [^\n]+\n', "\n", html, count=1)
    html = re.sub(r'\n    \$\("faMae7Alt"\)\.textContent = [^\n]+\n', "\n", html, count=1)
    html = re.sub(
        r"\n    // Run-to-run spread at ~day 5.*?\n    const spreadD10 = spreadAt\(\"2026-12-10\"\);\n",
        "\n",
        html,
        count=1,
        flags=re.S,
    )
    html = re.sub(
        r"\n    let takeaway = \"Over the last \".*?\n    takeawayEl\.textContent = takeaway;\n",
        "\n",
        html,
        count=1,
        flags=re.S,
    )
    html = re.sub(
        r'\n    const metrics = FA\.metrics_by_lead \|\| \[\];\n'
        r'    \$\(\"faErrDesc\"\)\.textContent = \"Mean Absolute Error \(MAE\).*?archive\.\";\n',
        "\n    const metrics = FA.metrics_by_lead || [];\n",
        html,
        count=1,
        flags=re.S,
    )
    html = re.sub(
        r"\n    const RUN_COLORS = \{[\s\S]*?\};\n    const DEFAULT_ON = \{[\s\S]*?\};\n",
        "\n",
        html,
        count=1,
    )
    html = re.sub(
        r"\n    const tbody = document\.querySelector\(\"#faShiftTable tbody\"\);\n"
        r"    const colOrder = \[[\s\S]*?\}\);\n",
        "\n",
        html,
        count=1,
    )
    html = re.sub(
        r"\n    renderVsChart\(\);\n\n      const tdSpread[\s\S]*?\n    \}\);\n\n    const footer",
        "\n    renderVsChart();\n\n    const footer",
        html,
        count=1,
    )
    html = html.replace(
        "Verifying window: 00Z Nov 20\u201330, 2026, at Day 1/3/5/7/10 leads",
        'Verifying window: " + ((__FA190 && __FA190.winLabel) || "see fa-data") + "',
    )
    return html


def patch_flux_card_dates(html: str) -> str:
    html = html.replace(
        'at " + fluxLead + " (" + plainCT((fluxPk && fluxPk.valid_utc) || flux.peak_valid_utc, flux.peak_valid_ct) + ")"',
        'at " + plainCT((fluxPk && fluxPk.valid_utc) || flux.peak_valid_utc, flux.peak_valid_ct)',
    )
    html = html.replace(
        ' at forecast hour f" + flux.peak_fhour + " (" + plainCT((fluxPk && fluxPk.valid_utc) || flux.peak_valid_utc, flux.peak_valid_ct) + ")."',
        ' at forecast hour f" + flux.peak_fhour + " (" + plainCT((fluxPk && fluxPk.valid_utc) || flux.peak_valid_utc, flux.peak_valid_ct) + ")."',
    )
    return html


def patch_fa_footer_script(html: str) -> str:
    old = (
        '        "  ·  Scored " + (stats.ok || 0) + " real NOAA GFS 1.0° UGRD:10 mb slices"\n'
        '        " (byte-range only) fetched " + (FA.fetched_at_ct || "") +\n'
        '        " from AWS Open Data. Verifying window from fa-data verification_window at Day 1/3/5/7/10 leads"\n'
        '        " (n = " + n3 + " per lead, none missing). " +'
    )
    new = (
        '        "  ·  Scored " + (stats.ok || 0) + " real NOAA GFS 1.0° UGRD:10 mb slices"\n'
        '        " (byte-range only) fetched " + (FA.fetched_at_ct || "") +\n'
        '        " from AWS Open Data. Verifying window: " + ((window.__FA190 && __FA190.winLabel) || "see fa-data") +\n'
        '        " at Day 1/3/5/7/10 leads (n = " + n3 + " per lead). " +'
    )
    return html.replace(old, new)


def update_footer(html: str) -> str:
    old = (
        "NOAA is only contacted when you press Refresh, and Refresh updates the GFS maps and wind series, "
        "the city temperatures and HDD (GFS), and adds the newest GEFS run to the SSW odds trend; "
        "the ECMWF IFS and AIFS maps, the GEFS odds card and plume, wave heat flux and Forecast Accuracy "
        "stay on their built-in snapshots."
    )
    new = (
        "NOAA or ECMWF are contacted only when you press <b>Refresh GFS now</b> (~105 MB manual download). "
        "All built-in sections — GFS/IFS/AIFS maps, GEFS SSW odds and plume, wave heat flux, city HDDs, "
        "vertical view, and forecast accuracy — are refreshed twice daily by GitHub Actions and baked into this file."
    )
    return html.replace(old, new)


def hide_stale_run_buttons(html: str, map_runs: dict) -> str:
    gfs_cycles = {int(c) for c in map_runs.get("gfs", {})}
    for cyc, bid in [(18, "btnRun18"), (12, "btnRun12"), (6, "btnRun06"), (0, "btnRun00")]:
        if cyc in gfs_cycles:
            continue
        html = re.sub(
            rf'<button type="button" id="{bid}"[^>]*>.*?</button>',
            "",
            html,
            count=1,
            flags=re.S,
        )
    return html


def add_css(html: str) -> str:
    extra = """
.pv190-cycles { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 0; flex-basis: 100%; }
.pv190-cycle { font: 500 11px/1.4 \"Roboto Mono\", ui-monospace, monospace; color: #9adcf0; border: 1px solid rgba(94,200,232,0.35); border-radius: 999px; padding: 2px 8px; }
"""
    if ".pv190-cycles" in html:
        return html
    return html.replace("#btnApply187 { margin-left: 6px; }", "#btnApply187 { margin-left: 6px; }\n" + extra)


def embed_ozone(html: str) -> str:
    """Embed data/current_season_ozonewatch.json. Never touches the frozen R1 file."""
    if OZONE_JSON.resolve() == HIST_JSON.resolve():
        raise SystemExit("Ozone Watch output path collides with the frozen Reanalysis 1 archive")
    if OZONE_JSON.exists():
        try:
            payload = json.loads(OZONE_JSON.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"WARN: {OZONE_JSON} could not be read ({exc}); embedding an empty Ozone Watch series")
            payload = {}
        if not isinstance(payload, dict):
            print(f"WARN: {OZONE_JSON} is not a JSON object; embedding an empty Ozone Watch series")
            payload = {}
    else:
        print(f"WARN: {OZONE_JSON} missing — historical chart stays on 1958–2025 Reanalysis 1")
        payload = {}
    blob = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    pat = re.compile(
        r'(<script id="pv-ozone" type="application/json">)(.*?)(</script>)',
        re.S,
    )
    m = pat.search(html)
    if m:
        return html[: m.start()] + m.group(1) + blob + m.group(3) + html[m.end() :]
    tag = f'<script id="pv-ozone" type="application/json">{blob}</script>\n'
    if '<script id="pv-hist"' not in html:
        raise SystemExit("pv-hist script not found; cannot embed Ozone Watch series")
    return html.replace('<script id="pv-hist"', tag + '<script id="pv-hist"', 1)


def copy_ozone_dist() -> None:
    """Copy the Ozone Watch JSON into dist/data/ for the Pages artifact."""
    if not OZONE_JSON.exists():
        print("WARN: Ozone Watch JSON missing; dist/data copy skipped")
        return
    dest_dir = DIST / "data"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / OZONE_JSON.name
    dest.write_bytes(OZONE_JSON.read_bytes())
    print(f"Copied {OZONE_JSON.name} to {dest} ({dest.stat().st_size} bytes)")


def embed_historical(html: str) -> str:
    """Embed the static 1958–2025 u-wind series into <script id="pv-hist">."""
    if not HIST_JSON.exists():
        raise FileNotFoundError(
            f"Missing {HIST_JSON} — run scripts/fetch_historical_r1.py once to generate it"
        )
    payload = json.loads(HIST_JSON.read_text(encoding="utf-8"))
    blob = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    pat = re.compile(
        r'(<script id="pv-hist" type="application/json">)(.*?)(</script>)',
        re.S,
    )
    m = pat.search(html)
    if m:
        return html[: m.start()] + m.group(1) + blob + m.group(3) + html[m.end() :]
    tag = f'<script id="pv-hist" type="application/json">{blob}</script>\n'
    if '<script id="pv-data"' not in html:
        raise SystemExit("pv-data script not found; cannot embed historical series")
    return html.replace('<script id="pv-data"', tag + '<script id="pv-data"', 1)


def load_accuracy(html: str) -> tuple[dict, str]:
    p = DATA / "accuracy_data.json"
    if p.exists():
        return json.loads(p.read_text()), "ok"
    m = re.search(r'<script id="fa-data" type="application/json">(.*?)</script>', html, re.S)
    if not m:
        raise SystemExit("fa-data missing in template and accuracy_data.json absent")
    return json.loads(m.group(1)), "cached"


def main() -> None:
    manifest = load_json("manifest.json")
    v14 = load_json("v14_data.json")
    gfs = load_json("gfs_snapshot.json")
    vertical = load_json("vertical_data.json")
    ssw = load_json("ssw_flux_data.json")
    trend = load_json("ssw_trend.json")
    gas = load_json("gas_data.json")

    html = TEMPLATE.read_text(encoding="utf-8")
    accuracy, accuracy_status = load_accuracy(html)
    manifest.setdefault("accuracy", accuracy_status)

    pv = json.loads(re.search(r'<script id="pv-data"[^>]*>(.*?)</script>', html, re.S).group(1))
    pv = merge_pv_data(pv, gfs, v14, manifest)

    blob = pack_maps_blob(v14)
    prefer_gfs = gfs.get("cycle", {}).get("hour_utc")
    blob, map_runs = trim_blob_option_a(blob, pv["map_runs"], prefer_gfs_cycle=prefer_gfs)
    pv["map_runs"] = map_runs
    b64 = base64.b64encode(zlib.compress(blob, 9)).decode("ascii")

    cycles_stamp = cycle_stamps_from_manifest(manifest, gfs)
    cycles_script = (
        '<script id="pv190-cycles" type="application/json">'
        + json.dumps(cycles_stamp, separators=(",", ":"))
        + "</script>\n"
    )
    if 'id="pv190-cycles"' not in html:
        html = html.replace('<script id="pv-data"', cycles_script + '<script id="pv-data"', 1)

    html = patch_forecast_accuracy(html)
    html = patch_fa_static_html(html, accuracy)
    html = patch_flux_card_dates(html)
    html = patch_fa_footer_script(html)

    html = embed_ozone(html)
    html = embed_historical(html)
    html = replace_script_json(html, "pv-data", pv)
    html = replace_script_json(html, "pv-vertical", vertical)
    html = replace_script_json(html, "ssw-data", ssw)
    html = replace_script_json(html, "pv17-ssw-trend", trend)
    html = replace_script_json(html, "pv18-gas", gas)
    html = replace_script_json(html, "fa-data", accuracy)
    html = replace_pv_maps(html, b64)

    html = apply_version_strings(html)
    html = add_css(html)
    html = replace_wiring(html)
    html = update_footer(html)
    html = hide_stale_run_buttons(html, map_runs)
    html = inject_patch190(html)

    html = html.replace(
        'id="btnRefresh" title="Download the newest GFS run from NOAA now (about 80 MB). Nothing runs in the background; this page shows the data built into the file until you press this.">Refresh from NOAA</button>',
        'id="btnRefresh" title="Manual live NOAA download (~105 MB). Does not run on page open.">Refresh GFS now</button>',
    )

    DIST.mkdir(parents=True, exist_ok=True)
    dist_path = DIST / "index.html"
    for target in (dist_path, OUT_INDEX):
        target.write_text(html, encoding="utf-8")
        print(f"Wrote {target} ({target.stat().st_size} bytes)")

    manifest_path = DATA / "manifest.json"
    manifest["accuracy"] = accuracy_status
    manifest_path.write_text(json.dumps(manifest, indent=2))

    visible = re.sub(r'<script id="fa-data"[^>]*>.*?</script>', "", html, count=1, flags=re.S)
    for bad in ("Nov 30 00Z", "Nov 20–30", "The four Nov 30"):
        if bad in visible:
            print(f"WARN: stale marker {bad!r} still in visible HTML")
    hist3d = ROOT / "data" / "historical-3d"
    if hist3d.is_dir():
        dest = DIST / "data" / "historical-3d"
        dest.mkdir(parents=True, exist_ok=True)
        for src in hist3d.iterdir():
            if src.is_file():
                (dest / src.name).write_bytes(src.read_bytes())
        print(f"Copied historical 3D bundles to {dest}")
    else:
        print("WARN: data/historical-3d missing; historical globe bundles were not copied")
    copy_ozone_dist()
    print(f"Build v1.12.0 OK (accuracy={accuracy_status})")


if __name__ == "__main__":
    main()
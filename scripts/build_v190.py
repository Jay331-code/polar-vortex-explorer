#!/usr/bin/env python3
"""Build Polar Vortex Explorer v1.9.0 index.html from data/ + v1.8.7 template."""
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
    return html[: m.start()] + m.group(1) + blob + m.group(3) + html[m.end() :]


def replace_pv_maps(html: str, b64: str) -> str:
    pat = re.compile(r'(<script id="pv-maps" type="text/plain">)(.*?)(</script>)', re.S)
    m = pat.search(html)
    if not m:
        raise SystemExit("pv-maps not found")
    return html[: m.start()] + m.group(1) + b64 + m.group(3) + html[m.end() :]


def merge_pv_data(pv: dict, gfs: dict, v14: dict, manifest: dict) -> dict:
    pv["title"] = "Polar Vortex Forecast Explorer — v1.9.0"
    for k in ("cycle", "series", "kpis", "fetched_at_ct", "fetched_at_utc", "source"):
        if k in gfs:
            pv[k] = gfs[k]
    pv["source"]["note"] = (
        "Built-in snapshot from NOAA/ECMWF open data via GitHub Actions. "
        "The page does not contact NOAA or ECMWF on open; use Refresh GFS now for a manual live download."
    )
    mr = map_runs_meta(v14)
    pv["map_runs"] = mr
    pv["map_hours"] = v14.get("hours", [0, 72, 120, 168, 240])
    pv["maps_fetched_at_ct"] = v14.get("fetched_at_ct")
    pv["maps_fetched_at_utc"] = v14.get("fetched_at_utc")
    pv["maps_note"] = v14.get("note")
    pv["data_refresh_utc"] = manifest.get("refreshed_at_utc")
    return pv


def cycle_stamps_from_manifest(manifest: dict) -> dict:
    ds = manifest.get("datasets", {})
    out = {}
    if "gfs_snapshot.json" in ds and "cycle" in ds["gfs_snapshot.json"]:
        out["gfs"] = ds["gfs_snapshot.json"]["cycle"]
    if "v14_data.json" in ds and "cycles" in ds["v14_data.json"]:
        cyc = ds["v14_data.json"]["cycles"]
        for m in ("ifs", "aifs"):
            if cyc.get(m):
                rk = cyc[m][0]
                d, h = rk.split("T")
                out[m] = {
                    "date": d,
                    "hour_utc": int(h.replace("z", "")),
                    "init_iso_utc": f"{d[:4]}-{d[4:6]}-{d[6:8]}T{h.replace('z','')}:00:00Z",
                    "label_utc": f"{d[:4]}-{d[4:6]}-{d[6:8]} {h.replace('z','')}:00 UTC",
                }
    if "ssw_flux_data.json" in ds and "gefs_cycle" in ds["ssw_flux_data.json"]:
        out["gefs"] = ds["ssw_flux_data.json"]["gefs_cycle"]
    return out


def apply_version_strings(html: str) -> str:
    html = html.replace("Polar Vortex Explorer v1.8.7", "Polar Vortex Explorer v1.9.0")
    html = html.replace("Polar Vortex Explorer · v1.8.7", "Polar Vortex Explorer · v1.9.0")
    html = html.replace("/* Polar Vortex Explorer v1.8.7 globe", "/* Polar Vortex Explorer v1.9.0 globe")
    html = html.replace('ver: "1.8.7"', 'ver: "1.9.0"')
    return html


def replace_wiring(html: str) -> str:
    start = html.find("// ---- v1.8.7 refresh:")
    if start < 0:
        start = html.find("// ---- v1.5 refresh button wiring ----\n")
    if start < 0:
        start = html.find("// ---- v1.8.7 refresh: automatic on open")
    if start < 0:
        raise SystemExit("refresh wiring block not found")
    scr = html.rfind("<script>", 0, start)
    end = html.find("</script>", start)
    wiring = (PATCHES / "wiring190.js").read_text(encoding="utf-8")
    return html[: scr + len("<script>")] + wiring + html[end:]


def inject_patch190(html: str) -> str:
    patch = (PATCHES / "patch190.js").read_text(encoding="utf-8")
    block = f'<script>\n{patch}\n</script>\n'
    if "pv190-touch-dismiss" in html:
        return html
    return html.replace("</body>", block + "</body>", 1)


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


def main() -> None:
    manifest = load_json("manifest.json")
    v14 = load_json("v14_data.json")
    gfs = load_json("gfs_snapshot.json")
    vertical = load_json("vertical_data.json")
    ssw = load_json("ssw_flux_data.json")
    trend = load_json("ssw_trend.json")
    gas = load_json("gas_data.json")
    accuracy = load_json("accuracy_data.json")

    html = TEMPLATE.read_text(encoding="utf-8")
    pv = json.loads(re.search(r'<script id="pv-data"[^>]*>(.*?)</script>', html, re.S).group(1))
    pv = merge_pv_data(pv, gfs, v14, manifest)

    blob = pack_maps_blob(v14)
    blob, map_runs = trim_blob_option_a(blob, pv["map_runs"])
    pv["map_runs"] = map_runs
    b64 = base64.b64encode(zlib.compress(blob, 9)).decode("ascii")

    cycles_stamp = cycle_stamps_from_manifest(manifest)
    cycles_script = (
        '<script id="pv190-cycles" type="application/json">'
        + json.dumps(cycles_stamp, separators=(",", ":"))
        + "</script>\n"
    )
    if 'id="pv190-cycles"' not in html:
        html = html.replace('<script id="pv-data"', cycles_script + '<script id="pv-data"', 1)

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

    for bad in ("20261212", "20261130", "Nov 30", "12/12"):
        if bad in html and bad == "20261130" and "1958" in html:
            continue
        if bad in html:
            print(f"WARN: stale marker {bad!r} still in output")
    print("Build v1.9.0 OK")


if __name__ == "__main__":
    main()
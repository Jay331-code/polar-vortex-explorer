#!/usr/bin/env python3
"""Multi-level GFS vertical view → data/vertical_data.json (pv-vertical)."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from lib import common as C
from lib.cycles import candidate_cycles, cycle_labels, probe_index

FORECAST_HOURS = [0, 24, 48, 72, 96, 120, 144, 168, 192, 216, 240]
LEVELS_MB = [1000, 850, 700, 500, 300, 200, 100, 70, 50, 30, 20, 10]
OUT_NAME = "vertical_data.json"

LEVEL_META = {
    1000: {"label": "1000 hPa (Surface)", "approx_mi": 0, "approx_km": 0},
    850: {"label": "850 hPa (~0.9 mi / 1.5 km)", "approx_mi": 0.9, "approx_km": 1.5},
    700: {"label": "700 hPa (~1.9 mi / 3 km)", "approx_mi": 1.9, "approx_km": 3.0},
    500: {"label": "500 hPa (~3.4 mi / 5.5 km)", "approx_mi": 3.4, "approx_km": 5.5},
    300: {"label": "300 hPa (~5.6 mi / 9 km)", "approx_mi": 5.6, "approx_km": 9.0},
    200: {"label": "200 hPa (~7.5 mi / 12 km)", "approx_mi": 7.5, "approx_km": 12.0},
    100: {"label": "100 hPa (~10 mi / 16 km)", "approx_mi": 10, "approx_km": 16},
    70: {"label": "70 hPa (~11.5 mi / 18.5 km)", "approx_mi": 11.5, "approx_km": 18.5},
    50: {"label": "50 hPa (~12 mi / 20 km)", "approx_mi": 12, "approx_km": 20},
    30: {"label": "30 hPa (~15 mi / 24 km)", "approx_mi": 15, "approx_km": 24},
    20: {"label": "20 hPa (~16.5 mi / 26.5 km)", "approx_mi": 16.5, "approx_km": 26.5},
    10: {"label": "10 hPa (~19 mi / 30 km)", "approx_mi": 19, "approx_km": 30},
}


def _probe_cycle() -> tuple[str, str]:
    def validate(date: str, cycle: str, text: str) -> None:
        idx = C.parse_gfs_idx(text)
        C.find_gfs_record(idx, "UGRD", "10 mb")
        t240 = C.fetch_text(C.gfs_idx_url(date, cycle, 240))
        if not t240:
            raise RuntimeError("missing f240")
        idx240 = C.parse_gfs_idx(t240)
        C.find_gfs_record(idx240, "UGRD", "10 mb")

    return probe_index(
        lambda url: C.fetch_text(url, allow_404=True),
        candidate_cycles("gfs", max_cycles=8),
        lambda d, c: C.gfs_idx_url(d, c, 0),
        validate=validate,
    )


def _polar_cap_mean(field: np.ndarray) -> float:
    sl = field[0 : C.LAT_60_INDEX + 1, :]
    lats = 90.0 - np.arange(C.LAT_60_INDEX + 1, dtype=np.float64)
    weights = np.cos(np.deg2rad(lats))
    zonal = sl.mean(axis=1)
    return float(np.average(zonal, weights=weights))


def main(out_dir: Path, manifest: dict) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    fetched_ct, fetched_utc = C.fetched_timestamps()

    date, cycle = _probe_cycle()
    base = f"{C.GFS_BASE}/gfs.{date}/{cycle}/atmos"
    prefix = f"gfs.t{cycle}z.pgrb2.1p00"
    cy = cycle_labels(date, cycle)
    cycle_dt = datetime.strptime(date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)

    idx_by_hour: dict[int, list] = {}
    for h in FORECAST_HOURS:
        text = C.fetch_text(C.gfs_idx_url(date, cycle, h))
        if not text:
            raise RuntimeError(f"missing idx f{h:03d}")
        idx_by_hour[h] = C.parse_gfs_idx(text)

    available_by_hour: dict[int, set[str]] = {}
    missing_levels: list[str] = []
    for h in FORECAST_HOURS:
        present: set[str] = set()
        for lev in LEVELS_MB:
            level = f"{lev} mb"
            if all(
                any(r["var"] == v and r["level"] == level for r in idx_by_hour[h])
                for v in ("UGRD", "TMP")
            ):
                present.add(level)
            else:
                note = f"{level} missing in f{h:03d} idx"
                if note not in missing_levels:
                    missing_levels.append(note)
        available_by_hour[h] = present

    common_levels = [
        lev for lev in LEVELS_MB if all(f"{lev} mb" in available_by_hour[h] for h in FORECAST_HOURS)
    ]
    skipped = [lev for lev in LEVELS_MB if lev not in common_levels]
    if skipped:
        print(f"WARN: omitting pressure levels not present on every forecast hour: {skipped}")
    if not common_levels:
        raise RuntimeError(f"No pressure levels across all forecast hours (missing notes: {missing_levels})")

    jobs = [
        (h, var, lev, f"{lev} mb")
        for h in FORECAST_HOURS
        for lev in common_levels
        for var in ("UGRD", "TMP")
    ]
    fields: dict[tuple[int, str, int], np.ndarray] = {}
    errors: list[tuple] = []

    def work(job):
        h, var, lev, level = job
        rec = C.find_gfs_record(idx_by_hour[h], var, level)
        grib = C.gfs_grib_url(date, cycle, h)
        raw = C.range_bytes(grib, rec["start"], rec["end"])
        return (h, var, lev), C.decode_gfs_grid(raw)

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(work, j): j for j in jobs}
        for fut in as_completed(futs):
            try:
                key, arr = fut.result()
                fields[key] = arr
            except Exception as e:
                errors.append((futs[fut], str(e)))
    if errors:
        raise RuntimeError(f"vertical fetch errors: {errors[:5]}")

    u60_rows, t_polar, valids = [], [], []
    for h in FORECAST_HOURS:
        u_row, t_row = [], []
        for lev in common_levels:
            u_row.append(round(C.zonal_mean_u60_field(fields[(h, "UGRD", lev)]), 3))
            t_row.append(round(_polar_cap_mean(fields[(h, "TMP", lev)]) - 273.15, 3))
        u60_rows.append(u_row)
        t_polar.append(t_row)
        valid = cycle_dt + timedelta(hours=h)
        valids.append({
            "fhour": h,
            "valid_utc": valid.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "valid_ct": valid.astimezone(C.CT).strftime("%Y-%m-%d %H:%M CT"),
        })

    t_anom_f0 = [
        [round(t_polar[i][j] - t_polar[0][j], 3) for j in range(len(common_levels))]
        for i in range(len(FORECAST_HOURS))
    ]

    levels_out = [
        {"hpa": lev, **{k: LEVEL_META[lev][k] for k in ("label", "approx_mi", "approx_km")}}
        for lev in common_levels
    ]

    snapshot = {
        "title": "Polar Vortex Explorer — Vertical View",
        "model": "NOAA/NCEP GFS 1.0° Open Data",
        "cycle": cy,
        "source": {
            "kind": "AWS Open Data NOAA GFS bucket noaa-gfs-bdp-pds",
            "base_url": base,
            "files": f"{prefix}.fHHH + .idx byte-range of UGRD/TMP at 12 pressure levels",
            "levels": "1000, 850, 700, 500, 300, 200, 100, 70, 50, 30, 20, 10 hPa (mb)",
            "variables": "UGRD (zonal wind), TMP (temperature)",
            "grid": "1.0° global, 360×181, 90°N–90°S, 0–359°E, scanning mode 0",
            "zonal_mean": "mean of UGRD at 60°N over all 360 longitudes",
            "polar_cap": "cosine-latitude weighted mean of TMP from 60°N to 90°N inclusive, converted to °C",
            "temp_anomaly": "polar-cap temperature minus the same-level f000 (analysis) value",
            "note": "Built by scripts/fetch_vertical.py for embed in pv-vertical.",
        },
        "fetched_at_ct": fetched_ct,
        "fetched_at_utc": fetched_utc,
        "levels_hpa": common_levels,
        "levels": levels_out,
        "hours": FORECAST_HOURS,
        "valid": valids,
        "axis": "arrays are [forecast_hour_index][level_index], levels_hpa order (surface to 10 hPa)",
        "u60_ms": u60_rows,
        "t_polar_c": t_polar,
        "t_anom_f0_c": t_anom_f0,
        "missing_levels": missing_levels,
        "skipped_levels_mb": skipped,
    }

    out_path = out_dir / OUT_NAME
    out_path.write_text(json.dumps(snapshot, separators=(",", ":")))
    info = {"file": OUT_NAME, "cycle": cy, "elapsed_s": round(time.time() - t0, 1)}
    manifest["datasets"][OUT_NAME] = info
    return info


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[1]
    mf: dict = {"datasets": {}}
    main(repo / "data", mf)
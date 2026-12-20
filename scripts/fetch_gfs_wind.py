#!/usr/bin/env python3
"""GFS 10 hPa wind series and map grids for pv-data (gfs_snapshot.json)."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from lib import common as C
from lib.cycles import candidate_cycles, cycle_labels, probe_index, utc_now

FORECAST_HOURS = list(range(0, 385, 12))
MAP_HOURS = [0, 72, 120, 168, 240]
LEVEL_10 = "10 mb"
OUT_NAME = "gfs_snapshot.json"


def _probe_gfs_cycle() -> tuple[str, str]:
    cycles = candidate_cycles("gfs", max_cycles=12)

    def validate_simple(date: str, cycle: str, text: str) -> None:
        idx = C.parse_gfs_idx(text)
        C.find_gfs_record(idx, "UGRD", LEVEL_10)
        t240 = C.fetch_text(C.gfs_idx_url(date, cycle, 240))
        if not t240:
            raise RuntimeError("missing f240 idx")
        C.find_gfs_record(C.parse_gfs_idx(t240), "UGRD", LEVEL_10)

    return probe_index(
        lambda url: C.fetch_text(url, allow_404=True),
        cycles,
        lambda d, c: C.gfs_idx_url(d, c, 0),
        validate=validate_simple,
    )


def _downsample_nh(field: np.ndarray, step: int = 2, lat_min: float = 20.0):
    lat_indices = list(range(0, int(90 - lat_min) + 1, step))
    lon_indices = list(range(0, 360, step))
    lats = [90 - j for j in lat_indices]
    lons = lon_indices[:]
    grid = field[np.ix_(lat_indices, lon_indices)].astype(np.float64)
    return lats, lons, grid


def main(out_dir: Path, manifest: dict) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    fetched_ct, fetched_utc = C.fetched_timestamps()

    date, cycle = _probe_gfs_cycle()
    aws_base = f"{C.GFS_BASE}/gfs.{date}/{cycle}/atmos"
    file_prefix = f"gfs.t{cycle}z.pgrb2.1p00"
    cy = cycle_labels(date, cycle)
    cycle_dt = datetime.strptime(date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)

    unique = {(h, "UGRD") for h in FORECAST_HOURS}
    for h in MAP_HOURS:
        unique.update({(h, v) for v in ("TMP", "VGRD", "UGRD")})

    fields: dict[tuple[int, str], np.ndarray] = {}
    errors: list[tuple[Any, str]] = []

    def work(item: tuple[int, str]) -> tuple[tuple[int, str], np.ndarray]:
        h, var = item
        level = LEVEL_10
        raw = C.fetch_gfs_message(date, cycle, h, var, level)
        return item, C.decode_gfs_grid(raw)

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(work, item): item for item in sorted(unique)}
        for fut in as_completed(futs):
            item = futs[fut]
            try:
                key, arr = fut.result()
                fields[key] = arr
            except Exception as e:
                errors.append((item, str(e)))

    missing = [h for h in FORECAST_HOURS if (h, "UGRD") not in fields]
    if missing or errors:
        raise RuntimeError(f"GFS wind fetch failed missing={missing} errors={errors[:5]}")

    series = []
    for h in FORECAST_HOURS:
        u = C.zonal_mean_u60_field(fields[(h, "UGRD")])
        valid = cycle_dt + timedelta(hours=h)
        series.append({
            "fhour": h,
            "valid_utc": valid.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "valid_ct": valid.astimezone(C.CT).strftime("%Y-%m-%d %H:%M CT"),
            "u_ms": round(u, 3),
            "u_mph": round(u * C.MS_TO_MPH, 2),
        })

    lats = lons = None
    maps: dict[str, dict] = {}
    for h in MAP_HOURS:
        tmp_c = fields[(h, "TMP")] - 273.15
        u = fields[(h, "UGRD")]
        v = fields[(h, "VGRD")]
        wspd = np.sqrt(u * u + v * v)
        lats, lons, tmp_g = _downsample_nh(tmp_c, step=2, lat_min=20)
        _, _, ws_g = _downsample_nh(wspd, step=2, lat_min=20)
        maps[str(h)] = {
            "tmp_c_tenths": np.clip(np.rint(tmp_g * 10), -32768, 32767).astype(int).tolist(),
            "wspd_ms_tenths": np.clip(np.rint(ws_g * 10), 0, 32767).astype(int).tolist(),
        }

    s0, s240 = series[0], next(s for s in series if s["fhour"] == 240)
    umin = min(series, key=lambda s: s["u_ms"])
    umax = max(series, key=lambda s: s["u_ms"])
    u0 = s0["u_ms"]
    direction = "Westerly" if u0 > 0 else ("Easterly (SSW wind reversal)" if u0 < 0 else "Calm / zero")

    snapshot = {
        "title": "Polar Vortex Forecast Explorer — v1.9",
        "model": "NOAA/NCEP GFS 1.0° Open Data",
        "cycle": cy,
        "source": {
            "kind": "AWS Open Data NOAA GFS bucket noaa-gfs-bdp-pds",
            "base_url": aws_base,
            "files": f"{file_prefix}.fHHH + .idx byte-range of 10 mb UGRD/VGRD/TMP",
            "level": "10 hPa (10 mb)",
            "variables": "UGRD (zonal wind), VGRD (meridional wind), TMP (temperature)",
            "grid": "1.0° global, 360×181, 90°N–90°S, 0–359°E, scanning mode 0",
            "zonal_mean": "mean of UGRD at 60°N over all 360 longitudes",
            "map_grid": "Northern Hemisphere 20°N–90°N, every 2° lat/lon",
            "note": "Static snapshot for embed; built by scripts/fetch_gfs_wind.py.",
        },
        "fetched_at_ct": fetched_ct,
        "fetched_at_utc": fetched_utc,
        "climatology_omitted": True,
        "series": series,
        "map": {
            "hours": MAP_HOURS,
            "lats": lats,
            "lons": lons,
            "lat_min": 20,
            "step_deg": 2,
            "fields": maps,
        },
        "coastlines": [],
        "kpis": {
            "current_u_ms": s0["u_ms"],
            "current_u_mph": s0["u_mph"],
            "current_dir": direction,
            "f240_u_ms": s240["u_ms"],
            "f240_u_mph": s240["u_mph"],
            "f240_delta_ms": round(s240["u_ms"] - s0["u_ms"], 3),
            "f240_valid_utc": s240["valid_utc"],
            "f240_valid_ct": s240["valid_ct"],
            "min": umin,
            "max": umax,
            "span_hours": [0, 384],
            "step_hours": 12,
        },
    }

    out_path = out_dir / OUT_NAME
    out_path.write_text(json.dumps(snapshot, separators=(",", ":")))
    info = {
        "file": OUT_NAME,
        "cycle": cy,
        "elapsed_s": round(time.time() - t0, 1),
        "probed_at_utc": utc_now().isoformat(),
    }
    manifest["datasets"][OUT_NAME] = info
    return info


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[1]
    mf: dict = {"datasets": {}}
    main(repo / "data", mf)
    print(json.dumps(mf, indent=2))
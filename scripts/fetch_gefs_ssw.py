#!/usr/bin/env python3
"""GEFS SSW + GFS 100 hPa flux (ssw-data) and four-run SSW trend (pv17-ssw-trend)."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from lib import common as C
from lib.cycles import candidate_cycles, cycle_labels, probe_index

GEFS_HOURS = [0, 48, 96, 144, 192, 240, 288, 336, 384]
GFS_FLUX_HOURS = [0, 24, 48, 72, 96, 120, 144, 168, 192, 216, 240]
TREND_HOURS = list(range(0, 385, 24))
MEMBERS = ["gec00"] + [f"gep{i:02d}" for i in range(1, 31)]
OUT_FLUX = "ssw_flux_data.json"
OUT_TREND = "ssw_trend.json"
TREND_RUNS = 4


def _gefs_idx_url(date: str, cycle: str, member: str, hour: int) -> str:
    base = f"{C.GEFS_BASE}/gefs.{date}/{cycle}/atmos/pgrb2ap5"
    name = f"{member}.t{cycle}z.pgrb2a.0p50.f{hour:03d}"
    return f"{base}/{name}.idx"


def _gefs_grib_url(date: str, cycle: str, member: str, hour: int) -> str:
    return _gefs_idx_url(date, cycle, member, hour).removesuffix(".idx")


def _probe_gefs() -> tuple[str, str]:
    def validate(date: str, cycle: str, text: str) -> None:
        idx = C.parse_gfs_idx(text)
        C.find_gfs_record(idx, "UGRD", "10 mb")
        t384 = C.fetch_text(_gefs_idx_url(date, cycle, "gec00", 384))
        if not t384:
            raise RuntimeError("missing gefs f384")

    return probe_index(
        lambda url: C.fetch_text(url, allow_404=True),
        candidate_cycles("gefs", max_cycles=10),
        lambda d, c: _gefs_idx_url(d, c, "gec00", 0),
        validate=validate,
    )


def _probe_gfs_100mb(preferred_cycle: str, date: str) -> tuple[str, str]:
    cycles = [(date, preferred_cycle)] + [
        (d, c) for d, c in candidate_cycles("gfs", max_cycles=6) if c != preferred_cycle or d != date
    ]

    def validate(_d: str, c: str, text: str) -> None:
        idx = C.parse_gfs_idx(text)
        C.find_gfs_record(idx, "VGRD", "100 mb")
        C.find_gfs_record(idx, "TMP", "100 mb")

    gfs_date, gfs_cycle = probe_index(
        lambda url: C.fetch_text(url, allow_404=True),
        cycles,
        lambda d, c: C.gfs_idx_url(d, c, 0),
        validate=validate,
    )
    return gfs_date, gfs_cycle


def _fetch_gefs_u(date: str, cycle: str, member: str, hour: int) -> tuple[np.ndarray, dict]:
    idx_text = C.fetch_text(_gefs_idx_url(date, cycle, member, hour))
    if not idx_text:
        raise RuntimeError("missing gefs idx")
    idx = C.parse_gfs_idx(idx_text)
    rec = C.find_gfs_record(idx, "UGRD", "10 mb")
    raw = C.range_bytes(_gefs_grib_url(date, cycle, member, hour), rec["start"], rec["end"])
    return C.decode_grib_simple(raw)


def _idx_of_lat(lats: np.ndarray, target: float = 60.0) -> int:
    i = int(np.argmin(np.abs(lats - target)))
    if abs(lats[i] - target) > 0.01:
        raise RuntimeError(f"No grid latitude near {target}")
    return i


def _zonal_u60(field: np.ndarray, lats: np.ndarray) -> float:
    return float(np.mean(field[_idx_of_lat(lats, 60.0), :]))


def _eddy_heat_flux(v: np.ndarray, t: np.ndarray, lats: np.ndarray) -> float:
    mask = (lats >= 44.99) & (lats <= 75.01)
    v_band = v[mask, :]
    t_band = t[mask, :]
    sel_lats = lats[mask]
    v_star = v_band - v_band.mean(axis=1, keepdims=True)
    t_star = t_band - t_band.mean(axis=1, keepdims=True)
    flux_by_lat = (v_star * t_star).mean(axis=1)
    weights = np.cos(np.deg2rad(sel_lats))
    return float(np.sum(flux_by_lat * weights) / np.sum(weights))


def _trend_entry(date: str, cycle: str) -> dict:
    init = datetime.strptime(date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)
    jobs = [(m, h) for m in MEMBERS for h in TREND_HOURS]
    u_by: dict[tuple[str, int], float] = {}
    lats = None

    def work(j: tuple[str, int]):
        m, h = j
        field, meta = _fetch_gefs_u(date, cycle, m, h)
        nonlocal lats
        if lats is None:
            lats = C.latitudes_from_meta(meta)
        return j, _zonal_u60(field, lats)

    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = [ex.submit(work, j) for j in jobs]
        for fut in as_completed(futs):
            (m, h), u = fut.result()
            u_by[(m, h)] = u

    nrev = 0
    low = float("inf")
    f0_sum = 0.0
    for m in MEMBERS:
        reversed_m = any(u_by.get((m, h), 0.0) < 0.0 for h in TREND_HOURS)
        if reversed_m:
            nrev += 1
        for h in TREND_HOURS:
            u = u_by.get((m, h), 0.0)
            if u < low:
                low = u
        f0_sum += u_by.get((m, 0), 0.0)

    return {
        "run": date + cycle,
        "init_utc": init.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_members": len(MEMBERS),
        "n_reversed": nrev,
        "pct": round(100.0 * nrev / len(MEMBERS), 1),
        "f0_mean_u_ms": round(f0_sum / len(MEMBERS), 2),
        "min_member_u_ms": round(low, 2),
        "hours": TREND_HOURS.copy(),
    }


def _update_trend(out_dir: Path, primary_date: str, primary_cycle: str) -> dict:
    path = out_dir / OUT_TREND
    runs: list[dict] = []
    seen: set[str] = set()
    for date, cycle in candidate_cycles("gefs", max_cycles=12):
        if len(runs) >= TREND_RUNS:
            break
        key = date + cycle
        if key in seen:
            continue
        seen.add(key)
        try:
            runs.append(_trend_entry(date, cycle))
        except Exception as e:
            print(f"  trend skip {key}: {e}")

    if not runs:
        pkey = primary_date + primary_cycle
        runs.append(_trend_entry(primary_date, primary_cycle))

    ordered = sorted(runs, key=lambda r: r["run"])[-TREND_RUNS:]

    trend = {
        "source": (
            "NOAA GEFS 0.5° pgrb2ap5, UGRD 10 mb, 31 members, f000–f384 every 24 h "
            f"({len(TREND_HOURS)} hours; AWS Open Data noaa-gefs-pds, byte-range)"
        ),
        "criterion": "member counts if the 10 hPa 60°N zonal-mean U < 0 m/s at any sampled hour",
        "sampled_every_h": 24,
        "runs": ordered,
    }
    path.write_text(json.dumps(trend, separators=(",", ":")))
    return trend


def main(out_dir: Path, manifest: dict) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    fetched_ct, fetched_utc = C.fetched_timestamps()

    gefs_date, gefs_cycle = _probe_gefs()
    gfs_date, gfs_cycle = _probe_gfs_100mb(gefs_cycle, gefs_date)

    gefs_jobs = [(m, h) for m in MEMBERS for h in GEFS_HOURS]
    gfs_jobs = [(h, v) for h in GFS_FLUX_HOURS for v in ("VGRD", "TMP")]

    gefs_fields: dict[tuple[str, int], np.ndarray] = {}
    gfs_fields: dict[tuple[int, str], np.ndarray] = {}
    gefs_lats_box: list[np.ndarray | None] = [None]
    gfs_lats_box: list[np.ndarray | None] = [None]

    def work_gefs(item):
        m, h = item
        field, meta = _fetch_gefs_u(gefs_date, gefs_cycle, m, h)
        return ("gefs", item, field, meta)

    def work_gfs(item):
        h, var = item
        raw = C.fetch_gfs_message(gfs_date, gfs_cycle, h, var, "100 mb")
        return ("gfs", item, *C.decode_grib_simple(raw))

    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = []
        for item in gefs_jobs:
            futs.append(ex.submit(work_gefs, item))
        for item in gfs_jobs:
            futs.append(ex.submit(work_gfs, item))
        for fut in as_completed(futs):
            typ, key, arr, meta = fut.result()
            if typ == "gefs":
                gefs_fields[key] = arr
                if gefs_lats_box[0] is None:
                    gefs_lats_box[0] = C.latitudes_from_meta(meta)
            else:
                gfs_fields[key] = arr
                if gfs_lats_box[0] is None:
                    gfs_lats_box[0] = C.latitudes_from_meta(meta)

    gefs_lats = gefs_lats_box[0]
    gfs_lats = gfs_lats_box[0]
    assert gefs_lats is not None and gfs_lats is not None
    gefs_init = datetime.strptime(gefs_date + gefs_cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)
    gfs_init = datetime.strptime(gfs_date + gfs_cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)

    member_series: dict[str, list] = {}
    u_by_hour: dict[int, list[float]] = {h: [] for h in GEFS_HOURS}
    for mem in MEMBERS:
        series = []
        for h in GEFS_HOURS:
            u = _zonal_u60(gefs_fields[(mem, h)], gefs_lats)
            valid = gefs_init + timedelta(hours=h)
            rec = {
                "fhour": h,
                "valid_utc": valid.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "valid_ct": valid.astimezone(C.CT).strftime("%Y-%m-%d %H:%M CT"),
                "u_ms": round(u, 3),
            }
            series.append(rec)
            u_by_hour[h].append(u)
        member_series[mem] = series

    ens_hours = []
    for h in GEFS_HOURS:
        arr = np.array(u_by_hour[h], dtype=np.float64)
        n_rev = int(np.sum(arr < 0.0))
        valid = gefs_init + timedelta(hours=h)
        ens_hours.append({
            "fhour": h,
            "valid_utc": valid.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "valid_ct": valid.astimezone(C.CT).strftime("%Y-%m-%d %H:%M CT"),
            "mean": round(float(arr.mean()), 3),
            "min": round(float(arr.min()), 3),
            "max": round(float(arr.max()), 3),
            "p10": round(float(np.percentile(arr, 10)), 3),
            "p90": round(float(np.percentile(arr, 90)), 3),
            "reversal_count": n_rev,
            "reversal_probability_pct": round(100.0 * n_rev / len(MEMBERS), 1),
        })

    reversed_ids = [m for m in MEMBERS if any(p["u_ms"] < 0 for p in member_series[m])]
    ssw_pct = round(100.0 * len(reversed_ids) / len(MEMBERS), 1)
    f0_mean = ens_hours[0]["mean"]

    flux_series = []
    for h in GFS_FLUX_HOURS:
        flux = _eddy_heat_flux(gfs_fields[(h, "VGRD")], gfs_fields[(h, "TMP")], gfs_lats)
        valid = gfs_init + timedelta(hours=h)
        flux_series.append({
            "fhour": h,
            "valid_utc": valid.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "valid_ct": valid.astimezone(C.CT).strftime("%Y-%m-%d %H:%M CT"),
            "value_kms": round(flux, 3),
        })
    flux_peak = max(flux_series, key=lambda s: s["value_kms"])

    gefs_cy = cycle_labels(gefs_date, gefs_cycle)
    gfs_cy = cycle_labels(gfs_date, gfs_cycle)

    payload = {
        "title": "GEFS SSW probability and GFS 100 hPa eddy heat flux",
        "fetched_at_ct": fetched_ct,
        "fetched_at_utc": fetched_utc,
        "ssw": {
            "model": "NOAA/NCEP GEFS 0.5° Open Data (31 members: gec00 + gep01–gep30)",
            "cycle": gefs_cy,
            "source": {
                "kind": "AWS Open Data NOAA GEFS bucket noaa-gefs-pds",
                "base_url": f"{C.GEFS_BASE}/gefs.{gefs_date}/{gefs_cycle}/atmos/pgrb2ap5",
                "files": "gec00/gep01–gep30 t{cycle}z.pgrb2a.0p50.fHHH + .idx byte-range of 10 mb UGRD",
                "level": "10 hPa (10 mb)",
                "variable": "UGRD (zonal / west-to-east wind)",
                "grid": f"0.5° global, byte-range GRIB2",
                "zonal_mean": "mean of UGRD at the 60°N grid row over all longitudes",
                "hours": GEFS_HOURS,
                "note": "Built by scripts/fetch_gefs_ssw.py",
            },
            "n_members": len(MEMBERS),
            "member_ids": MEMBERS,
            "window_days": 16,
            "criterion": (
                "WMO major SSW: 10 hPa 60°N zonal-mean U wind drops below 0 m/s "
                "(wind reversal) at any of the sampled forecast hours in the 0–16 day window."
            ),
            "ssw_probability_pct": ssw_pct,
            "members_reversed_count": len(reversed_ids),
            "members_reversed_ids": reversed_ids,
            "f0_ensemble_mean_u_ms": f0_mean,
            "hours": ens_hours,
            "members": member_series,
        },
        "heat_flux": {
            "model": "NOAA/NCEP GFS 1.0° Open Data",
            "cycle": gfs_cy,
            "source": {
                "kind": "AWS Open Data NOAA GFS bucket noaa-gfs-bdp-pds",
                "base_url": f"{C.GFS_BASE}/gfs.{gefs_date}/{gfs_cycle}/atmos",
                "files": "gfs.t{cycle}z.pgrb2.1p00.fHHH + .idx byte-range of 100 mb VGRD and TMP",
                "level": "100 hPa (100 mb)",
                "variables": "VGRD (meridional wind), TMP (temperature, Kelvin)",
                "region": "45°N–75°N",
                "method": "Cosine-weighted zonal [v* T*] mean over 45°N–75°N",
                "units": "K·m/s",
                "hours": GFS_FLUX_HOURS,
                "thresholds": {
                    "quiet_below": 10,
                    "active_from": 10,
                    "strong_from": 30,
                    "note": "Typical mid-winter mean ~10–20 K·m/s; strong pulse >30–40 K·m/s.",
                },
                "note": "Built by scripts/fetch_gefs_ssw.py",
            },
            "current_kms": flux_series[0]["value_kms"],
            "peak_10d_kms": flux_peak["value_kms"],
            "peak_fhour": flux_peak["fhour"],
            "peak_valid_ct": flux_peak["valid_ct"],
            "peak_valid_utc": flux_peak["valid_utc"],
            "series": flux_series,
        },
    }

    (out_dir / OUT_FLUX).write_text(json.dumps(payload, separators=(",", ":")))
    trend = _update_trend(out_dir, gefs_date, gefs_cycle)

    info = {
        "file": OUT_FLUX,
        "trend_file": OUT_TREND,
        "gefs_cycle": gefs_cy,
        "gfs_flux_cycle": gfs_cy,
        "trend_runs": [r["run"] for r in trend["runs"]],
        "elapsed_s": round(time.time() - t0, 1),
    }
    manifest["datasets"][OUT_FLUX] = info
    manifest["datasets"][OUT_TREND] = {"file": OUT_TREND, "runs": info["trend_runs"]}
    return info


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[1]
    mf: dict = {"datasets": {}}
    main(repo / "data", mf)
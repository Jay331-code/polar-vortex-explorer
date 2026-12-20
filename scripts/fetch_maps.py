#!/usr/bin/env python3
"""Fetch real GFS / ECMWF IFS / AIFS stratospheric grids via byte-range GRIB2.

Writes data/v14_data.json for pv-maps embed (build_v190.py).
"""
from __future__ import annotations

import base64
import json
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from lib import common as C
from lib.cycles import CT, candidate_cycles, now_ct, run_key

G = C.G
OUT_NAME = "v14_data.json"

FORECAST_HOURS = list(range(0, 241, 24))
LEVELS = (10, 50)

# Target compact grids (pole-to-pole, matches v1.8 parseMapBlob)
LAT2 = np.arange(90, -91, -2, dtype=np.float64)   # 90..-90, 91
LON2 = np.arange(0, 360, 2, dtype=np.float64)    # 0..358, 180
LAT4 = np.arange(90, -91, -4, dtype=np.float64)  # 90..-90, 46
LON4 = np.arange(0, 360, 4, dtype=np.float64)    # 0..356, 90
LAT1 = np.arange(90, -90.1, -1, dtype=np.float64)  # 90..-90, 181
LON1 = np.arange(0, 360, 1, dtype=np.float64)    # 0..359, 360
assert LAT2.size == 91 and LON2.size == 180
assert LAT4.size == 46 and LON4.size == 90
assert LAT1.size == 181 and LON1.size == 360

IFS_RUNS = candidate_cycles("ifs", max_cycles=2)
AIFS_RUNS = candidate_cycles("aifs", max_cycles=4)


def gfs_runs_for_fetch(out_dir: Path) -> list[tuple[str, str]]:
    """Prefer GFS cycle from gfs_snapshot.json (wind) so header and maps align."""
    pref: tuple[str, str] | None = None
    snap = out_dir / "gfs_snapshot.json"
    if snap.exists():
        j = json.loads(snap.read_text())
        cy = j.get("cycle", {})
        d, h = cy.get("date"), cy.get("hour_utc")
        if d and h is not None:
            pref = (str(d), str(int(h)).zfill(2))
    cands = candidate_cycles("gfs", max_cycles=4)
    if pref:
        rest = [x for x in cands if x != pref]
        return [pref] + rest[:3]
    return cands


def run_is_complete(run: dict, hours: list[int], levels: tuple[int, ...]) -> bool:
    lvls = run.get("levels", {})
    for lev in levels:
        key = str(lev)
        if key not in lvls:
            return False
        for h in hours:
            if str(h) not in lvls[key]:
                return False
    return True


def prune_incomplete_runs(models: dict, hours: list[int], levels: tuple[int, ...]) -> dict[str, list[str]]:
    kept: dict[str, list[str]] = {}
    for m, md in models.items():
        to_del = [
            rk for rk, run in md.get("runs", {}).items()
            if not run_is_complete(run, hours, levels)
        ]
        for rk in to_del:
            del md["runs"][rk]
        kept[m] = sorted(md.get("runs", {}).keys())
    return kept

GFS_VARS = {"tmp": "TMP", "hgt": "HGT", "u": "UGRD", "v": "VGRD"}
ECMWF_VARS = {"tmp": "t", "hgt": "gh", "u": "u", "v": "v"}

GFS_BASE = C.GFS_BASE
ECMWF_HOSTS = list(C.ECMWF_HOSTS)
INDEX_WORKERS = 16
FIELD_WORKERS = 14

fetch_bytes = C.fetch_bytes
head_length = C.head_length
parse_gfs_idx = C.parse_gfs_idx
parse_ecmwf_index = C.parse_ecmwf_index
range_bytes = C.range_bytes


# ---------------------------------------------------------------------------
# GRIB decode + grid resampling
# ---------------------------------------------------------------------------
decode_grib_message = C.decode_grib_message
zonal_mean_at_lat = C.zonal_mean_at_lat


def lon_0360(lons: np.ndarray) -> np.ndarray:
    return np.mod(np.asarray(lons, dtype=np.float64), 360.0)


def nearest_indices(native: np.ndarray, target: np.ndarray, periodic: bool = False) -> np.ndarray:
    native = np.asarray(native, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    if periodic:
        # circular distance on [0, 360)
        # dist = min(|a-b|, 360-|a-b|)
        d = np.abs(native[None, :] - target[:, None])
        d = np.minimum(d, 360.0 - d)
        return np.argmin(d, axis=1)
    return np.argmin(np.abs(native[None, :] - target[:, None]), axis=1)


def resample(field: np.ndarray, lats: np.ndarray, lons: np.ndarray, t_lats: np.ndarray, t_lons: np.ndarray) -> np.ndarray:
    lons = lon_0360(lons)
    i_lat = nearest_indices(lats, t_lats, periodic=False)
    i_lon = nearest_indices(lons, t_lons, periodic=True)
    lat_err = float(np.max(np.abs(lats[i_lat] - t_lats)))
    raw_lon = lons[i_lon]
    lon_err = float(np.max(np.abs(((raw_lon - t_lons + 180.0) % 360.0) - 180.0)))
    if lat_err > 0.51 or lon_err > 0.51:
        raise RuntimeError(f"Grid mismatch lat_err={lat_err:.3f} lon_err={lon_err:.3f} "
                           f"native lat[{lats[0]:.2f}..{lats[-1]:.2f}] n={lats.size} "
                           f"lon[{lons[0]:.2f}..{lons[-1]:.2f}] n={lons.size}")
    return field[np.ix_(i_lat, i_lon)].astype(np.float64, copy=False)


def polar_cap_min(field: np.ndarray, lats: np.ndarray, lat_min: float = 60.0) -> float:
    mask = lats >= lat_min
    if not np.any(mask):
        raise RuntimeError(f"No latitudes >= {lat_min}")
    return float(np.min(field[mask, :]))


def to_celsius(tmp: np.ndarray, units: str) -> np.ndarray:
    """Convert temperature to °C. Kelvin if units say so, or if values look like K."""
    u = (units or "").lower()
    if "kelvin" in u or u == "k":
        return tmp - 273.15
    # If already °C, typical stratospheric values are -90..10. Kelvin is ~180..270.
    if float(np.nanmedian(tmp)) > 100.0:
        return tmp - 273.15
    return tmp


def to_gpm(hgt: np.ndarray, units: str, short_name: str) -> np.ndarray:
    """Return geopotential height in gpm (≈ metres). Convert z (m²/s²) if needed."""
    u = (units or "").lower()
    sn = (short_name or "").lower()
    if "m**2" in u or "m2" in u.replace(" ", "") or "m²" in u or sn in {"z", "fi"}:
        return hgt / G
    # 10 hPa height is ~30,000 gpm; geopotential z is ~300,000 m²/s².
    med = float(np.nanmedian(hgt))
    if med > 80_000:
        return hgt / G
    return hgt


# ---------------------------------------------------------------------------
# Packing
# ---------------------------------------------------------------------------
def pack_uint8(grid: np.ndarray) -> dict:
    g = np.asarray(grid, dtype=np.float64)
    vmin = float(np.min(g))
    vmax = float(np.max(g))
    if not np.isfinite(vmin) or not np.isfinite(vmax):
        raise RuntimeError("Non-finite values in field")
    if vmax > vmin:
        q = np.clip(np.rint((g - vmin) / (vmax - vmin) * 255.0), 0, 255).astype(np.uint8)
    else:
        q = np.zeros(g.shape, dtype=np.uint8)
    return {
        "min": round(vmin, 4),
        "max": round(vmax, 4),
        "q": b64_zlib(q),
    }


def pack_int8(grid: np.ndarray, scale: float = 1.0) -> dict:
    g = np.asarray(grid, dtype=np.float64)
    q = np.clip(np.rint(g / scale), -127, 127).astype(np.int8)
    n_clamp = int(np.sum(np.abs(g / scale) > 127.0))
    out = {"q": b64_zlib(q)}
    if n_clamp:
        out["clamped"] = n_clamp
    return out


def b64_zlib(arr: np.ndarray) -> str:
    return base64.b64encode(zlib.compress(arr.tobytes(), 9)).decode("ascii")


# ---------------------------------------------------------------------------
# URL builders
# ---------------------------------------------------------------------------
def gfs_urls(date: str, cycle: str, hour: int) -> tuple[str, str]:
    prefix = f"{GFS_BASE}/gfs.{date}/{cycle}/atmos/gfs.t{cycle}z.pgrb2.1p00.f{hour:03d}"
    return prefix, prefix + ".idx"


def ecmwf_urls(model: str, date: str, cycle: str, hour: int, host: str) -> tuple[str, str]:
    # model: "ifs" or "aifs-single"
    mid = f"{model}/0p25/oper"
    fname = f"{date}{cycle}0000-{hour}h-oper-fc.grib2"
    base = f"{host}/{date}/{cycle}z/{mid}/{fname}"
    return base, base.replace(".grib2", ".index")


# ---------------------------------------------------------------------------
# Fetch one index / one field
# ---------------------------------------------------------------------------
def fetch_gfs_index(date: str, cycle: str, hour: int) -> tuple[str, list[dict]]:
    grib_url, idx_url = gfs_urls(date, cycle, hour)
    text = fetch_bytes(idx_url).decode("utf-8", "replace")
    return grib_url, parse_gfs_idx(text)


def fetch_ecmwf_index(model: str, date: str, cycle: str, hour: int) -> tuple[str, list[dict]]:
    last_err: Exception | None = None
    for host in ECMWF_HOSTS:
        grib_url, idx_url = ecmwf_urls(model, date, cycle, hour, host)
        try:
            text = fetch_bytes(idx_url).decode("utf-8", "replace")
            recs = parse_ecmwf_index(text)
            if not recs:
                raise RuntimeError(f"Empty index {idx_url}")
            return grib_url, recs
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"No ECMWF index for {model} {date} {cycle}z f{hour}: {last_err}")


def gfs_locate(idx: list[dict], varname: str, level_hpa: int, grib_url: str) -> tuple[int, int]:
    level = f"{level_hpa} mb"
    matches = [r for r in idx if r["var"] == varname and r["level"] == level]
    if not matches:
        raise RuntimeError(f"No {varname} {level} in {grib_url}.idx")
    rec = matches[0]
    end = rec["end"]
    if end is None:
        end = head_length(grib_url) - 1
    return rec["start"], end


def ecmwf_locate(recs: list[dict], param: str, level_hpa: int, grib_url: str) -> tuple[int, int]:
    wanted = str(level_hpa)
    matches = [
        r for r in recs
        if r.get("param") == param
        and r.get("levtype") == "pl"
        and str(r.get("levelist")) == wanted
    ]
    if not matches:
        raise RuntimeError(f"No {param} pl {wanted} in {grib_url}.index")
    rec = matches[0]
    start = int(rec["_offset"])
    end = start + int(rec["_length"]) - 1
    return start, end


# ---------------------------------------------------------------------------
# Per-slice worker: one (model, run, hour, level) = 4 variables
# ---------------------------------------------------------------------------
def process_slice(job: dict) -> dict:
    """Fetch 4 variables for one slice, resample, pack, return compact payload."""
    model = job["model"]  # gfs / ifs / aifs
    date = job["date"]
    cycle = job["cycle"]
    hour = job["hour"]
    level = job["level"]
    grib_url = job["grib_url"]
    index = job["index"]

    arrays: dict[str, np.ndarray] = {}
    lats = lons = None
    units_tmp = units_hgt = sn_hgt = ""
    native_shape = None

    var_map = GFS_VARS if model == "gfs" else ECMWF_VARS
    for key, remote_name in var_map.items():
        if model == "gfs":
            start, end = gfs_locate(index, remote_name, level, grib_url)
        else:
            start, end = ecmwf_locate(index, remote_name, level, grib_url)
        raw = range_bytes(grib_url, start, end)
        field, flats, flons, meta = decode_grib_message(raw)
        if lats is None:
            lats, lons = flats, flons
            native_shape = [int(field.shape[0]), int(field.shape[1])]
        if key == "tmp":
            units_tmp = meta.get("units", "")
            field = to_celsius(field, units_tmp)
        elif key == "hgt":
            units_hgt = meta.get("units", "")
            sn_hgt = meta.get("shortName", "")
            field = to_gpm(field, units_hgt, sn_hgt)
        arrays[key] = field

    assert lats is not None and lons is not None
    u = arrays["u"]
    v = arrays["v"]
    wspd = np.sqrt(u * u + v * v)

    u60 = zonal_mean_at_lat(u, lats, 60.0)
    tmin = polar_cap_min(arrays["tmp"], lats, 60.0)

    tmp1 = resample(arrays["tmp"], lats, lons, LAT1, LON1)
    tmp2 = resample(arrays["tmp"], lats, lons, LAT2, LON2)
    hgt2 = resample(arrays["hgt"], lats, lons, LAT2, LON2)
    ws2 = resample(wspd, lats, lons, LAT2, LON2)
    u4 = resample(u, lats, lons, LAT4, LON4)
    v4 = resample(v, lats, lons, LAT4, LON4)

    packed = {
        "tmp1": pack_uint8(tmp1),
        "tmp": pack_uint8(tmp2),
        "hgt": pack_uint8(hgt2),
        "wspd": pack_uint8(ws2),
        "u": pack_int8(u4, 1.0),
        "v": pack_int8(v4, 1.0),
        "u60n_ms": round(u60, 3),
        "tmin_cap_c": round(tmin, 3),
    }
    return {
        "ok": True,
        "model": model,
        "date": date,
        "cycle": cycle,
        "hour": hour,
        "level": level,
        "packed": packed,
        "native_shape": native_shape,
        "units_tmp": units_tmp,
        "units_hgt": units_hgt,
        "shortName_hgt": sn_hgt,
        "native_lat0": float(lats[0]),
        "native_latN": float(lats[-1]),
        "native_lon0": float(lons[0]),
        "native_lonN": float(lons[-1]),
    }


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------
def empty_model(label: str, native: str, source: str) -> dict:
    return {"label": label, "native_grid": native, "source": source, "runs": {}}


def assemble(results: list[dict], missing: list[dict], elapsed: float, fetch_ts: datetime) -> dict:
    models = {
        "gfs": empty_model(
            "NOAA GFS 1.0° Open Data",
            "1.0° global (360×181, 90°N–90°S, 0–359°E)",
            "AWS Open Data noaa-gfs-bdp-pds, pgrb2.1p00 + .idx byte-range",
        ),
        "ifs": empty_model(
            "ECMWF IFS 0.25° Open Data",
            "0.25° global (1440×721)",
            "ECMWF Open Data (data.ecmwf.int / ecmwf-forecasts S3), .index + byte-range; params t/gh/u/v",
        ),
        "aifs": empty_model(
            "ECMWF AIFS Single 0.25° Open Data",
            "0.25° global (1440×721)",
            "ECMWF Open Data aifs-single (data.ecmwf.int / ecmwf-forecasts S3), .index + byte-range; params t/gh/u/v",
        ),
    }

    units_notes: dict[str, dict] = {}
    for res in results:
        m = res["model"]
        rk = run_key(res["date"], res["cycle"])
        runs = models[m]["runs"]
        if rk not in runs:
            init = datetime.strptime(res["date"] + res["cycle"], "%Y%m%d%H").replace(tzinfo=timezone.utc)
            runs[rk] = {
                "date": res["date"],
                "cycle": res["cycle"],
                "init_utc": init.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "init_ct": init.astimezone(CT).strftime("%Y-%m-%d %H:%M CT"),
                "levels": {},
            }
        levels = runs[rk]["levels"]
        lv = str(res["level"])
        if lv not in levels:
            levels[lv] = {}
        levels[lv][str(res["hour"])] = res["packed"]
        units_notes[m] = {
            "tmp_units_native": res.get("units_tmp"),
            "hgt_units_native": res.get("units_hgt"),
            "hgt_shortName": res.get("shortName_hgt"),
            "native_shape": res.get("native_shape"),
            "native_lat_range": [res.get("native_lat0"), res.get("native_latN")],
            "native_lon_range": [res.get("native_lon0"), res.get("native_lonN")],
        }

    # Attach unit notes once per model
    for m, note in units_notes.items():
        models[m]["decode"] = note

    prune_incomplete_runs(models, FORECAST_HOURS, LEVELS)
    if not models["gfs"]["runs"]:
        raise RuntimeError("No complete GFS map run after pruning incomplete slices")

    # Sanity: f0 10 hPa U60 and polar-cap min T for each run
    sanity: dict[str, Any] = {}
    for mname, m in models.items():
        for rk, run in m["runs"].items():
            sl = run.get("levels", {}).get("10", {}).get("0")
            if not sl:
                continue
            sanity[f"{mname}_{rk}"] = {
                "u60n_10hpa_f0_ms": sl["u60n_ms"],
                "tmin_cap60_10hpa_f0_c": sl["tmin_cap_c"],
            }

    payload = {
        "title": "Polar Vortex Explorer v1.9 multi-model maps",
        "fetched_at_ct": fetch_ts.strftime("%Y-%m-%d %H:%M:%S CT"),
        "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "elapsed_s": round(elapsed, 1),
        "note": (
            "All fields are real public open-data GRIB2 slices fetched with HTTP byte ranges "
            "(never a full global file). Temperature is °C, geopotential height is gpm (≈ m), "
            "winds are m/s. Temp/height anomalies are not stored — compute in JS as "
            "field[lat, lon] - mean(field[lat, :]). Packed uint8 (tmp/hgt/wspd at 2°) uses "
            "per-field min/max; u/v at 4° are int8 at 1 m/s. Arrays are zlib+base64."
        ),
        "grid": {
            "hires": {
                "lats": LAT2.round(1).tolist(),
                "lons": LON2.round(1).tolist(),
                "shape": [91, 180],
                "step_deg": 2,
                "fields": ["tmp", "hgt", "wspd"],
                "pack": "uint8 min-max, zlib+base64",
                "units": {"tmp": "degC", "hgt": "gpm", "wspd": "m/s"},
            },
            "wind": {
                "lats": LAT4.round(1).tolist(),
                "lons": LON4.round(1).tolist(),
                "shape": [46, 90],
                "step_deg": 4,
                "fields": ["u", "v"],
                "pack": "int8 scale=1 m/s, zlib+base64, clamped -127..127",
                "units": {"u": "m/s", "v": "m/s"},
            },
        },
        "hours": FORECAST_HOURS,
        "levels_hpa": list(LEVELS),
        "models": models,
        "sanity": sanity,
        "missing": missing,
    }
    return payload


# ---------------------------------------------------------------------------
# Index preflight
# ---------------------------------------------------------------------------
def preflight_indexes(plan: list[dict]) -> tuple[list[dict], list[dict]]:
    """plan items: {model, date, cycle, hour, ecmwf_model?} — attach grib_url+index or missing."""
    ready: list[dict] = []
    missing: list[dict] = []

    def one(item: dict) -> tuple[dict, dict | None]:
        model = item["model"]
        date, cycle, hour = item["date"], item["cycle"], item["hour"]
        try:
            if model == "gfs":
                grib_url, index = fetch_gfs_index(date, cycle, hour)
            else:
                grib_url, index = fetch_ecmwf_index(item["ecmwf_model"], date, cycle, hour)
            out = dict(item)
            out["grib_url"] = grib_url
            out["index"] = index
            return out, None
        except Exception as e:
            err = {
                "stage": "index",
                "model": model,
                "run": run_key(date, cycle),
                "hour": hour,
                "error": str(e),
            }
            return item, err

    with ThreadPoolExecutor(max_workers=INDEX_WORKERS) as ex:
        futs = [ex.submit(one, item) for item in plan]
        done = 0
        for fut in as_completed(futs):
            item, err = fut.result()
            done += 1
            if err:
                missing.append(err)
                print(f"  INDEX FAIL {err['model']} {err['run']} f{err['hour']}: {err['error']}")
            else:
                ready.append(item)
            if done % 10 == 0 or done == len(plan):
                print(f"  indexes {done}/{len(plan)} ({len(ready)} ok, {len(missing)} fail)")
    return ready, missing


def main(out_dir: Path, manifest: dict) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    fetch_ts = now_ct()
    print(f"Polar Vortex Explorer maps fetch starting {fetch_ts.strftime('%Y-%m-%d %H:%M:%S CT')}")

    gfs_runs = gfs_runs_for_fetch(out_dir)
    plan: list[dict] = []
    for date, cyc in gfs_runs:
        for h in FORECAST_HOURS:
            plan.append({"model": "gfs", "date": date, "cycle": cyc, "hour": h})
    for date, cyc in IFS_RUNS:
        for h in FORECAST_HOURS:
            plan.append({"model": "ifs", "date": date, "cycle": cyc, "hour": h, "ecmwf_model": "ifs"})
    for date, cyc in AIFS_RUNS:
        for h in FORECAST_HOURS:
            plan.append({"model": "aifs", "date": date, "cycle": cyc, "hour": h, "ecmwf_model": "aifs-single"})

    n_slices = len(plan) * len(LEVELS)
    print(f"Planned {len(plan)} indexes, {n_slices} slices "
          f"(GFS {len(gfs_runs)} runs, IFS {len(IFS_RUNS)} runs, AIFS {len(AIFS_RUNS)} runs; "
          f"hours={FORECAST_HOURS}; levels={list(LEVELS)}; vars=tmp,hgt,u,v)")

    print("Phase 1 — fetching .idx / .index files (byte-range maps only)...")
    ready, missing = preflight_indexes(plan)

    # Expand to per-level jobs
    jobs: list[dict] = []
    for item in ready:
        for level in LEVELS:
            jobs.append({**item, "level": level})

    print(f"Phase 2 — fetching {len(jobs)} slices (4 variables each, Range requests only)...")
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=FIELD_WORKERS) as ex:
        futs = {ex.submit(process_slice, job): job for job in jobs}
        done = 0
        for fut in as_completed(futs):
            job = futs[fut]
            done += 1
            label = f"{job['model']} {run_key(job['date'], job['cycle'])} f{job['hour']} {job['level']}hPa"
            try:
                res = fut.result()
                results.append(res)
                extra = f"U60={res['packed']['u60n_ms']:.2f} m/s  Tmin={res['packed']['tmin_cap_c']:.1f}°C"
                if done % 8 == 0 or done == len(jobs) or (job["hour"] == 0 and job["level"] == 10):
                    print(f"  {done}/{len(jobs)} OK {label}  {extra}")
            except Exception as e:
                err = {
                    "stage": "field",
                    "model": job["model"],
                    "run": run_key(job["date"], job["cycle"]),
                    "hour": job["hour"],
                    "level": job["level"],
                    "error": str(e),
                }
                missing.append(err)
                print(f"  {done}/{len(jobs)} FAIL {label}: {e}")

    elapsed = time.time() - t0
    payload = assemble(results, missing, elapsed, fetch_ts)
    out_path = out_dir / OUT_NAME
    out_path.write_text(json.dumps(payload, separators=(",", ":")))
    size = out_path.stat().st_size
    print(f"\nWrote {out_path} ({size} bytes, {size/1e6:.3f} MB) in {elapsed:.1f}s")
    print(f"Succeeded slices: {len(results)} / {n_slices}   missing: {len(missing)}")

    cycles_summary = {
        m: sorted(payload["models"][m]["runs"].keys()) for m in ("gfs", "ifs", "aifs")
    }
    info = {
        "file": OUT_NAME,
        "cycles": cycles_summary,
        "cycles_actual": True,
        "elapsed_s": round(elapsed, 1),
        "slices_ok": len(results),
        "slices_total": n_slices,
        "gfs_preferred": run_key(*gfs_runs[0]) if gfs_runs else None,
    }
    manifest["datasets"][OUT_NAME] = info
    if not results:
        raise RuntimeError("No map slices succeeded")
    return info


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[1]
    mf: dict = {"datasets": {}}
    main(repo / "data", mf)

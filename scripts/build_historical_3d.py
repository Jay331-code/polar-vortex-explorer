#!/usr/bin/env python3
"""Pre-bake real NCEP/NCAR Reanalysis 1 daily fields for Historical 3D playback.

Every grid value is a quantized sample of NOAA PSL OPeNDAP daily averages.
Nothing is interpolated in time, filled with climatology, or synthesized.

Source files (THREDDS OPeNDAP ASCII subsets):
  https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis.dailyavgs/pressure/hgt.YYYY.nc
  https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis.dailyavgs/pressure/air.YYYY.nc

Levels: 10 hPa (index 16) geopotential height and temperature, 850 hPa (index 2) temperature.
Grid: 2.5° global, 73 latitudes (90°N..90°S) by 144 longitudes (0..357.5°E).
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "historical-3d"
CACHE = ROOT / ".hist_cache" / "hist3d"
CATALOG_JS = ROOT / "scripts" / "patches" / "hist3d_catalog.json"

EPOCH = datetime(1800, 1, 1)
NLAT = 73
NLON = 144
UA = "PolarVortexExplorer/1.11.0 (historical 3d; open-data OPeNDAP)"
BASE = (
    "https://psl.noaa.gov/thredds/dodsC/Datasets/"
    "ncep.reanalysis.dailyavgs/pressure/{var}.{year}.nc.ascii"
)
SOURCE_PAGE = "https://psl.noaa.gov/data/gridded/data.ncep.reanalysis.html"
RETRIES = 5
TIMEOUT = 180

# level index checked against the file's level coordinate on every request
LEVELS = {
    "hgt10": ("hgt", 16, 10.0),
    "t10": ("air", 16, 10.0),
    "t850": ("air", 2, 850.0),
}

EVENTS = [
    {
        "id": "uri-2021",
        "title": "Jan 2021 SSW and Winter Storm Uri",
        "short": "Jan 2021 Uri",
        "menu": "Jan 2021 · SSW & Winter Storm Uri",
        "start": "2020-12-28",
        "end": "2021-02-21",
        "peak": "2021-01-15",
        "summary": (
            "Major sudden stratospheric warming. The 10 hPa 60°N wind reversed on "
            "Jan 5, 2021 and reached its easterly peak on Jan 15, 2021. "
            "Winter Storm Uri froze Texas from Feb 13 to Feb 17, 2021."
        ),
        "phases": [
            {"start": "2020-12-28", "end": "2021-01-04", "label": "Pre-warming"},
            {"start": "2021-01-05", "end": "2021-01-19", "label": "SSW onset and reversal"},
            {"start": "2021-01-20", "end": "2021-02-12", "label": "Downstream cold"},
            {"start": "2021-02-13", "end": "2021-02-17", "label": "Texas freeze"},
            {"start": "2021-02-18", "end": "2021-02-21", "label": "Recovery"},
        ],
    },
    {
        "id": "ssw-2019",
        "title": "Jan 2019 SSW and Midwest Freeze",
        "short": "Jan 2019",
        "menu": "Jan 2019 · SSW & Midwest Freeze",
        "start": "2018-12-22",
        "end": "2019-02-04",
        "peak": "2019-01-10",
        "summary": (
            "Major sudden stratospheric warming. The 10 hPa 60°N wind reversed on "
            "Jan 2, 2019, peaked easterly on Jan 10, 2019, and the Midwest freeze "
            "followed in late January."
        ),
        "phases": [
            {"start": "2018-12-22", "end": "2019-01-01", "label": "Pre-warming"},
            {"start": "2019-01-02", "end": "2019-01-16", "label": "SSW reversal"},
            {"start": "2019-01-17", "end": "2019-02-04", "label": "Midwest cold"},
        ],
    },
    {
        "id": "beast-2018",
        "title": "Feb 2018 Beast from the East Split",
        "short": "Feb 2018 split",
        "menu": "Feb 2018 · Beast from the East Split",
        "start": "2018-01-28",
        "end": "2018-03-13",
        "peak": "2018-02-14",
        "summary": (
            "Vortex-split sudden stratospheric warming. The 10 hPa 60°N wind reversed "
            "on Feb 12, 2018 and reached −23 m/s on Feb 14, 2018. The Beast from "
            "the East followed in late February and early March."
        ),
        "phases": [
            {"start": "2018-01-28", "end": "2018-02-11", "label": "Pre-warming"},
            {"start": "2018-02-12", "end": "2018-02-22", "label": "Vortex split"},
            {"start": "2018-02-23", "end": "2018-03-13", "label": "Beast from the East"},
        ],
    },
    {
        "id": "pv-2014",
        "title": "Jan 2014 Polar Vortex Outbreak",
        "short": "Jan 2014",
        "menu": "Jan 2014 · Polar Vortex Outbreak",
        "start": "2013-12-20",
        "end": "2014-02-02",
        "peak": "2014-01-07",
        "summary": (
            "Displaced polar vortex and the early-January 2014 North American cold outbreak. "
            "The 10 hPa 60°N zonal wind stayed westerly in this window; the cold came from "
            "the vortex shifting off the pole, which the height and temperature fields show."
        ),
        "phases": [
            {"start": "2013-12-20", "end": "2014-01-02", "label": "Pre-outbreak"},
            {"start": "2014-01-03", "end": "2014-01-12", "label": "Vortex displacement"},
            {"start": "2014-01-13", "end": "2014-02-02", "label": "Aftermath"},
        ],
    },
    {
        "id": "ssw-2009",
        "title": "Jan 2009 Record SSW Split",
        "short": "Jan 2009 split",
        "menu": "Jan 2009 · Record SSW Split",
        "start": "2009-01-08",
        "end": "2009-02-21",
        "peak": "2009-01-29",
        "summary": (
            "Record vortex-split sudden stratospheric warming. The 10 hPa 60°N wind "
            "reversed on Jan 24, 2009 and reached −29 m/s on Jan 29, 2009."
        ),
        "phases": [
            {"start": "2009-01-08", "end": "2009-01-23", "label": "Pre-warming"},
            {"start": "2009-01-24", "end": "2009-02-08", "label": "Record split"},
            {"start": "2009-02-09", "end": "2009-02-21", "label": "Downstream"},
        ],
    },
    {
        "id": "arctic-1985",
        "title": "Jan 1985 Arctic Outbreak",
        "short": "Jan 1985",
        "menu": "Jan 1985 · Arctic Outbreak",
        "start": "1984-12-28",
        "end": "1985-02-10",
        "peak": "1985-01-20",
        "summary": (
            "Jan 1985 Arctic outbreak over North America. A brief 10 hPa 60°N "
            "reversal occurred on Jan 2–6, 1985; the severe surface cold followed around Jan 20, 1985."
        ),
        "phases": [
            {"start": "1984-12-28", "end": "1985-01-01", "label": "Pre-event"},
            {"start": "1985-01-02", "end": "1985-01-06", "label": "Brief reversal"},
            {"start": "1985-01-07", "end": "1985-01-25", "label": "Arctic outbreak"},
            {"start": "1985-01-26", "end": "1985-02-10", "label": "Recovery"},
        ],
    },
    {
        "id": "arctic-1989",
        "title": "Feb 1989 Arctic Outbreak",
        "short": "Feb 1989",
        "menu": "Feb 1989 · Arctic Outbreak",
        "start": "1989-01-18",
        "end": "1989-03-03",
        "peak": "1989-02-25",
        "summary": (
            "Feb 1989 Arctic outbreak, then a 10 hPa 60°N wind reversal on "
            "Feb 22, 1989 that peaked easterly on Feb 25, 1989."
        ),
        "phases": [
            {"start": "1989-01-18", "end": "1989-02-04", "label": "Cold outbreak"},
            {"start": "1989-02-05", "end": "1989-02-21", "label": "Pre-warming"},
            {"start": "1989-02-22", "end": "1989-03-03", "label": "SSW reversal"},
        ],
    },
    {
        "id": "ssw-2006",
        "title": "Jan 2006 Major SSW",
        "short": "Jan 2006",
        "menu": "Jan 2006 · Major SSW",
        "start": "2006-01-01",
        "end": "2006-02-14",
        "peak": "2006-01-26",
        "summary": (
            "Major sudden stratospheric warming. The 10 hPa 60°N wind reversed on "
            "Jan 21, 2006 and reached −22 m/s on Jan 26, 2006."
        ),
        "phases": [
            {"start": "2006-01-01", "end": "2006-01-20", "label": "Pre-warming"},
            {"start": "2006-01-21", "end": "2006-02-07", "label": "Major SSW"},
            {"start": "2006-02-08", "end": "2006-02-14", "label": "Downstream"},
        ],
    },
]


def parse_ymd(s: str) -> date:
    y, m, d = (int(p) for p in s.split("-"))
    return date(y, m, d)


def ymd(d: date) -> str:
    return d.isoformat()


def daterange(start: date, end: date) -> list[date]:
    out = []
    d = start
    while d <= end:
        out.append(d)
        d += timedelta(days=1)
    return out


def assert_windows() -> None:
    for ev in EVENTS:
        days = daterange(parse_ymd(ev["start"]), parse_ymd(ev["end"]))
        n = len(days)
        if not 30 <= n <= 60:
            raise SystemExit(f"{ev['id']}: {n} days is outside 30–60")
        peak = parse_ymd(ev["peak"])
        if peak < days[0] or peak > days[-1]:
            raise SystemExit(f"{ev['id']}: peak {ev['peak']} outside window")
        covered = []
        for ph in ev["phases"]:
            a, b = parse_ymd(ph["start"]), parse_ymd(ph["end"])
            if a < days[0] or b > days[-1] or a > b:
                raise SystemExit(f"{ev['id']}: bad phase {ph}")
            covered.extend(daterange(a, b))
        if [ymd(d) for d in covered] != [ymd(d) for d in days]:
            raise SystemExit(f"{ev['id']}: phases do not cover every day exactly once")


def fetch_text(url: str) -> str:
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.read().decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
            time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Failed GET {url}: {last}")


def _map_values(text: str, var: str, name: str) -> list[float]:
    m = re.search(rf"{re.escape(var)}\.{name}\[\d+\]\s*\n", text)
    if not m:
        raise RuntimeError(f"Missing {var}.{name} map")
    lines = []
    for line in text[m.end() :].splitlines():
        if not line.strip():
            break
        if re.match(rf"{re.escape(var)}\.", line):
            break
        lines.append(line)
    vals = []
    for tok in ",".join(lines).split(","):
        tok = tok.strip()
        if tok:
            vals.append(float(tok))
    if not vals:
        raise RuntimeError(f"Empty {var}.{name} map")
    return vals


def parse_grid(text: str, var: str, ntime: int, expect_level: float) -> tuple[np.ndarray, list[date]]:
    header = re.search(
        rf"{re.escape(var)}\.{re.escape(var)}\[(\d+)\]\[(\d+)\]\[(\d+)\]\[(\d+)\]",
        text,
    )
    if not header:
        raise RuntimeError(f"Missing {var} array header")
    nt, nz, nlat, nlon = (int(header.group(i)) for i in range(1, 5))
    if (nt, nz, nlat, nlon) != (ntime, 1, NLAT, NLON):
        raise RuntimeError(f"{var}: shape {(nt, nz, nlat, nlon)} != {(ntime, 1, NLAT, NLON)}")

    levels = _map_values(text, var, "level")
    lats = _map_values(text, var, "lat")
    lons = _map_values(text, var, "lon")
    times = _map_values(text, var, "time")
    if len(levels) != 1 or abs(levels[0] - expect_level) > 1e-3:
        raise RuntimeError(f"{var}: level {levels} is not {expect_level} hPa")
    if len(lats) != NLAT or abs(lats[0] - 90.0) > 1e-3 or abs(lats[-1] + 90.0) > 1e-3:
        raise RuntimeError(f"{var}: unexpected latitudes {lats[:3]} ... {lats[-3:]}")
    if any(abs((lats[i] - (90.0 - 2.5 * i))) > 1e-3 for i in range(NLAT)):
        raise RuntimeError(f"{var}: latitude axis is not 90..-90 by 2.5")
    if len(lons) != NLON or abs(lons[0]) > 1e-3 or abs(lons[1] - 2.5) > 1e-3:
        raise RuntimeError(f"{var}: unexpected longitudes")
    if len(times) != ntime:
        raise RuntimeError(f"{var}: time axis length {len(times)} != {ntime}")

    body = text[header.end() :]
    stop = body.find(f"{var}.time")
    if stop >= 0:
        body = body[:stop]
    data = np.empty((ntime, NLAT, NLON), dtype=np.float64)
    filled = np.zeros((ntime, NLAT), dtype=bool)
    row_re = re.compile(r"^\[(\d+)\]\[0\]\[(\d+)\],\s*(.*)$")
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = row_re.match(line)
        if not m:
            continue
        ti, yi = int(m.group(1)), int(m.group(2))
        parts = [p.strip() for p in m.group(3).split(",") if p.strip()]
        if len(parts) != NLON:
            raise RuntimeError(f"{var} t={ti} lat={yi}: expected {NLON} values, got {len(parts)}")
        if not (0 <= ti < ntime and 0 <= yi < NLAT):
            raise RuntimeError(f"{var}: row index {(ti, yi)} out of range")
        row = np.array([float(p) for p in parts], dtype=np.float64)
        if not np.isfinite(row).all():
            raise RuntimeError(f"{var} t={ti} lat={yi}: NaN or Inf")
        data[ti, yi, :] = row
        filled[ti, yi] = True
    if not filled.all():
        missing = int((~filled).sum())
        raise RuntimeError(f"{var}: {missing} grid rows missing from OPeNDAP ASCII")

    dates = []
    for hours in times:
        stamp = EPOCH + timedelta(hours=float(hours))
        if stamp.hour != 0 or stamp.minute or stamp.second:
            raise RuntimeError(f"{var}: unexpected time stamp {stamp.isoformat()} ({hours} h)")
        dates.append(stamp.date())
    return data, dates


def slice_url(var: str, year: int, t0: int, t1: int, level_index: int) -> str:
    query = f"{var}[{t0}:{t1}][{level_index}:{level_index}][0:{NLAT - 1}][0:{NLON - 1}]"
    return BASE.format(var=var, year=year) + "?" + query


def cache_paths(var: str, year: int, t0: int, t1: int, level_index: int) -> tuple[Path, Path]:
    stem = f"{var}_{year}_t{t0}-{t1}_L{level_index}"
    return CACHE / f"{stem}.npy", CACHE / f"{stem}.json"


def load_or_fetch(var: str, year: int, t0: int, t1: int, level: float, level_index: int) -> tuple[np.ndarray, list[str]]:
    CACHE.mkdir(parents=True, exist_ok=True)
    npy, meta = cache_paths(var, year, t0, t1, level_index)
    ntime = t1 - t0 + 1
    if npy.exists() and meta.exists():
        arr = np.load(npy)
        info = json.loads(meta.read_text())
        if arr.shape == (ntime, NLAT, NLON) and info.get("level") == level and len(info.get("dates", [])) == ntime:
            return arr, info["dates"]
    url = slice_url(var, year, t0, t1, level_index)
    print(f"  fetch {var} {year} days {t0}-{t1} level {level:g} hPa", flush=True)
    text = fetch_text(url)
    arr, dates = parse_grid(text, var, ntime, level)
    np.save(npy, arr.astype(np.float32))
    meta.write_text(json.dumps({"level": level, "dates": [ymd(d) for d in dates], "url": url}))
    return arr.astype(np.float32), [ymd(d) for d in dates]


def year_slices(days: list[date]) -> list[tuple[int, int, int, list[date]]]:
    """Group days into (year, t0, t1, days) OPeNDAP index ranges. t is yday-1."""
    groups: list[tuple[int, int, int, list[date]]] = []
    for d in days:
        t = d.timetuple().tm_yday - 1
        if groups and groups[-1][0] == d.year and groups[-1][2] == t - 1:
            y, t0, _, ds = groups[-1]
            groups[-1] = (y, t0, t, ds + [d])
        else:
            groups.append((d.year, t, t, [d]))
    return groups


def fetch_event_field(ev: dict, key: str) -> tuple[np.ndarray, list[str]]:
    var, level_index, level = LEVELS[key]
    days = daterange(parse_ymd(ev["start"]), parse_ymd(ev["end"]))
    chunks = []
    dates: list[str] = []
    for year, t0, t1, group in year_slices(days):
        arr, got = load_or_fetch(var, year, t0, t1, level, level_index)
        expect = [ymd(d) for d in group]
        if got != expect:
            raise RuntimeError(f"{ev['id']} {key} {year}: dates {got[0]}..{got[-1]} != {expect[0]}..{expect[-1]}")
        chunks.append(arr)
        dates.extend(got)
    out = np.concatenate(chunks, axis=0)
    if out.shape[0] != len(days):
        raise RuntimeError(f"{ev['id']} {key}: {out.shape[0]} frames != {len(days)} days")
    return out, dates


def quantize(arr: np.ndarray) -> tuple[np.ndarray, float, float, float]:
    """Linear uint8 quantization. The step is recorded so the client rebuilds each sample."""
    vmin = float(np.min(arr))
    vmax = float(np.max(arr))
    if not math.isfinite(vmin) or not math.isfinite(vmax):
        raise RuntimeError("non-finite field range")
    if vmax < vmin:
        raise RuntimeError("inverted field range")
    span = vmax - vmin
    scale = (span / 255.0) if span > 0 else 1.0
    q = np.rint((arr - vmin) / scale)
    q = np.clip(q, 0, 255).astype(np.uint8)
    recon = vmin + q.astype(np.float64) * scale
    err = float(np.max(np.abs(recon - arr)))
    if scale > 0 and err > scale * 0.51 + 1e-3:
        raise RuntimeError(f"quantization error {err} exceeds half-step {scale / 2}")
    return q, vmin, scale, err


def percentile(arr: np.ndarray, p: float) -> float:
    return float(np.percentile(arr, p))


def pack_event(ev: dict, fields: dict[str, np.ndarray], dates: list[str]) -> dict:
    order = ["hgt10", "t10", "t850"]
    encoded = {}
    planes = []
    for key in order:
        q, offset, scale, err = quantize(fields[key])
        encoded[key] = {
            "name": "Geopotential height" if key.startswith("hgt") else "Air temperature",
            "level_hpa": LEVELS[key][2],
            "units": "m" if key.startswith("hgt") else "K",
            "offset": offset,
            "scale": scale,
            "min": float(np.min(fields[key])),
            "max": float(np.max(fields[key])),
            "p01": percentile(fields[key], 1),
            "p99": percentile(fields[key], 99),
            "max_abs_quant_error": err,
            "opendap_var": LEVELS[key][0],
            "level_index": LEVELS[key][1],
        }
        planes.append(np.ascontiguousarray(q))
    # Field-major: all frames of hgt10, then t10, then t850. Each frame is C-order lat × lon.
    raw = b"".join(p.tobytes() for p in planes)
    payload = base64.b64encode(gzip.compress(raw, compresslevel=9)).decode("ascii")
    years = sorted({d[:4] for d in dates})
    files = []
    for year in years:
        files.append(f"hgt.{year}.nc")
        files.append(f"air.{year}.nc")
    return {
        "id": ev["id"],
        "version": "1.11.0",
        "title": ev["title"],
        "short": ev["short"],
        "summary": ev["summary"],
        "start": ev["start"],
        "end": ev["end"],
        "peak": ev["peak"],
        "n_days": len(dates),
        "dates": dates,
        "phases": ev["phases"],
        "grid": {
            "lat0": 90.0,
            "dlat": -2.5,
            "nlat": NLAT,
            "lon0": 0.0,
            "dlon": 2.5,
            "nlon": NLON,
            "description": "NCEP/NCAR Reanalysis 1 2.5° global grid, latitude from 90°N to 90°S",
        },
        "fields": encoded,
        "order": order,
        "layout": "field-major C-order uint8 frames: for each field in order, for each date, nlat*nlon samples",
        "encoding": "gzip+base64 of uint8",
        "source": {
            "dataset": "NCEP/NCAR Reanalysis 1",
            "provider": "NOAA Physical Sciences Laboratory",
            "access": "OPeNDAP THREDDS daily averages",
            "base": "https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis.dailyavgs/pressure/",
            "page": SOURCE_PAGE,
            "files": files,
            "cadence": "daily mean",
            "fetched_by": UA,
            "note": (
                "Every grid value is a linearly quantized sample of the real daily-mean "
                "reanalysis field. No values were interpolated across missing data, "
                "replaced with climatology, or synthesized."
            ),
        },
        "payload": payload,
    }


def physical_checks(ev: dict, fields: dict[str, np.ndarray]) -> None:
    h = fields["hgt10"]
    t10 = fields["t10"]
    t850 = fields["t850"]
    if np.any(h < 20000) or np.any(h > 40000):
        raise RuntimeError(f"{ev['id']}: 10 hPa height outside 20–40 km ({h.min():.0f}..{h.max():.0f} m)")
    if np.any(t10 < 160) or np.any(t10 > 320):
        raise RuntimeError(f"{ev['id']}: 10 hPa temperature outside 160–320 K")
    if np.any(t850 < 200) or np.any(t850 > 330):
        raise RuntimeError(f"{ev['id']}: 850 hPa temperature outside 200–330 K")
    # 10 hPa is far above 850 hPa, so the height field must sit well above a typical 850 hPa height (~1.5 km).
    if float(np.median(h)) < 25000:
        raise RuntimeError(f"{ev['id']}: median 10 hPa height {np.median(h):.0f} m is not stratospheric")


def collect_jobs(events: list[dict]) -> list[tuple]:
    jobs = []
    seen = set()
    for ev in events:
        days = daterange(parse_ymd(ev["start"]), parse_ymd(ev["end"]))
        for key in LEVELS:
            var, level_index, level = LEVELS[key]
            for year, t0, t1, _group in year_slices(days):
                job = (var, year, t0, t1, level, level_index)
                if job not in seen:
                    seen.add(job)
                    jobs.append(job)
    return jobs


def prefetch(events: list[dict], workers: int) -> None:
    jobs = collect_jobs(events)
    print(f"Fetching {len(jobs)} OPeNDAP slices with {workers} workers", flush=True)

    def run(job):
        var, year, t0, t1, level, level_index = job
        load_or_fetch(var, year, t0, t1, level, level_index)
        return job

    errors = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(run, job): job for job in jobs}
        done = 0
        for fut in as_completed(futs):
            done += 1
            job = futs[fut]
            try:
                fut.result()
                print(f"  [{done}/{len(jobs)}] {job[0]} {job[1]} t{job[2]}-{job[3]} L{job[4]:g}", flush=True)
            except Exception as exc:
                errors.append(f"{job}: {exc}")
                print(f"  [{done}/{len(jobs)}] FAIL {job}: {exc}", flush=True)
    if errors:
        raise RuntimeError("OPeNDAP fetch failed:\n" + "\n".join(errors))


def build_one(ev: dict) -> dict:
    print(f"Building {ev['id']} {ev['start']} → {ev['end']}", flush=True)
    fields: dict[str, np.ndarray] = {}
    dates_ref: list[str] | None = None
    for key in ("hgt10", "t10", "t850"):
        arr, dates = fetch_event_field(ev, key)
        if dates_ref is None:
            dates_ref = dates
        elif dates != dates_ref:
            raise RuntimeError(f"{ev['id']}: {key} dates do not match hgt10")
        fields[key] = arr
    assert dates_ref is not None
    physical_checks(ev, fields)
    doc = pack_event(ev, fields, dates_ref)
    raw = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    if len(raw) >= 2_000_000:
        raise RuntimeError(f"{ev['id']}: bundle is {len(raw)} bytes, limit is 2 MB")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{ev['id']}.json"
    path.write_bytes(raw)
    doc_public = {k: v for k, v in doc.items() if k != "payload"}
    print(
        f"  wrote {path.name} {len(raw) / 1e6:.2f} MB  "
        f"hgt {doc['fields']['hgt10']['min']:.0f}–{doc['fields']['hgt10']['max']:.0f} m  "
        f"T10 {doc['fields']['t10']['min'] - 273.15:.1f}–{doc['fields']['t10']['max'] - 273.15:.1f} °C",
        flush=True,
    )
    return {
        "id": ev["id"],
        "file": f"{ev['id']}.json",
        "title": ev["title"],
        "short": ev["short"],
        "menu": ev["menu"],
        "summary": ev["summary"],
        "start": ev["start"],
        "end": ev["end"],
        "peak": ev["peak"],
        "n_days": doc["n_days"],
        "phases": ev["phases"],
        "bytes": len(raw),
        "fields": doc_public["fields"],
        "grid": doc["grid"],
        "source": doc["source"],
    }


def file_sizes(name: str) -> tuple[int, int]:
    raw = (OUT_DIR / name).read_bytes()
    return len(raw), len(gzip.compress(raw, compresslevel=9))


def write_manifest(entries: list[dict]) -> None:
    by_event = {ev["id"]: ev for ev in EVENTS}
    public = []
    for e in entries:
        ev = by_event[e["id"]]
        raw_bytes, gzip_bytes = file_sizes(e["file"])
        same_window = e["start"] == ev["start"] and e["end"] == ev["end"]
        public.append({
            "id": e["id"],
            "file": e["file"],
            "title": ev["title"],
            "short": ev["short"],
            "menu": ev["menu"],
            "summary": ev["summary"],
            "start": ev["start"] if same_window else e["start"],
            "end": ev["end"] if same_window else e["end"],
            "peak": ev["peak"] if same_window else e["peak"],
            "n_days": e["n_days"],
            "phases": ev["phases"] if same_window else e["phases"],
            "bytes": raw_bytes,
            "gzip_bytes": gzip_bytes,
        })
        print(f"  size {e['file']}: {raw_bytes} raw, {gzip_bytes} gzipped", flush=True)
    manifest = {
        "version": "1.11.0",
        "generated_for": "Polar Vortex Explorer historical 3D playback",
        "source": {
            "dataset": "NCEP/NCAR Reanalysis 1",
            "provider": "NOAA Physical Sciences Laboratory",
            "access": "OPeNDAP THREDDS daily averages",
            "page": SOURCE_PAGE,
            "base": "https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis.dailyavgs/pressure/",
            "variables": "hgt at 10 hPa, air at 10 hPa, air at 850 hPa",
            "note": "Event bundles are real reanalysis samples. The page fetches a bundle only after that event is selected.",
        },
        "events": public,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    CATALOG_JS.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_JS.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Wrote manifest ({len(entries)} events)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="*", help="Event ids to build (default: all)")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    assert_windows()
    wanted = set(args.only or [])
    chosen = [ev for ev in EVENTS if not wanted or ev["id"] in wanted]
    unknown = wanted - {ev["id"] for ev in EVENTS}
    if unknown:
        raise SystemExit(f"Unknown event ids: {sorted(unknown)}")
    if not chosen:
        raise SystemExit("No events selected")

    prefetch(chosen, max(1, args.workers))
    entries = []
    for ev in chosen:
        entries.append(build_one(ev))

    if wanted and len(chosen) != len(EVENTS) and (OUT_DIR / "manifest.json").exists():
        prev = json.loads((OUT_DIR / "manifest.json").read_text())
        by_id = {e["id"]: e for e in prev.get("events", [])}
        for e in entries:
            by_id[e["id"]] = {k: e[k] for k in (
                "id", "file", "title", "short", "menu", "summary", "start", "end", "peak", "n_days", "phases", "bytes"
            )}
        ordered = []
        for ev in EVENTS:
            if ev["id"] not in by_id:
                raise SystemExit(f"Manifest is missing {ev['id']}; run a full build")
            ordered.append(by_id[ev["id"]])
        write_manifest(ordered)
    else:
        write_manifest(entries)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)

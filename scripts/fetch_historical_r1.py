#!/usr/bin/env python3
"""One-time fetch of daily 60°N 10 hPa zonal-mean zonal wind, 1958–2025.

Source: NOAA PSL NCEP/NCAR Reanalysis 1 daily averages, OPeNDAP ASCII slices.
Variable: uwnd only (u-component). Level index 16 = 10 hPa, lat index 12 = 60.0°N,
144 longitudes. Each day's zonal mean is rounded to 0.1 m/s.
"""
from __future__ import annotations

import argparse
import calendar
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".hist_cache"
OUT = ROOT / "sources" / "historical_60n_10hpa_1958-2025.json"
INDEX_HTML = ROOT / "index.html"

START = date(1958, 1, 1)
END = date(2025, 12, 31)
N_DAYS = (END - START).days + 1  # 24837
LEVEL_INDEX = 16
LAT_INDEX = 12
N_LON = 144
UA = "PolarVortexExplorer/1.10.0 (historical R1; open-data OPeNDAP)"
BASE = (
    "https://psl.noaa.gov/thredds/dodsC/Datasets/"
    "ncep.reanalysis.dailyavgs/pressure/uwnd.{year}.nc.ascii"
)
RETRIES = 5
TIMEOUT = 120
WORKERS = 6


def year_days(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


def slice_url(year: int) -> str:
    t1 = year_days(year) - 1
    query = f"uwnd[0:{t1}][{LEVEL_INDEX}:{LEVEL_INDEX}][{LAT_INDEX}:{LAT_INDEX}][0:{N_LON - 1}]"
    return BASE.format(year=year) + "?" + query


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


def _parse_map_block(text: str, name: str) -> list[float]:
    m = re.search(rf"uwnd\.{re.escape(name)}\[\d+\]\s*\n([^\n]+)", text)
    if not m:
        raise RuntimeError(f"Missing uwnd.{name} map in OPeNDAP ASCII")
    vals = []
    for tok in m.group(1).split(","):
        tok = tok.strip()
        if tok:
            vals.append(float(tok))
    return vals


def parse_year_ascii(text: str, year: int) -> list[float]:
    n_days = year_days(year)
    header = re.search(
        rf"uwnd\.uwnd\[{n_days}\]\[1\]\[1\]\[{N_LON}\]",
        text,
    )
    if not header:
        raise RuntimeError(f"{year}: unexpected uwnd array shape in ASCII payload")

    levels = _parse_map_block(text, "level")
    lats = _parse_map_block(text, "lat")
    lons = _parse_map_block(text, "lon")
    if len(levels) != 1 or abs(levels[0] - 10.0) > 1e-3:
        raise RuntimeError(f"{year}: level index {LEVEL_INDEX} is not 10 hPa (got {levels})")
    if len(lats) != 1 or abs(lats[0] - 60.0) > 1e-3:
        raise RuntimeError(f"{year}: lat index {LAT_INDEX} is not 60.0°N (got {lats})")
    if len(lons) != N_LON:
        raise RuntimeError(f"{year}: expected {N_LON} longitudes, got {len(lons)}")

    body = text[header.end() :]
    stop = body.find("uwnd.time")
    if stop >= 0:
        body = body[:stop]

    means: list[float] = []
    row_re = re.compile(r"^\[(\d+)\]\[0\]\[0\],\s*(.*)$")
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = row_re.match(line)
        if not m:
            continue
        day_i = int(m.group(1))
        if day_i != len(means):
            raise RuntimeError(f"{year}: expected day {len(means)}, got {day_i}")
        parts = [p.strip() for p in m.group(2).split(",") if p.strip()]
        if len(parts) != N_LON:
            raise RuntimeError(f"{year} day {day_i}: expected {N_LON} longitudes, got {len(parts)}")
        vals = [float(p) for p in parts]
        if any(not math.isfinite(v) for v in vals):
            raise RuntimeError(f"{year} day {day_i}: NaN/Inf in uwnd slice")
        means.append(sum(vals) / N_LON)
    if len(means) != n_days:
        raise RuntimeError(f"{year}: parsed {len(means)} days, expected {n_days}")
    return means


def cache_path(year: int) -> Path:
    return CACHE / f"uwnd_{year}_60n_10hpa.json"


def load_or_fetch_year(year: int, *, force: bool = False) -> list[float]:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = cache_path(year)
    if path.exists() and not force:
        payload = json.loads(path.read_text())
        vals = payload.get("u_ms_raw") or payload.get("u_ms")
        if isinstance(vals, list) and len(vals) == year_days(year):
            return [float(v) for v in vals]
    text = fetch_text(slice_url(year))
    raw = parse_year_ascii(text, year)
    path.write_text(json.dumps({"year": year, "u_ms_raw": raw}, separators=(",", ":")))
    return raw


def daterange_days() -> list[date]:
    out = []
    d = START
    while d <= END:
        out.append(d)
        d += timedelta(days=1)
    return out


def round1(x: float) -> float:
    return float(f"{x:.1f}")


def build_series(year_raw: dict[int, list[float]]) -> tuple[list[float], list[float]]:
    rounded: list[float] = []
    raw_all: list[float] = []
    for d in daterange_days():
        raw = year_raw[d.year][d.timetuple().tm_yday - 1]
        raw_all.append(raw)
        rounded.append(round1(raw))
    if len(rounded) != N_DAYS:
        raise RuntimeError(f"series length {len(rounded)} != {N_DAYS}")
    return rounded, raw_all


def load_existing_climo() -> dict:
    html = INDEX_HTML.read_text(encoding="utf-8")
    m = re.search(r'<script id="pv-data"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise RuntimeError("pv-data script not found in index.html")
    pv = json.loads(m.group(1))
    climo = pv.get("climo")
    if not isinstance(climo, dict):
        raise RuntimeError("pv-data climo missing")
    return climo


def mmdd_keys() -> list[str]:
    # 366-day climatology including Feb 29, keyed MM-DD like #pv-data.
    keys = []
    d = date(2024, 1, 1)  # leap year so Feb 29 is included
    for _ in range(366):
        keys.append(f"{d.month:02d}-{d.day:02d}")
        d += timedelta(days=1)
    return keys


def climatology_from_series(series: list[float]) -> dict[str, dict]:
    buckets: dict[str, list[float]] = {k: [] for k in mmdd_keys()}
    for d, u in zip(daterange_days(), series):
        buckets[f"{d.month:02d}-{d.day:02d}"].append(u)
    out = {}
    for key, vals in buckets.items():
        if not vals:
            raise RuntimeError(f"no samples for {key}")
        out[key] = {"mean": sum(vals) / len(vals), "n": len(vals)}
    return out


def verify(series: list[float], raw_series: list[float] | None = None) -> None:
    if len(series) != N_DAYS:
        raise SystemExit(f"n_days {len(series)} != {N_DAYS}")
    missing = sum(1 for v in series if v is None or not math.isfinite(v))
    if missing:
        raise SystemExit(f"{missing} missing/NaN values")
    if START.isoformat() != "1958-01-01" or END.isoformat() != "2025-12-31":
        raise SystemExit("date bounds drifted")

    climo = load_existing_climo()
    # Prefer unrounded daily means for the 0.05 m/s climatology check; the stored
    # series is rounded to 0.1 m/s as specified.
    source = raw_series if raw_series is not None else series
    recomputed = climatology_from_series(source)
    worst = 0.0
    worst_key = ""
    for key in mmdd_keys():
        existing = climo.get(key)
        if not isinstance(existing, dict) or "mean" not in existing:
            raise SystemExit(f"existing climo missing {key}")
        delta = abs(recomputed[key]["mean"] - float(existing["mean"]))
        if delta > worst:
            worst = delta
            worst_key = key
        if recomputed[key]["n"] != int(existing.get("n", recomputed[key]["n"])):
            raise SystemExit(
                f"{key}: n={recomputed[key]['n']} vs existing n={existing.get('n')}"
            )
        if delta > 0.05:
            raise SystemExit(
                f"{key}: recomputed mean {recomputed[key]['mean']:.4f} vs "
                f"existing {float(existing['mean']):.4f} (|Δ|={delta:.4f} > 0.05)"
            )
    print(
        f"Verified {N_DAYS} days, 0 missing/NaN, "
        f"climo max |Δ|={worst:.4f} m/s on {worst_key} (<= 0.05)"
    )


def write_output(series: list[float]) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": "NOAA PSL NCEP/NCAR Reanalysis 1 daily averages (uwnd)",
        "variable": "uwnd",
        "level_hpa": 10,
        "lat_deg": 60.0,
        "n_lon": N_LON,
        "units": "m/s",
        "start": "1958-01-01",
        "end": "2025-12-31",
        "n_days": N_DAYS,
        "u_ms": series,
    }
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="Ignore year cache and refetch")
    ap.add_argument("--verify-only", action="store_true", help="Verify existing JSON only")
    ap.add_argument("--workers", type=int, default=WORKERS)
    args = ap.parse_args()

    if args.verify_only:
        payload = json.loads(OUT.read_text())
        series = payload["u_ms"]
        raw = None
        raw_path_ok = all(cache_path(y).exists() for y in range(1958, 2026))
        if raw_path_ok:
            year_raw = {
                y: json.loads(cache_path(y).read_text()).get("u_ms_raw")
                for y in range(1958, 2026)
            }
            if all(isinstance(v, list) for v in year_raw.values()):
                _, raw = build_series(year_raw)  # type: ignore[arg-type]
        verify(series, raw)
        return

    years = list(range(1958, 2026))
    year_raw: dict[int, list[float]] = {}
    print(f"Fetching {len(years)} yearly OPeNDAP slices with {args.workers} workers…")
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(load_or_fetch_year, y, force=args.force): y for y in years}
        done = 0
        for fut in as_completed(futs):
            year = futs[fut]
            year_raw[year] = fut.result()
            done += 1
            print(f"  {year}: {len(year_raw[year])} days  ({done}/{len(years)})", flush=True)

    series, raw = build_series(year_raw)
    write_output(series)
    verify(series, raw)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise

#!/usr/bin/env python3
"""Fetch NASA Ozone Watch daily 60°N 10 hPa zonal wind for the current season.

NASA publishes one plain-text file per July–June season. The year in the
filename is the July that opens the season (not the following June):

  u60n_10_2025_merra2.txt  →  2025-07-01 .. 2026-06-30
  u60n_10_2026_merra2.txt  →  2026-07-01 .. 2027-06-30
  u60n_10_2027_merra2.txt  →  next season, 404 until NASA posts it

NCEP/NCAR Reanalysis 1 in this repo is frozen at 2025-12-31
(``sources/historical_60n_10hpa_1958-2025.json``). This script never reads
that file for writing and never overwrites it. The Ozone Watch series starts
the next day so the historical chart can continue without a gap. A chart
marker at 2026-03-17 records the CDAS / Reanalysis 1 cutoff.

Rows with the missing sentinel (-9999) and GEOS FP forecast leads (Fcst > 0)
are dropped. Only analysis days are stored.

If Ozone Watch cannot be reached, the previous ``data/current_season_ozonewatch.json``
is left untouched and the process exits 0 so the GFS/ECMWF refresh can continue.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "current_season_ozonewatch.json"
R1_JSON = ROOT / "sources" / "historical_60n_10hpa_1958-2025.json"

# Day after the frozen Reanalysis 1 archive. Keeps the two series distinct.
SERIES_START = date(2026, 1, 1)
# First day the chart treats as the post-cutoff NASA series (CDAS stopped Mar 17).
HANDOFF = date(2026, 3, 17)
R1_END = date(2025, 12, 31)

URL_TEMPLATE = (
    "https://ozonewatch.gsfc.nasa.gov/meteorology/figures/merra2/wind/"
    "u60n_10_{year}_merra2.txt"
)
UA = "PolarVortexExplorer/1.12.0 (ozonewatch 60N 10hPa wind; no API key)"
TIMEOUT = 45
RETRIES = 3
MPH_PER_MS = 2.23694
# 1 mph = 0.44704 m/s. The live files are m/s; this is only a guard.
MPH_TO_MS = 0.44704

GEOS_RE = re.compile(
    r"starting\s+(\d{4}-\d{2}-\d{2})\s+are from GEOS\s*FP",
    re.IGNORECASE,
)


class FetchError(RuntimeError):
    """A required season file could not be downloaded or parsed."""


def season_file_year(day: date) -> int:
    """Return the July year NASA uses in ``u60n_10_{year}_merra2.txt``."""
    return day.year if day.month >= 7 else day.year - 1


def years_to_fetch(today: date, series_start: date = SERIES_START) -> tuple[list[int], list[int]]:
    """Required season files, plus one optional year that may not be published yet."""
    first = season_file_year(series_start)
    current = season_file_year(today)
    handoff_year = season_file_year(HANDOFF + timedelta(days=1))
    required_end = max(current, handoff_year)
    if required_end < first:
        required_end = first
    required = list(range(first, required_end + 1))
    return required, [required_end + 1]


def _request(url: str) -> tuple[int, dict[str, str], bytes]:
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                body = resp.read()
                headers = {k: v for k, v in resp.headers.items()}
                return int(resp.status), headers, body
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                headers = {k: v for k, v in exc.headers.items()} if exc.headers else {}
                return 404, headers, b""
            last = exc
            time.sleep(0.6 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
            time.sleep(0.6 * (attempt + 1))
    raise FetchError(f"Failed GET {url}: {last}")


def _is_missing(value: float, sentinel: float) -> bool:
    if not math.isfinite(value):
        return True
    if abs(value - sentinel) < 1e-3:
        return True
    # Zonal wind at 60°N / 10 hPa is tens of m/s, never near the sentinel.
    return value <= -9000


def _units_to_ms(raw_units: str) -> tuple[str, float, str]:
    """Return (stored unit, multiply-into-m/s, note)."""
    text = raw_units.strip()
    low = text.lower()
    if "mph" in low or "mile" in low:
        return (
            "m/s",
            MPH_TO_MS,
            f"Source header {text!r} interpreted as mph and converted to m/s (× {MPH_TO_MS}).",
        )
    # NASA writes m s⁻¹ as IDL text: m s!U-1!N
    return (
        "m/s",
        1.0,
        f"Source header {text!r} is metres per second (m s^-1). Values are stored in m/s. "
        f"The page converts display units with × {MPH_PER_MS} mph per m/s, the same factor as the rest of the app.",
    )


def parse_ozone_text(text: str, *, url: str, http_status: int, nbytes: int) -> dict:
    """Parse one Ozone Watch season file. Analysis rows only."""
    lines = text.splitlines()
    meta: dict[str, str] = {}
    header: list[str] | None = None
    header_at = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith("date") and "data" in stripped.lower():
            header = stripped.split()
            header_at = i
            break
        if ":" in stripped and not stripped[:4].isdigit():
            key, val = stripped.split(":", 1)
            meta[key.strip()] = val.strip()
    if not header or header_at is None:
        raise FetchError(f"{url}: missing Date/Data header")

    cols = [c.lower().rstrip("%") for c in header]
    if len(cols) < 2 or cols[0] != "date" or cols[1] != "data":
        raise FetchError(f"{url}: unexpected columns {header}")
    has_fcst = cols[-1] == "fcst"
    try:
        sentinel = float(meta.get("Missing", "-9999.0"))
    except ValueError as exc:
        raise FetchError(f"{url}: bad Missing sentinel {meta.get('Missing')!r}") from exc

    unit, scale, unit_note = _units_to_ms(meta.get("Units", ""))
    source_header = meta.get("Source", "")
    geos_m = GEOS_RE.search(source_header)
    geos_from = geos_m.group(1) if geos_m else None

    rows: list[dict] = []
    forecast_rows = 0
    missing_rows = 0
    for raw in lines[header_at + 1 :]:
        parts = raw.split()
        if len(parts) < 2:
            continue
        if not re.match(r"\d{4}-\d{2}-\d{2}$", parts[0]):
            continue
        if has_fcst and len(parts) < len(header):
            raise FetchError(f"{url}: short row {raw!r}")
        try:
            value = float(parts[1])
        except ValueError as exc:
            raise FetchError(f"{url}: bad data value in {raw!r}") from exc
        fcst = None
        if has_fcst:
            try:
                fcst = int(float(parts[-1]))
            except ValueError as exc:
                raise FetchError(f"{url}: bad Fcst in {raw!r}") from exc
        day = date.fromisoformat(parts[0])
        if _is_missing(value, sentinel):
            missing_rows += 1
            continue
        if fcst is not None and fcst != 0:
            # Positive Fcst is a GEOS FP lead in hours, not the analysis.
            forecast_rows += 1
            continue
        stored = round(value * scale, 2)
        product = "merra2"
        if geos_from and parts[0] >= geos_from:
            product = "geos_fp"
        rows.append({"date": parts[0], "u_ms": stored, "product": product, "day": day})

    rows.sort(key=lambda r: r["date"])
    return {
        "url": url,
        "http_status": http_status,
        "bytes": nbytes,
        "source_header": source_header,
        "units_header": meta.get("Units", ""),
        "units_note": unit_note,
        "stored_units": unit,
        "missing_sentinel": sentinel,
        "geos_fp_from": geos_from,
        "level": meta.get("Level", ""),
        "name": meta.get("Name", ""),
        "n_analysis": len(rows),
        "n_forecast_excluded": forecast_rows,
        "n_missing_excluded": missing_rows,
        "rows": rows,
    }


def _continuous_from(rows_by_day: dict[date, dict], start: date) -> list[dict]:
    """Walk forward from ``start`` until the first missing analysis day."""
    if start not in rows_by_day:
        raise FetchError(f"No analysis value on {start.isoformat()}, the day the NASA series must start")
    out = []
    day = start
    while day in rows_by_day:
        out.append(rows_by_day[day])
        day += timedelta(days=1)
    return out


def build_payload(parsed_files: list[dict], *, fetched_at: str) -> dict:
    by_day: dict[date, dict] = {}
    geos_dates = []
    for parsed in parsed_files:
        if parsed.get("geos_fp_from"):
            geos_dates.append(parsed["geos_fp_from"])
        for row in parsed["rows"]:
            # Later season files win if NASA ever overlaps a boundary day.
            by_day[row["day"]] = row
    series = _continuous_from(by_day, SERIES_START)
    if not series:
        raise FetchError("Ozone Watch analysis series is empty")
    end = series[-1]["day"]
    if end < HANDOFF:
        raise FetchError(
            f"Series ends {end.isoformat()}, before the {HANDOFF.isoformat()} handoff"
        )
    # A hole before today is OK only when it is the open end of the latest file
    # (the walk above already stopped at the first gap). Reject a gap that
    # skips past a day we actually parsed — that would mean overlapping files
    # left a hole, which _continuous_from cannot do if by_day is complete.
    # Require March 18 itself.
    need = HANDOFF + timedelta(days=1)
    have = {row["day"] for row in series}
    if need not in have:
        raise FetchError(f"Missing {need.isoformat()} — the first post-cutoff day")

    geos_from = min(geos_dates) if geos_dates else None
    products = []
    current = None
    for row in series:
        if current is None or current["id"] != row["product"]:
            current = {"id": row["product"], "start": row["date"], "end": row["date"]}
            products.append(current)
        else:
            current["end"] = row["date"]

    file_meta = []
    for parsed in parsed_files:
        file_meta.append(
            {
                "url": parsed["url"],
                "http_status": parsed["http_status"],
                "bytes": parsed["bytes"],
                "source_header": parsed["source_header"],
                "units_header": parsed["units_header"],
                "geos_fp_from": parsed["geos_fp_from"],
                "n_analysis": parsed["n_analysis"],
                "n_forecast_excluded": parsed["n_forecast_excluded"],
                "n_missing_excluded": parsed["n_missing_excluded"],
                "first": parsed["rows"][0]["date"] if parsed["rows"] else None,
                "last_analysis": parsed["rows"][-1]["date"] if parsed["rows"] else None,
            }
        )

    u_ms = [row["u_ms"] for row in series]
    return {
        "source": "NASA Ozone Watch MERRA-2 / GEOS FP",
        "attribution": (
            "NASA Goddard Space Flight Center Ozone Watch. Daily zonal-mean zonal wind "
            "at 60°N and 10 hPa from MERRA-2, with GEOS FP on and after the date NASA "
            "prints in the file header. Free text files, no API key."
        ),
        "variable": "zonal mean zonal wind",
        "level_hpa": 10,
        "lat_deg": 60.0,
        "units": "m/s",
        "units_source": parsed_files[-1]["units_header"] if parsed_files else "",
        "unit_conversion": {
            "stored": "m/s",
            "mph_per_ms": MPH_PER_MS,
            "note": parsed_files[-1]["units_note"] if parsed_files else "",
        },
        "missing_sentinel": -9999.0,
        "analysis_only": True,
        "forecast_rows_excluded": True,
        "geos_fp_from": geos_from,
        "handoff_date": HANDOFF.isoformat(),
        "r1_archive_end": R1_END.isoformat(),
        "r1_archive_file": "sources/historical_60n_10hpa_1958-2025.json",
        "start": series[0]["date"],
        "end": series[-1]["date"],
        "n_days": len(series),
        "products": products,
        "fetched_at_utc": fetched_at,
        "files": file_meta,
        "coverage_note": (
            "Values begin 2026-01-01, the day after the frozen NCEP/NCAR Reanalysis 1 "
            "archive, so 2025–26 winter has no gap. The chart draws the NCEP-to-NASA "
            "marker on 2026-03-17, the CDAS cutoff. Forecast leads in the Ozone Watch "
            "file are not included."
        ),
        "u_ms": u_ms,
    }


def _overlap_report(parsed_files: list[dict]) -> str:
    """Compare MERRA-2 analysis days that also exist in the frozen R1 series."""
    if not R1_JSON.exists():
        return "R1 overlap: archive file not present, skipped"
    try:
        payload = json.loads(R1_JSON.read_text(encoding="utf-8"))
        r1 = payload["u_ms"]
        start = date.fromisoformat(payload["start"])
    except (OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
        return f"R1 overlap: could not read archive ({exc})"
    diffs = []
    samples = []
    for parsed in parsed_files:
        for row in parsed["rows"]:
            day = row["day"]
            idx = (day - start).days
            if idx < 0 or idx >= len(r1):
                continue
            rv = r1[idx]
            if rv is None:
                continue
            delta = row["u_ms"] - float(rv)
            diffs.append((day, row["u_ms"], float(rv), delta))
    if not diffs:
        return "R1 overlap: no shared dates (archive ends before this NASA file)"
    abs_d = [abs(d[3]) for d in diffs]
    signed = [d[3] for d in diffs]
    abs_d.sort()
    mean_signed = sum(signed) / len(signed)
    mean_abs = sum(abs_d) / len(abs_d)
    median_abs = abs_d[len(abs_d) // 2]
    p90 = abs_d[min(len(abs_d) - 1, int(0.9 * (len(abs_d) - 1)))]
    lines = [
        f"R1 overlap: {len(diffs)} days {diffs[0][0].isoformat()} → {diffs[-1][0].isoformat()}",
        f"  NASA − R1 mean {mean_signed:+.3f} m/s ({mean_signed * MPH_PER_MS:+.3f} mph)",
        f"  |NASA − R1| mean {mean_abs:.3f} m/s ({mean_abs * MPH_PER_MS:.3f} mph), "
        f"median {median_abs:.3f} m/s ({median_abs * MPH_PER_MS:.3f} mph), "
        f"p90 {p90:.3f} m/s, max {abs_d[-1]:.3f} m/s ({abs_d[-1] * MPH_PER_MS:.3f} mph)",
    ]
    want = {date(2025, 7, 1), date(2025, 12, 31), date(2025, 12, 28)}
    for day, nasa, rv, delta in diffs:
        if day in want or len(samples) < 3 and day.day == 1:
            samples.append(f"  {day.isoformat()} NASA {nasa:.2f} R1 {rv:.1f} Δ {delta:+.2f} m/s")
    lines.extend(samples[:6])
    return "\n".join(lines)


def _assert_output_path() -> None:
    if OUT.resolve() == R1_JSON.resolve():
        raise FetchError("Refusing to write the frozen Reanalysis 1 archive")
    if "1958-2025" in OUT.name or OUT.name.startswith("historical_"):
        raise FetchError(f"Refusing to write {OUT}")


def _write_atomic(payload: dict) -> None:
    _assert_output_path()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(payload, separators=(",", ":"))
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(blob, encoding="utf-8")
    tmp.replace(OUT)


def _keep_previous(reason: str) -> int:
    print(f"WARNING: {reason}", file=sys.stderr)
    if OUT.exists():
        print(
            f"Kept previous {OUT} ({OUT.stat().st_size} bytes). "
            "Ozone Watch outage will not replace the committed file.",
            file=sys.stderr,
        )
    else:
        print(
            "No previous Ozone Watch JSON to keep. Historical chart stays on "
            "the frozen 1958–2025 Reanalysis 1 series.",
            file=sys.stderr,
        )
    return 0


def main() -> int:
    _assert_output_path()
    today = datetime.now(timezone.utc).date()
    required, optional = years_to_fetch(today)
    print(f"Ozone Watch season files required={required} optional={optional} (today {today.isoformat()})")
    parsed: list[dict] = []
    try:
        for year in required + optional:
            url = URL_TEMPLATE.format(year=year)
            optional_year = year in optional
            try:
                status, headers, body = _request(url)
            except FetchError as exc:
                if optional_year:
                    print(f"  {url} optional fetch failed ({exc}); continuing")
                    continue
                return _keep_previous(str(exc))
            nbytes = len(body)
            ctype = headers.get("Content-Type", "")
            print(f"  GET {url} → HTTP {status} {nbytes} bytes {ctype}")
            if status == 404:
                if optional_year:
                    print(f"  {year} is not published yet")
                    continue
                return _keep_previous(f"Required season file missing: {url} (HTTP 404)")
            if status != 200:
                if optional_year:
                    print(f"  optional year {year} HTTP {status}; continuing")
                    continue
                return _keep_previous(f"{url} HTTP {status}")
            try:
                text = body.decode("utf-8", "replace")
                parsed.append(parse_ozone_text(text, url=url, http_status=status, nbytes=nbytes))
            except FetchError as exc:
                if optional_year:
                    print(f"  optional year {year} parse failed ({exc}); continuing")
                    continue
                return _keep_previous(str(exc))
        if not parsed:
            return _keep_previous("No Ozone Watch season files were parsed")
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload = build_payload(parsed, fetched_at=fetched_at)
    except FetchError as exc:
        return _keep_previous(str(exc))

    _write_atomic(payload)
    print(
        f"Wrote {OUT} ({OUT.stat().st_size} bytes) "
        f"{payload['start']} → {payload['end']} ({payload['n_days']} analysis days)"
    )
    print(f"  source: {payload['source']}")
    print(f"  units: {payload['units']} ({payload['unit_conversion']['note']})")
    print(f"  GEOS FP from: {payload['geos_fp_from'] or 'n/a (MERRA-2 only)'}")
    print(f"  products: {payload['products']}")
    # A few anchor days for the log.
    by_date = {}
    cursor = date.fromisoformat(payload["start"])
    for value in payload["u_ms"]:
        by_date[cursor.isoformat()] = value
        cursor += timedelta(days=1)
    for key in ("2026-01-01", "2026-03-17", "2026-03-18", "2026-07-01", "2026-11-30", "2026-12-01", payload["end"]):
        if key in by_date:
            print(f"  sample {key} {by_date[key]:.2f} m/s ({by_date[key] * MPH_PER_MS:.2f} mph)")
    print(_overlap_report(parsed))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 — last-resort guard for the refresh workflow
        print(f"ERROR: {exc}", file=sys.stderr)
        if OUT.exists():
            print(f"Kept previous {OUT}", file=sys.stderr)
            raise SystemExit(0)
        raise SystemExit(0)

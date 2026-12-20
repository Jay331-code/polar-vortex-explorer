#!/usr/bin/env python3
"""GFS 2 m temperature at city grid points → data/gas_data.json (pv18-gas)."""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

from lib import common as C
from lib.cycles import candidate_cycles, cycle_labels, probe_index

LEVEL_2M = "2 m above ground"
GAS_HOURS = list(range(0, 385, 6))
OUT_NAME = "gas_data.json"
REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_city_template() -> dict:
    tpl = REPO_ROOT / "templates" / "index.v187.html"
    html = (tpl if tpl.exists() else REPO_ROOT / "index.html").read_text(encoding="utf-8", errors="replace")
    m = re.search(r'<script id="pv18-gas" type="application/json">(.*?)</script>', html, re.S)
    if not m:
        raise RuntimeError("pv18-gas template missing from index.html")
    return json.loads(m.group(1))


def _ct_day_key(init: datetime, fhour: int) -> str:
    valid = init + timedelta(hours=fhour)
    local = valid.astimezone(C.CT)
    return local.strftime("%Y-%m-%d")


def _group_full_ct_days(init: datetime, hours: list[int]) -> dict[str, list[int]]:
    by_day: dict[str, list[int]] = {}
    for h in hours:
        by_day.setdefault(_ct_day_key(init, h), []).append(h)
    return {k: sorted(v) for k, v in sorted(by_day.items()) if len(v) == 4}


def _probe_cycle() -> tuple[str, str]:
    def validate(date: str, cycle: str, text: str) -> None:
        idx = C.parse_gfs_idx(text)
        C.find_gfs_record(idx, "TMP", LEVEL_2M)
        t6 = C.fetch_text(C.gfs_idx_url(date, cycle, 6))
        if not t6:
            raise RuntimeError("missing f006")
        C.find_gfs_record(C.parse_gfs_idx(t6), "TMP", LEVEL_2M)

    return probe_index(
        lambda url: C.fetch_text(url, allow_404=True),
        candidate_cycles("gfs", max_cycles=10),
        lambda d, c: C.gfs_idx_url(d, c, 0),
        validate=validate,
    )


def _kelvin_to_f(k: float) -> float:
    return (k - 273.15) * 9.0 / 5.0 + 32.0


def main(out_dir: Path, manifest: dict) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    fetched_ct, fetched_utc = C.fetched_timestamps()
    template = _load_city_template()
    cities_meta = template["cities"]

    gfs_path = out_dir / "gfs_snapshot.json"
    if gfs_path.exists():
        gfs = json.loads(gfs_path.read_text())
        date = gfs["cycle"]["date"]
        cycle = f"{int(gfs['cycle']['hour_utc']):02d}"
    else:
        date, cycle = _probe_cycle()
    cy = cycle_labels(date, cycle)
    init = datetime.strptime(date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)
    by_day = _group_full_ct_days(init, GAS_HOURS)
    day_keys = list(by_day.keys())[:15]

    temps: dict[int, list[float]] = {}

    def work(h: int) -> tuple[int, list[float]]:
        raw = C.fetch_gfs_message(date, cycle, h, "TMP", LEVEL_2M)
        field = C.decode_gfs_grid(raw)
        row_vals = []
        for c in cities_meta:
            gy = int(90 - c["grid_lat"])
            gx = int(((c["grid_lon"] % 360) + 360) % 360)
            row_vals.append(float(field[gy, gx]))
        return h, row_vals

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(work, h) for h in GAS_HOURS]
        for fut in as_completed(futs):
            h, vals = fut.result()
            temps[h] = vals

    cities_out = []
    for ci, meta in enumerate(cities_meta):
        normals = meta.get("normals") or {}
        days_out = []
        for dk in day_keys:
            hs = by_day[dk]
            tavg = sum(_kelvin_to_f(temps[h][ci]) for h in hs) / len(hs)
            mmdd = dk[5:]
            nm = normals.get(mmdd, [float("nan"), float("nan")])
            days_out.append({
                "date": dk,
                "fhours": hs,
                "tavg_f": round(tavg, 2),
                "normal_tavg_f": nm[0],
                "anom_f": round(tavg - nm[0], 2),
                "hdd": round(max(0.0, 65.0 - tavg), 2),
                "normal_hdd": nm[1],
            })
        cities_out.append({
            "id": meta["id"],
            "city": meta["city"],
            "airport": meta.get("airport", ""),
            "name": meta.get("name", ""),
            "lat": meta["lat"],
            "lon": meta["lon"],
            "grid_lat": meta["grid_lat"],
            "grid_lon": meta["grid_lon"],
            "normals": normals,
            "days": days_out,
        })

    payload = {
        "run": {"date": date, "cycle": cycle, "init_utc": cy["init_iso_utc"]},
        "method": template.get("method", "nearest 1 deg GFS grid point"),
        "cities": cities_out,
        "source": {
            "model": "NOAA/NCEP GFS 1.0° Open Data",
            "variable": "TMP at 2 m above ground",
            "hours": GAS_HOURS,
            "aggregation": "Central Time calendar days with exactly 4 six-hourly samples; up to 15 days",
            "fetched_at_ct": fetched_ct,
            "fetched_at_utc": fetched_utc,
        },
    }

    out_path = out_dir / OUT_NAME
    out_path.write_text(json.dumps(payload, separators=(",", ":")))
    info = {"file": OUT_NAME, "cycle": cy, "elapsed_s": round(time.time() - t0, 1), "n_cities": len(cities_out)}
    manifest["datasets"][OUT_NAME] = info
    return info


if __name__ == "__main__":
    mf: dict = {"datasets": {}}
    main(REPO_ROOT / "data", mf)
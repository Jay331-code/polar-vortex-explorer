#!/usr/bin/env python3
"""GFS 10 hPa accuracy verification → data/accuracy_data.json (fa-data)."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from lib import common as C
from lib.cycles import candidate_cycles

LEVEL = "10 mb"
VAR = "UGRD"
LEAD_HOURS = (24, 72, 120, 168, 240)
VERIFY_START = datetime(2026, 11, 20, 0, 0, 0, tzinfo=timezone.utc)
SPAGHETTI_HOURS = list(range(0, 241, 24))
LATEST_HOURS = list(range(0, 241, 6))
MAX_WORKERS = 10
OUT_NAME = "accuracy_data.json"


def _verify_end() -> datetime:
    now = datetime.now(timezone.utc)
    end = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if end > now:
        end -= timedelta(days=1)
    return end


def _spaghetti_inits() -> list[tuple[str, str]]:
    anchors = [
        ("20261120", "00"),
        ("20261123", "00"),
        ("20261126", "00"),
        ("20261128", "00"),
        ("20261129", "00"),
    ]
    latest = candidate_cycles("gfs", max_cycles=4)
    out = anchors[:]
    for date, cycle in reversed(latest):
        pair = (date, cycle)
        if pair not in out:
            out.append(pair)
    return out


def _grib_urls(date: str, cycle: str, hour: int) -> tuple[str, str]:
    return C.gfs_idx_url(date, cycle, hour), C.gfs_grib_url(date, cycle, hour)


def _fetch_ugrd_10mb(date: str, cycle: str, hour: int):
    idx_url, grib_url = _grib_urls(date, cycle, hour)
    raw = C.fetch_bytes(idx_url, allow_404=True)
    if raw is None:
        return None, "missing_idx", 0
    downloaded = len(raw)
    idx = C.parse_gfs_idx(raw.decode("utf-8", "replace"))
    try:
        rec = C.find_gfs_record(idx, VAR, LEVEL)
    except RuntimeError:
        return None, f"no {VAR} {LEVEL} in idx", downloaded
    end = rec["end"]
    if end is None:
        end = C.head_length(grib_url) - 1
    data = C.fetch_bytes(grib_url, headers={"Range": f"bytes={rec['start']}-{end}"}, allow_404=True)
    if data is None:
        return None, "missing_grib", downloaded
    downloaded += len(data)
    if data[:4] != b"GRIB" or data[-4:] != b"7777":
        return None, "incomplete_grib", downloaded
    field = C.decode_gfs_grid(data)
    return C.zonal_mean_u60_field(field), None, downloaded


def _key_of(date: str, cycle: str, hour: int) -> str:
    return f"{date}t{cycle}z_f{hour:03d}"


def _init_dt(date: str, cycle: str) -> datetime:
    return datetime.strptime(date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _label_run(date: str, cycle: str) -> str:
    dt = _init_dt(date, cycle)
    return dt.strftime("%b %-d ") + f"{cycle}Z"


def _daterange_00z(start: datetime, end: datetime):
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


def _build_job_list(verify_end: datetime) -> dict[str, dict]:
    jobs: dict[str, dict] = {}

    def add(date: str, cycle: str, hour: int, role: str) -> None:
        k = _key_of(date, cycle, hour)
        if k in jobs:
            if role not in jobs[k]["roles"]:
                jobs[k]["roles"].append(role)
            return
        jobs[k] = {"date": date, "cycle": cycle, "hour": hour, "roles": [role]}

    for v in _daterange_00z(VERIFY_START, verify_end):
        add(v.strftime("%Y%m%d"), "00", 0, "analysis")

    for v in _daterange_00z(VERIFY_START, verify_end):
        for lead in LEAD_HOURS:
            init = v - timedelta(hours=lead)
            add(init.strftime("%Y%m%d"), f"{init.hour:02d}", lead, "verify")

    latest_four = {d + c for d, c in candidate_cycles("gfs", max_cycles=4)}
    for date, cycle in _spaghetti_inits():
        hours = LATEST_HOURS if (date + cycle) in latest_four else SPAGHETTI_HOURS
        for hour in hours:
            add(date, cycle, hour, "spaghetti")

    return jobs


def main(out_dir: Path, manifest: dict) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    fetched_ct, fetched_utc = C.fetched_timestamps()
    verify_end = _verify_end()

    jobs = _build_job_list(verify_end)
    results: dict[str, float] = {}
    missing: list[dict] = []
    errors: list[dict] = []
    bytes_total = 0

    def work(item):
        k, job = item
        u, err, n = _fetch_ugrd_10mb(job["date"], job["cycle"], job["hour"])
        return k, job, u, err, n

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futs = {ex.submit(work, item): item[0] for item in sorted(jobs.items())}
        for fut in as_completed(futs):
            k, job, u, err, n = fut.result()
            bytes_total += n
            if err:
                rec = {"key": k, "date": job["date"], "cycle": job["cycle"], "hour": job["hour"], "reason": err}
                if err in ("missing_idx", "missing_grib"):
                    missing.append(rec)
                else:
                    errors.append(rec)
            else:
                results[k] = u

    analyses = []
    analysis_by_valid = {}
    for v in _daterange_00z(VERIFY_START, verify_end):
        date = v.strftime("%Y%m%d")
        k = _key_of(date, "00", 0)
        if k in results:
            rec = {
                "valid_utc": _iso(v),
                "init_utc": _iso(v),
                "run_label": _label_run(date, "00"),
                "fhour": 0,
                "u_ms": round(results[k], 3),
            }
            analyses.append(rec)
            analysis_by_valid[_iso(v)] = results[k]

    metrics_by_lead = []
    for lead in LEAD_HOURS:
        pairs = []
        attempted = 0
        n_missing = 0
        for v in _daterange_00z(VERIFY_START, verify_end):
            attempted += 1
            init = v - timedelta(hours=lead)
            fk = _key_of(init.strftime("%Y%m%d"), f"{init.hour:02d}", lead)
            ak = _key_of(v.strftime("%Y%m%d"), "00", 0)
            if fk not in results or ak not in results:
                n_missing += 1
                continue
            fcst = results[fk]
            actual = results[ak]
            pairs.append({
                "valid_utc": _iso(v),
                "init_utc": _iso(init),
                "run_label": _label_run(init.strftime("%Y%m%d"), f"{init.hour:02d}"),
                "fhour": lead,
                "forecast_u_ms": round(fcst, 3),
                "actual_u_ms": round(actual, 3),
                "error_ms": round(fcst - actual, 3),
                "abs_error_ms": round(abs(fcst - actual), 3),
            })
        n = len(pairs)
        mae = float(np.mean([p["abs_error_ms"] for p in pairs])) if n else None
        bias = float(np.mean([p["error_ms"] for p in pairs])) if n else None
        metrics_by_lead.append({
            "lead_hours": lead,
            "lead_days": lead // 24,
            "n": n,
            "n_attempted": attempted,
            "n_missing": n_missing,
            "mae_ms": None if mae is None else round(mae, 3),
            "bias_ms": None if bias is None else round(bias, 3),
            "pairs": pairs,
        })

    def metric(days: int, field: str):
        for m in metrics_by_lead:
            if m["lead_days"] == days:
                return m[field], m["n"]
        return None, 0

    mae3, n3 = metric(3, "mae_ms")
    mae7, n7 = metric(7, "mae_ms")
    mae10, n10 = metric(10, "mae_ms")
    mae5, n5 = metric(5, "mae_ms")
    bias5, nb5 = metric(5, "bias_ms")
    bias7, nb7 = metric(7, "bias_ms")
    mid_pairs = []
    for m in metrics_by_lead:
        if m["lead_days"] in (3, 5, 7):
            mid_pairs.extend(m["pairs"])
    if mid_pairs:
        bias_mid = round(float(np.mean([p["error_ms"] for p in mid_pairs])), 3)
        mae_mid = round(float(np.mean([p["abs_error_ms"] for p in mid_pairs])), 3)
        n_mid = len(mid_pairs)
    else:
        bias_mid = mae_mid = None
        n_mid = 0

    runs = []
    latest_four = {d + c for d, c in candidate_cycles("gfs", max_cycles=4)}
    for date, cycle in _spaghetti_inits():
        init = _init_dt(date, cycle)
        hours = LATEST_HOURS if (date + cycle) in latest_four else SPAGHETTI_HOURS
        points = []
        for hour in hours:
            k = _key_of(date, cycle, hour)
            if k not in results:
                continue
            valid = init + timedelta(hours=hour)
            points.append({"fhour": hour, "valid_utc": _iso(valid), "u_ms": round(results[k], 3)})
        runs.append({
            "init_utc": _iso(init),
            "date": date,
            "cycle": cycle,
            "label": _label_run(date, cycle),
            "n_points": len(points),
            "points": points,
        })

    latest_four_runs = [r for r in runs if (r["date"] + r["cycle"]) in latest_four]
    valid_times = []
    vt = verify_end
    last_valid = verify_end + timedelta(days=10)
    while vt <= last_valid:
        valid_times.append(_iso(vt))
        vt += timedelta(days=1)
    shift_table = []
    for vt in valid_times:
        row = {
            "valid_utc": vt,
            "actual_u_ms": None if vt not in analysis_by_valid else round(analysis_by_valid[vt], 3),
            "forecasts": {},
        }
        for r in latest_four_runs:
            for p in r["points"]:
                if p["valid_utc"] == vt:
                    row["forecasts"][r["init_utc"]] = {
                        "label": r["label"],
                        "fhour": p["fhour"],
                        "u_ms": p["u_ms"],
                    }
        vals = [f["u_ms"] for f in row["forecasts"].values()]
        if len(vals) >= 2:
            row["run_spread_ms"] = round(max(vals) - min(vals), 3)
            row["run_mean_ms"] = round(float(np.mean(vals)), 3)
        else:
            row["run_spread_ms"] = None
            row["run_mean_ms"] = vals[0] if vals else None
        if row["actual_u_ms"] is not None and row["forecasts"]:
            row["errors"] = {
                init: round(f["u_ms"] - row["actual_u_ms"], 3)
                for init, f in row["forecasts"].items()
            }
        shift_table.append(row)

    payload = {
        "title": "GFS Forecast Accuracy — 10 hPa 60°N zonal-mean wind",
        "variable": "UGRD at 10 hPa, zonal mean around 60°N (360 longitudes, 1.0° GFS grid)",
        "units": "m/s",
        "positive_wind": (
            "Positive values are westerly (west-to-east). A forecast that is too strong / too fast "
            "means the model overstated the westerly wind."
        ),
        "source": {
            "model": "NOAA/NCEP GFS 1.0° Open Data",
            "kind": "AWS Open Data NOAA GFS bucket noaa-gfs-bdp-pds",
            "base_url": C.GFS_BASE,
            "files": "gfs.tCCz.pgrb2.1p00.fHHH + .idx, byte-range of UGRD:10 mb only",
            "level": "10 hPa (10 mb)",
            "method": "HTTP Range requests of a single GRIB2 message per slice",
            "ecmwf_ifs": "Not included (byte-range only).",
        },
        "fetched_at_ct": fetched_ct,
        "fetched_at_utc": fetched_utc,
        "verification_window": {
            "start_utc": _iso(VERIFY_START),
            "end_utc": _iso(verify_end),
            "cycle": "00Z",
            "lead_hours": list(LEAD_HOURS),
            "note": "VERIFY_END is the latest 00Z at fetch time.",
        },
        "analyses": analyses,
        "metrics_by_lead": metrics_by_lead,
        "summary": {
            "mae_day3_ms": mae3,
            "mae_day3_n": n3,
            "mae_day7_ms": mae7,
            "mae_day7_n": n7,
            "mae_day5_ms": mae5,
            "mae_day5_n": n5,
            "mae_day10_ms": mae10,
            "mae_day10_n": n10,
            "bias_day5_ms": bias5,
            "bias_day5_n": nb5,
            "bias_day7_ms": bias7,
            "bias_day7_n": nb7,
            "bias_day3to7_ms": bias_mid,
            "mae_day3to7_ms": mae_mid,
            "bias_day3to7_n": n_mid,
        },
        "runs": runs,
        "shift_table": shift_table,
        "fetch_stats": {
            "requested": len(jobs),
            "ok": len(results),
            "missing": missing,
            "errors": errors,
            "bytes_downloaded": bytes_total,
            "elapsed_s": round(time.time() - t0, 1),
        },
    }

    out_path = out_dir / OUT_NAME
    out_path.write_text(json.dumps(payload, indent=2))
    info = {
        "file": OUT_NAME,
        "verify_end_utc": _iso(verify_end),
        "elapsed_s": round(time.time() - t0, 1),
    }
    manifest["datasets"][OUT_NAME] = info
    return info


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[1]
    mf: dict = {"datasets": {}}
    main(repo / "data", mf)
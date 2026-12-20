"""HTTP session, byte-range fetch, and shared GRIB index helpers."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import eccodes as ecc
import numpy as np
import requests

from .cycles import CT, now_ct

UA = "PolarVortexExplorer/1.9.0 (research; open-data byte-range)"
RETRIES = 4
TIMEOUT = 45

GFS_BASE = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
GEFS_BASE = "https://noaa-gefs-pds.s3.amazonaws.com"
ECMWF_HOSTS = (
    "https://data.ecmwf.int/forecasts",
    "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com",
)

NI, NJ = 360, 181
LAT_60_INDEX = 30
MS_TO_MPH = 2.2369362920544
G = 9.80665

_TLS = threading.local()


def session() -> requests.Session:
    s = getattr(_TLS, "session", None)
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = UA
        _TLS.session = s
    return s


def fetched_timestamps() -> tuple[str, str]:
    ct = now_ct().strftime("%Y-%m-%d %H:%M:%S CT")
    utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return ct, utc


def fetch_bytes(
    url: str,
    headers: dict | None = None,
    *,
    retries: int = RETRIES,
    timeout: int = TIMEOUT,
    allow_404: bool = False,
) -> bytes | None:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            r = session().get(url, headers=headers, timeout=timeout)
            if allow_404 and r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except requests.HTTPError as e:
            last = e
            if allow_404 and e.response is not None and e.response.status_code == 404:
                return None
            time.sleep(0.6 * (attempt + 1))
        except Exception as e:
            last = e
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"Failed GET {url}: {last}")


def fetch_text(url: str, *, allow_404: bool = False) -> str | None:
    raw = fetch_bytes(url, allow_404=allow_404)
    if raw is None:
        return None
    return raw.decode("utf-8", "replace")


def head_length(url: str, *, retries: int = RETRIES) -> int:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            r = session().head(url, timeout=30)
            r.raise_for_status()
            cl = r.headers.get("Content-Length")
            if not cl:
                raise RuntimeError(f"No Content-Length for {url}")
            return int(cl)
        except Exception as e:
            last = e
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"Failed HEAD {url}: {last}")


def gfs_idx_url(date: str, cycle: str, hour: int) -> str:
    prefix = f"{GFS_BASE}/gfs.{date}/{cycle}/atmos/gfs.t{cycle}z.pgrb2.1p00.f{hour:03d}"
    return prefix + ".idx"


def gfs_grib_url(date: str, cycle: str, hour: int) -> str:
    return gfs_idx_url(date, cycle, hour).removesuffix(".idx")


def parse_gfs_idx(text: str) -> list[dict]:
    rows: list[dict] = []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    for i, ln in enumerate(lines):
        parts = ln.split(":")
        rec = {
            "start": int(parts[1]),
            "var": parts[3] if len(parts) > 3 else "",
            "level": parts[4] if len(parts) > 4 else "",
            "end": int(lines[i + 1].split(":")[1]) - 1 if i + 1 < len(lines) else None,
        }
        rows.append(rec)
    return rows


def parse_ecmwf_index(text: str) -> list[dict]:
    recs: list[dict] = []
    for ln in text.splitlines():
        ln = ln.strip()
        if ln:
            recs.append(json.loads(ln))
    return recs


def find_gfs_record(idx: list[dict], varname: str, level: str) -> dict:
    matches = [r for r in idx if r["var"] == varname and r["level"] == level]
    if not matches:
        raise RuntimeError(f"No {varname} {level} in idx")
    return matches[0]


def range_bytes(grib_url: str, start: int, end: int | None) -> bytes:
    if end is None:
        end = head_length(grib_url) - 1
    data = fetch_bytes(grib_url, headers={"Range": f"bytes={start}-{end}"})
    assert data is not None
    if data[:4] != b"GRIB" or data[-4:] != b"7777":
        raise RuntimeError(f"Incomplete GRIB from {grib_url} ({len(data)} bytes)")
    return data


def fetch_gfs_message(date: str, cycle: str, hour: int, varname: str, level: str) -> bytes:
    idx_url = gfs_idx_url(date, cycle, hour)
    text = fetch_text(idx_url)
    if not text:
        raise RuntimeError(f"Missing idx {idx_url}")
    idx = parse_gfs_idx(text)
    rec = find_gfs_record(idx, varname, level)
    grib_url = gfs_grib_url(date, cycle, hour)
    return range_bytes(grib_url, rec["start"], rec["end"])


def decode_grib_message(msg: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    gid = ecc.codes_new_from_message(msg)
    try:
        ni = int(ecc.codes_get(gid, "Ni"))
        nj = int(ecc.codes_get(gid, "Nj"))
        vals = np.array(ecc.codes_get_values(gid), dtype=np.float64)
        if ni * nj != vals.size:
            raise RuntimeError(f"Unexpected size {vals.size} vs {ni}x{nj}")
        field = vals.reshape((nj, ni))
        lats2d = np.array(ecc.codes_get_array(gid, "latitudes"), dtype=np.float64).reshape((nj, ni))
        lons2d = np.array(ecc.codes_get_array(gid, "longitudes"), dtype=np.float64).reshape((nj, ni))
        meta = {
            "ni": ni,
            "nj": nj,
            "shortName": _codes_str(gid, "shortName"),
            "units": _codes_str(gid, "units"),
            "name": _codes_str(gid, "name"),
            "level": _codes_int(gid, "level"),
        }
        return field, lats2d[:, 0], lons2d[0, :], meta
    finally:
        ecc.codes_release(gid)


def decode_gfs_grid(msg: bytes) -> np.ndarray:
    """Standard 1.0° GFS grid 360×181, 90°N→90°S."""
    field, _, _, meta = decode_grib_message(msg)
    if (meta["ni"], meta["nj"]) != (NI, NJ):
        raise RuntimeError(f"Unexpected grid {meta['ni']}x{meta['nj']}")
    return field


def decode_grib_simple(msg: bytes) -> tuple[np.ndarray, dict[str, Any]]:
    gid = ecc.codes_new_from_message(msg)
    try:
        ni = int(ecc.codes_get(gid, "Ni"))
        nj = int(ecc.codes_get(gid, "Nj"))
        vals = np.array(ecc.codes_get_values(gid), dtype=np.float64)
        meta = {
            "ni": ni,
            "nj": nj,
            "first_lat": float(ecc.codes_get(gid, "latitudeOfFirstGridPointInDegrees")),
            "last_lat": float(ecc.codes_get(gid, "latitudeOfLastGridPointInDegrees")),
            "lat_inc": float(ecc.codes_get(gid, "jDirectionIncrementInDegrees")),
        }
        return vals.reshape((nj, ni)), meta
    finally:
        ecc.codes_release(gid)


def latitudes_from_meta(meta: dict) -> np.ndarray:
    nj = meta["nj"]
    first = meta["first_lat"]
    last = meta["last_lat"]
    if nj == 1:
        return np.array([first], dtype=np.float64)
    return np.linspace(first, last, nj)


def _codes_str(gid, key: str) -> str:
    try:
        return str(ecc.codes_get(gid, key))
    except Exception:
        return ""


def _codes_int(gid, key: str) -> int | None:
    try:
        return int(ecc.codes_get(gid, key))
    except Exception:
        return None


def zonal_mean_u60_field(field: np.ndarray) -> float:
    return float(np.mean(field[LAT_60_INDEX, :]))


def zonal_mean_at_lat(field: np.ndarray, lats: np.ndarray, lat0: float = 60.0) -> float:
    i = int(np.argmin(np.abs(lats - lat0)))
    if abs(float(lats[i]) - lat0) > 0.51:
        raise RuntimeError(f"No latitude near {lat0} (closest {lats[i]})")
    return float(np.mean(field[i, :]))


def write_json(path, obj: Any) -> None:
    import json as _json
    from pathlib import Path

    Path(path).write_text(_json.dumps(obj, separators=(",", ":")))
"""Pack v14_data.json into PV14 version-3 map blob for #pv-maps."""
from __future__ import annotations

import base64
import json
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

MODEL_CODE = {"gfs": 0, "ifs": 1, "aifs": 2}
NY1, NX1 = 181, 360
NY, NX = 91, 180
NY4, NX4 = 46, 90
REC_SIZE = 49 + NY1 * NX1 + NY * NX * 2 + NY4 * NX4 * 2


def unpack_q(obj: dict) -> bytes:
    return zlib.decompress(base64.b64decode(obj["q"]))


def q_to_u8(packed: dict) -> tuple[bytes, float, float]:
    raw = unpack_q(packed)
    return raw, float(packed["min"]), float(packed["max"])


def q_to_i8(packed: dict) -> bytes:
    return unpack_q(packed)


def pack_maps_blob(v14: dict) -> bytes:
    slices: list[bytes] = []
    for model in ("gfs", "ifs", "aifs"):
        runs = v14["models"][model]["runs"]
        items = []
        for rk, run in runs.items():
            cycle = int(run["cycle"])
            for level, hours in run.get("levels", {}).items():
                for hour, sl in hours.items():
                    items.append((cycle, int(hour), int(level), sl, run))
        items.sort(key=lambda t: (-t[0], t[1], t[2]))
        for cycle, hour, level, sl, run in items:
            tmp1_b, tmp1_min, tmp1_max = q_to_u8(sl["tmp1"])
            hgt_b, hgt_min, hgt_max = q_to_u8(sl["hgt"])
            wsp_b, wsp_min, wsp_max = q_to_u8(sl["wspd"])
            u_b = q_to_i8(sl["u"])
            v_b = q_to_i8(sl["v"])
            if len(tmp1_b) != NY1 * NX1:
                raise ValueError(f"tmp1 size {len(tmp1_b)} != {NY1*NX1}")
            if len(hgt_b) != NY * NX:
                raise ValueError(f"hgt size {len(hgt_b)} != {NY*NX}")
            if len(wsp_b) != NY * NX:
                raise ValueError(f"wspd size {len(wsp_b)} != {NY*NX}")
            if len(u_b) != NY4 * NX4 or len(v_b) != NY4 * NX4:
                raise ValueError("uv size mismatch")
            # Use 2° tmp min/max for legacy header slots tmpMin/tmpMax
            tmp_b, tmin_hdr, tmax_hdr = q_to_u8(sl["tmp"])
            header = struct.pack(
                "<BBHB",
                MODEL_CODE[model],
                cycle & 0xFF,
                hour,
                level,
            ) + struct.pack(
                "<10f",
                tmin_hdr,
                tmax_hdr,
                hgt_min,
                hgt_max,
                wsp_min,
                wsp_max,
                float(sl["u60n_ms"]),
                float(sl["tmin_cap_c"]),
                tmp1_min,
                tmp1_max,
            )
            if len(header) != 45:
                raise ValueError(f"header len {len(header)} != 45")
            header = header + b"\x00\x00\x00\x00"
            slices.append(header + tmp1_b + hgt_b + wsp_b + u_b + v_b)

    n = len(slices)
    blob = b"PV14" + bytes([3]) + struct.pack("<H", n) + b"".join(slices)
    if len(blob) != 7 + n * REC_SIZE:
        raise ValueError(f"blob size {len(blob)} != {7 + n * REC_SIZE} (n={n})")
    return blob


def map_runs_meta(v14: dict) -> dict:
    out: dict = {}
    for model, m in v14["models"].items():
        out[model] = {}
        for rk, run in m["runs"].items():
            cyc = str(int(run["cycle"]))
            out[model][cyc] = {
                "init_utc": run["init_utc"],
                "init_ct": run.get("init_ct"),
                "date": run["date"],
                "cycle": run["cycle"],
            }
    return out


def newest_per_model(map_runs: dict) -> dict:
    kept = {}
    for m, runs in map_runs.items():
        newest = max(runs, key=lambda c: runs[c]["init_utc"])
        kept[m] = {newest: runs[newest]}
    return kept


def trim_blob_option_a(
    blob: bytes,
    map_runs: dict,
    *,
    prefer_gfs_cycle: int | None = None,
) -> tuple[bytes, dict]:
    """Keep only newest cycle per model (Option A size trim)."""
    view = blob
    assert view[:4] == b"PV14" and view[4] == 3
    n = struct.unpack_from("<H", view, 5)[0]
    off = 7
    MODELS = ["gfs", "ifs", "aifs"]
    keep_cyc = {m: int(max(map_runs[m], key=lambda c: map_runs[m][c]["init_utc"])) for m in map_runs}
    if prefer_gfs_cycle is not None and "gfs" in map_runs:
        gcy = str(int(prefer_gfs_cycle))
        if gcy in map_runs["gfs"]:
            keep_cyc["gfs"] = int(gcy)
    kept = []
    for _ in range(n):
        model = view[off]
        cyc = view[off + 1]
        if keep_cyc.get(MODELS[model]) == cyc:
            kept.append(view[off : off + REC_SIZE])
        off += REC_SIZE
    trimmed_runs = newest_per_model(map_runs)
    newraw = b"PV14" + bytes([3]) + struct.pack("<H", len(kept)) + b"".join(kept)
    return newraw, trimmed_runs
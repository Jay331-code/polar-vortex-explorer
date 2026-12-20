"""Forecast cycle metadata and candidate / probe helpers."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")

GFS_CYCLE_HOURS = (18, 12, 6, 0)
GEFS_CYCLE_HOURS = (18, 12, 6, 0)
IFS_CYCLE_HOURS = (12, 0)
AIFS_CYCLE_HOURS = (18, 12, 6, 0)

MODEL_STEP_HOURS = {
    "gfs": 6,
    "gefs": 6,
    "ifs": 12,
    "aifs": 6,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def now_ct() -> datetime:
    return utc_now().astimezone(CT)


def cycle_init(date: str, cycle: str) -> datetime:
    return datetime.strptime(date + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc)


def cycle_labels(date: str, cycle: str) -> dict:
    """CT/UTC labels matching embedded JSON in index.html."""
    init = cycle_init(date, cycle)
    init_ct = init.astimezone(CT)
    label_ct = init_ct.strftime("%Y-%m-%d %I:%M %p CT")
    if len(label_ct) > 11 and label_ct[11] == "0":
        label_ct = label_ct[:11] + label_ct[12:]
    return {
        "date": date,
        "hour_utc": int(cycle),
        "label_utc": init.strftime("%Y-%m-%d %H:%M UTC"),
        "label_ct": label_ct,
        "init_iso_utc": init.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def run_key(date: str, cycle: str) -> str:
    return f"{date}T{cycle}z"


def _allowed_hours(model: str) -> tuple[int, ...]:
    if model == "gfs":
        return GFS_CYCLE_HOURS
    if model == "gefs":
        return GEFS_CYCLE_HOURS
    if model == "ifs":
        return IFS_CYCLE_HOURS
    if model == "aifs":
        return AIFS_CYCLE_HOURS
    raise ValueError(f"unknown model {model!r}")


def candidate_cycles(
    model: str,
    *,
    now: datetime | None = None,
    max_cycles: int = 16,
) -> list[tuple[str, str]]:
    """Newest-first (date, cycle) pairs stepping 6h or 12h with model-valid hours."""
    now = now or utc_now()
    step = MODEL_STEP_HOURS[model]
    allowed = set(_allowed_hours(model))
    t = now.replace(minute=0, second=0, microsecond=0)
    t -= timedelta(hours=t.hour % step)

    out: list[tuple[str, str]] = []
    for _ in range(max_cycles * 2):
        if len(out) >= max_cycles:
            break
        cyc = f"{t.hour:02d}"
        if int(cyc) in allowed:
            out.append((t.strftime("%Y%m%d"), cyc))
        t -= timedelta(hours=step)
    return out


def probe_index(
    fetch_text: Callable[[str], str | None],
    cycles: Iterable[tuple[str, str]],
    idx_url_for: Callable[[str, str], str],
    *,
    validate: Callable[[str, str, str], None] | None = None,
) -> tuple[str, str]:
    """Return first (date, cycle) whose index URL returns text.

    fetch_text(url) -> body or None on 404/missing.
  validate(date, cycle, text) may raise to skip a candidate.
    """
    last_err: Exception | None = None
    for date, cycle in cycles:
        url = idx_url_for(date, cycle)
        try:
            text = fetch_text(url)
            if not text:
                continue
            if validate:
                validate(date, cycle, text)
            return date, cycle
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"No usable cycle found (last error: {last_err})")
#!/usr/bin/env python3
"""Run all Polar Vortex Explorer v1.9.0 data fetchers into data/."""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import fetch_accuracy
import fetch_gas
import fetch_gefs_ssw
import fetch_gfs_wind
import fetch_maps
import fetch_vertical


FETCHERS = [
    ("gfs_wind", fetch_gfs_wind),
    ("maps", fetch_maps),
    ("gefs_ssw", fetch_gefs_ssw),
    ("vertical", fetch_vertical),
    ("gas", fetch_gas),
    ("accuracy", fetch_accuracy),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh Polar Vortex Explorer embedded JSON data")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data",
        help="Output directory (default: repo data/)",
    )
    parser.add_argument("--skip-accuracy", action="store_true", help="Skip accuracy_data.json (slow)")
    args = parser.parse_args()

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict = {
        "title": "Polar Vortex Explorer v1.9.0 data manifest",
        "refreshed_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "out_dir": str(out_dir),
        "datasets": {},
        "errors": {},
    }

    exit_code = 0
    for name, mod in FETCHERS:
        if name == "accuracy" and args.skip_accuracy:
            print("Skipping accuracy fetch (--skip-accuracy)")
            manifest["accuracy"] = "skipped"
            continue
        print(f"\n=== {name} ===")
        try:
            mod.main(out_dir, manifest)
        except Exception as e:
            exit_code = 1
            manifest["errors"][name] = str(e)
            traceback.print_exc()
            print(f"FAILED {name}: {e}")

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))
    print(f"\nWrote {manifest_path}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
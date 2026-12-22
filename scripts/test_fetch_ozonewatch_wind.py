#!/usr/bin/env python3
"""Parser and failure-path tests for the Ozone Watch wind fetcher. No network."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import fetch_ozonewatch_wind as oz


SAMPLE = """Name: 60N Zonal Mean Zonal Wind
Units: m s!U-1!N
Level: 10 hPa
Source: MERRA2 (Data starting 2026-12-01 are from GEOS FP)
Missing: -9999.0
Climatology: 1978/1979 to 2025/2026
Date            Data   Minimum     10%     30%    Mean     70%     90% Maximum   Fcst
2026-11-30     34.23     10.0     12.0    20.0    25.0    30.0    40.0    50.0      0
2026-12-01     32.77     10.0     12.0    20.0    25.0    30.0    40.0    50.0      0
2026-12-02    -9999.0    10.0     12.0    20.0    25.0    30.0    40.0    50.0     -1
2026-12-19     40.10     10.0     12.0    20.0    25.0    30.0    40.0    50.0      0
2026-12-20     46.66     10.0     12.0    20.0    25.0    30.0    40.0    50.0      6
"""

# A tiny July-June file is not what build_payload expects (it needs 2026-01-01
# onward). The parser test uses SAMPLE; the series test builds rows directly.


class ParseTests(unittest.TestCase):
    def test_units_and_products(self) -> None:
        parsed = oz.parse_ozone_text(
            SAMPLE,
            url="https://example.test/u60n_10_2026_merra2.txt",
            http_status=200,
            nbytes=120,
        )
        self.assertEqual(parsed["stored_units"], "m/s")
        self.assertIn("m s^-1", parsed["units_note"])
        self.assertEqual(parsed["geos_fp_from"], "2026-12-01")
        self.assertEqual(parsed["n_missing_excluded"], 1)
        self.assertEqual(parsed["n_forecast_excluded"], 1)
        by = {row["date"]: row for row in parsed["rows"]}
        self.assertEqual(set(by), {"2026-11-30", "2026-12-01", "2026-12-19"})
        self.assertEqual(by["2026-11-30"]["product"], "merra2")
        self.assertEqual(by["2026-12-01"]["product"], "geos_fp")
        self.assertEqual(by["2026-12-01"]["u_ms"], 32.77)
        self.assertNotIn("2026-12-20", by)

    def test_mph_header_converts(self) -> None:
        text = SAMPLE.replace("Units: m s!U-1!N", "Units: mph")
        parsed = oz.parse_ozone_text(text, url="u", http_status=200, nbytes=1)
        # 34.23 mph → m/s
        self.assertAlmostEqual(parsed["rows"][0]["u_ms"], round(34.23 * oz.MPH_TO_MS, 2))


class YearTests(unittest.TestCase):
    def test_december_2026_checks_2025_2026_and_probes_2027(self) -> None:
        required, optional = oz.years_to_fetch(date(2026, 12, 22))
        self.assertEqual(required, [2025, 2026])
        self.assertEqual(optional, [2027])

    def test_spring_2026_only_requires_the_2025_season_file(self) -> None:
        required, optional = oz.years_to_fetch(date(2026, 4, 1))
        self.assertEqual(required, [2025])
        self.assertEqual(optional, [2026])

    def test_filename_year_is_the_july_that_opens_the_season(self) -> None:
        self.assertEqual(oz.season_file_year(date(2026, 3, 18)), 2025)
        self.assertEqual(oz.season_file_year(date(2026, 7, 1)), 2026)
        self.assertEqual(oz.season_file_year(date(2026, 12, 22)), 2026)


def _row(iso: str, value: float, product: str = "merra2") -> dict:
    return {"date": iso, "u_ms": value, "product": product, "day": date.fromisoformat(iso)}


class PayloadTests(unittest.TestCase):
    def test_continuous_series_stops_at_first_gap_and_marks_geos(self) -> None:
        rows = []
        day = date(2026, 1, 1)
        while day <= date(2026, 12, 19):
            product = "geos_fp" if day >= date(2026, 12, 1) else "merra2"
            rows.append(_row(day.isoformat(), 1.25, product))
            day = date.fromordinal(day.toordinal() + 1)
        # A forecast-only day must not extend the series: leave 2026-12-20 out.
        parsed = {
            "url": "https://example.test/a.txt",
            "http_status": 200,
            "bytes": 10,
            "source_header": "MERRA2 (Data starting 2026-12-01 are from GEOS FP)",
            "units_header": "m s!U-1!N",
            "units_note": "m/s",
            "geos_fp_from": "2026-12-01",
            "n_analysis": len(rows),
            "n_forecast_excluded": 2,
            "n_missing_excluded": 0,
            "rows": rows,
        }
        payload = oz.build_payload([parsed], fetched_at="2026-12-22T00:00:00Z")
        self.assertEqual(payload["start"], "2026-01-01")
        self.assertEqual(payload["end"], "2026-12-19")
        self.assertEqual(payload["n_days"], len(payload["u_ms"]))
        self.assertEqual(payload["geos_fp_from"], "2026-12-01")
        self.assertEqual(payload["products"][-1]["id"], "geos_fp")
        self.assertEqual(payload["handoff_date"], "2026-03-17")
        self.assertNotEqual(payload["r1_archive_file"], "data/current_season_ozonewatch.json")
        # Does not embed the frozen archive path as something to overwrite.
        self.assertTrue(payload["r1_archive_file"].endswith("historical_60n_10hpa_1958-2025.json"))

    def test_refuses_a_series_that_never_reaches_the_handoff(self) -> None:
        rows = [_row("2026-01-01", 1.0), _row("2026-01-02", 1.0)]
        parsed = {
            "url": "u",
            "http_status": 200,
            "bytes": 1,
            "source_header": "MERRA2",
            "units_header": "m s!U-1!N",
            "units_note": "m/s",
            "geos_fp_from": None,
            "n_analysis": 2,
            "n_forecast_excluded": 0,
            "n_missing_excluded": 0,
            "rows": rows,
        }
        with self.assertRaises(oz.FetchError):
            oz.build_payload([parsed], fetched_at="t")


class KeepPreviousTests(unittest.TestCase):
    def test_required_outage_keeps_the_committed_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "current_season_ozonewatch.json"
            out.write_text('{"kept":true}', encoding="utf-8")
            r1 = Path(tmp) / "historical_60n_10hpa_1958-2025.json"
            r1.write_text("{}", encoding="utf-8")

            def boom(url: str):
                raise oz.FetchError("timed out")

            with mock.patch.object(oz, "OUT", out), mock.patch.object(oz, "R1_JSON", r1), mock.patch.object(
                oz, "_request", side_effect=boom
            ):
                code = oz.main()
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.read_text()), {"kept": True})
            self.assertEqual(r1.read_text(), "{}")


if __name__ == "__main__":
    unittest.main()

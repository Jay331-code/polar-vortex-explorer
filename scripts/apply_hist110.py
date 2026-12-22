#!/usr/bin/env python3
"""Inject Historical Chart Mode UI into the v1.8.7 template and root index.html."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHES = Path(__file__).resolve().parent / "patches"
TARGETS = [ROOT / "templates" / "index.v187.html", ROOT / "index.html"]

OLD_CARD = """    <section class="card panel">
      <h2>Wind at 60°N, 10 hPa <span class="win-tag">16 days</span></h2>
      <p class="desc one">West-to-east wind around the Arctic, 19 miles up. Below 0 means the winds have reversed.</p>
      <div class="chart-box"><canvas id="windChart"></canvas></div>
    </section>"""


ABOUT_OLD = (
    "so values differ slightly from ERA5 (Europe's flagship historical weather archive). "
)
ABOUT_NEW = (
    ABOUT_OLD
    + "Days after December 31, 2025 on this historical wind chart continue with "
    + "<strong>NASA Ozone Watch MERRA-2 / GEOS FP</strong> (free, no API key). "
    + "The March 17, 2026 marker is the NCEP Reanalysis 1 cutoff; the frozen 1958–2025 archive file is not changed. "
)


def bump_visible_version(html: str) -> str:
    html = html.replace("Polar Vortex Explorer v1.11.0", "Polar Vortex Explorer v1.12.0")
    html = html.replace("Polar Vortex Explorer · v1.11.0", "Polar Vortex Explorer · v1.12.0")
    html = html.replace("Polar Vortex Explorer v1.10.0", "Polar Vortex Explorer v1.12.0")
    html = html.replace("Polar Vortex Explorer · v1.10.0", "Polar Vortex Explorer · v1.12.0")
    return html


def inject(html: str) -> str:
    css = (PATCHES / "hist110.css").read_text(encoding="utf-8")
    js = (PATCHES / "hist110.js").read_text(encoding="utf-8")
    card = (PATCHES / "hist110_card.html").read_text(encoding="utf-8").rstrip() + "\n"

    if "Historical Polar Vortex Chart Mode */" in html:
        html = re.sub(
            r"/\* v1\.1[0-9]\.[0-9]+ Historical Polar Vortex Chart Mode \*/.*?(?=/\* v1\.11\.0 Historical 3D|</style>)",
            css + "\n",
            html,
            count=1,
            flags=re.S,
        )
    else:
        html = html.replace("</style>", css + "\n</style>", 1)

    card_start = html.find('<section class="card panel" id="windCard">')
    if card_start >= 0:
        card_end = html.find("</section>", card_start)
        if card_end < 0:
            raise SystemExit("windCard section is not closed")
        card_end += len("</section>")
        html = html[:card_start] + card.rstrip() + html[card_end:]
    else:
        if OLD_CARD not in html:
            raise SystemExit("wind chart card markup not found")
        html = html.replace(OLD_CARD, card, 1)

    if 'id="pv-ozone"' not in html:
        html = html.replace(
            '<script id="pv-hist"',
            '<script id="pv-ozone" type="application/json">{}</script>\n<script id="pv-hist"',
            1,
        )

    if 'id="pv-hist"' not in html:
        html = html.replace(
            '<script id="pv-data"',
            '<script id="pv-ozone" type="application/json">{}</script>\n'
            '<script id="pv-hist" type="application/json">{}</script>\n<script id="pv-data"',
            1,
        )

    block = "<script>\n" + js + "\n</script>\n"
    if "Historical Polar Vortex Chart Mode" not in html:
        html = html.replace("</body>", block + "</body>", 1)
    else:
        html = re.sub(
            r"<script>\n// v1\.1[0-9]\.[0-9]+ — Historical Polar Vortex Chart Mode.*?</script>\n",
            lambda _m: block,
            html,
            count=1,
            flags=re.S,
        )
    if "NASA Ozone Watch MERRA-2 / GEOS FP" not in html and ABOUT_OLD in html:
        html = html.replace(ABOUT_OLD, ABOUT_NEW, 1)
    return bump_visible_version(html)


def main() -> None:
    for path in TARGETS:
        html = path.read_text(encoding="utf-8")
        path.write_text(inject(html), encoding="utf-8")
        print(f"Patched {path}")


if __name__ == "__main__":
    main()

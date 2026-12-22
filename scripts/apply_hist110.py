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


def inject(html: str) -> str:
    css = (PATCHES / "hist110.css").read_text(encoding="utf-8")
    js = (PATCHES / "hist110.js").read_text(encoding="utf-8")
    card = (PATCHES / "hist110_card.html").read_text(encoding="utf-8").rstrip() + "\n"

    if "Historical Polar Vortex Chart Mode */" in html:
        html = re.sub(
            r"/\* v1\.1[01]\.0 Historical Polar Vortex Chart Mode \*/.*?(?=/\* v1\.11\.0 Historical 3D|</style>)",
            css + "\n",
            html,
            count=1,
            flags=re.S,
        )
    else:
        html = html.replace("</style>", css + "\n</style>", 1)

    if 'id="windCard"' not in html:
        if OLD_CARD not in html:
            raise SystemExit("wind chart card markup not found")
        html = html.replace(OLD_CARD, card, 1)

    if 'id="pv-hist"' not in html:
        html = html.replace(
            '<script id="pv-data"',
            '<script id="pv-hist" type="application/json">{}</script>\n<script id="pv-data"',
            1,
        )

    block = "<script>\n" + js + "\n</script>\n"
    if "Historical Polar Vortex Chart Mode (1958–2025)" not in html:
        html = html.replace("</body>", block + "</body>", 1)
    else:
        html = re.sub(
            r"<script>\n// v1\.1[01]\.0 — Historical Polar Vortex Chart Mode \(1958–2025\).*?</script>\n",
            block,
            html,
            count=1,
            flags=re.S,
        )
    return html


def main() -> None:
    for path in TARGETS:
        html = path.read_text(encoding="utf-8")
        path.write_text(inject(html), encoding="utf-8")
        print(f"Patched {path}")


if __name__ == "__main__":
    main()

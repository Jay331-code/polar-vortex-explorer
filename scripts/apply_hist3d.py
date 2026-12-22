#!/usr/bin/env python3
"""Inject Historical 3D playback UI into the v1.8.7 template and root index.html."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHES = Path(__file__).resolve().parent / "patches"
TARGETS = [ROOT / "templates" / "index.v187.html", ROOT / "index.html"]
CATALOG = PATCHES / "hist3d_catalog.json"
CSS_MARK = "/* v1.11.0 Historical 3D polar vortex playback */"
JS_MARK = "v1.11.0 — on-demand 3D playback"
CARD_MARK = 'id="hist3dCard"'


FAVICON = (
    '<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' '
    "viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='13' fill='%2308090A' "
    "stroke='%235ec8e8' stroke-width='2'/%3E%3C/svg%3E\">"
)


def bump_visible_version(html: str) -> str:
    html = html.replace(
        "<title>Polar Vortex Explorer v1.10.0</title>",
        "<title>Polar Vortex Explorer v1.11.0</title>",
    )
    html = html.replace(
        "<title>Polar Vortex Explorer v1.8.7</title>",
        "<title>Polar Vortex Explorer v1.11.0</title>",
    )
    html = html.replace(
        "Polar Vortex Explorer · v1.10.0",
        "Polar Vortex Explorer · v1.11.0",
    )
    html = html.replace(
        "Polar Vortex Explorer · v1.8.7",
        "Polar Vortex Explorer · v1.11.0",
    )
    if 'rel="icon"' not in html:
        html = html.replace("</title>", "</title>\n" + FAVICON, 1)
    return html


def inject(html: str, catalog: str) -> str:
    css = (PATCHES / "hist3d.css").read_text(encoding="utf-8").rstrip() + "\n"
    js = (PATCHES / "hist3d.js").read_text(encoding="utf-8").rstrip() + "\n"
    card = (PATCHES / "hist3d_card.html").read_text(encoding="utf-8").rstrip() + "\n"

    if CSS_MARK in html:
        start = html.find(CSS_MARK)
        end = html.find("</style>", start)
        html = html[:start] + css + html[end:]
    else:
        html = html.replace("</style>", css + "</style>", 1)

    anchor = '<section class="card panel" id="vortexGraphsExtra">'
    if CARD_MARK in html:
        start = html.find('<section class="card panel" id="hist3dCard"')
        end = html.find(anchor, start)
        if start < 0 or end < 0:
            raise SystemExit("historical 3D card markers not found")
        html = html[:start] + card + "\n    " + html[end:]
    else:
        if anchor not in html:
            raise SystemExit("vortex graphs card not found")
        html = html.replace(anchor, card + "\n    " + anchor, 1)

    block = (
        '<script id="pv-hist3d-catalog" type="application/json">'
        + catalog
        + "</script>\n<script>\n"
        + js
        + "</script>\n"
    )
    if JS_MARK in html:
        start = html.find('<script id="pv-hist3d-catalog"')
        end = html.find("</script>\n", html.find(JS_MARK))
        # the JS block's closing script tag
        end = html.find("</script>", html.find(JS_MARK))
        if start < 0 or end < 0:
            raise SystemExit("historical 3D script markers not found")
        html = html[:start] + block + html[end + len("</script>") :]
    else:
        html = html.replace("</body>", block + "</body>", 1)
    return bump_visible_version(html)


def main() -> None:
    if not CATALOG.exists():
        raise SystemExit(f"Missing {CATALOG}. Run scripts/build_historical_3d.py first.")
    catalog = json.dumps(json.loads(CATALOG.read_text(encoding="utf-8")), separators=(",", ":"))
    catalog = catalog.replace("</", "<\\/")
    for path in TARGETS:
        html = path.read_text(encoding="utf-8")
        path.write_text(inject(html, catalog), encoding="utf-8")
        print(f"Patched {path}")


if __name__ == "__main__":
    main()

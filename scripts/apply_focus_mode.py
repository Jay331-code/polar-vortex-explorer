#!/usr/bin/env python3
"""Inject v1.13.0 button-triggered focus mode into index.html and the build template.

Idempotent: re-running replaces the previously injected blocks between the
FOCUS_MODE markers instead of adding duplicates. Also applies three tiny,
idempotent sizing hooks so the vortex globe, historical globe, and vertical
view grow when they are shown inside the focus view.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHES = Path(__file__).resolve().parent / "patches"
TARGETS = [ROOT / "index.html", ROOT / "templates" / "index.v187.html"]

CSS_START = "<!-- FOCUS_MODE_CSS_START -->"
CSS_END = "<!-- FOCUS_MODE_CSS_END -->"
JS_START = "<!-- FOCUS_MODE_JS_START -->"
JS_END = "<!-- FOCUS_MODE_JS_END -->"

VERSION_SWAPS = [
    ("<title>Polar Vortex Explorer v1.12.0</title>", "<title>Polar Vortex Explorer v1.13.0</title>"),
    ("Polar Vortex Explorer · v1.12.0", "Polar Vortex Explorer · v1.13.0"),
]

# (original, patched) sizing hooks. Each patched string contains a focus-mode marker.
HOOKS = [
    # Vortex globe: inside the focus view, size from the focus panel's own width and the
    # viewport height (minus the modal header), never smaller than the normal in-page size.
    (
        'if(xs()){let s=Math.min(window.innerWidth-',
        'if(xs()||(i.closest&&i.closest(".pv-focus-body"))){let F=!!(i.closest&&i.closest(".pv-focus-body"))&&!xs(),FW=Math.max(220,i.clientWidth-parseFloat(t.paddingLeft)-parseFloat(t.paddingRight)),FH=Math.max(220,window.innerHeight-110),FB=T.split?n?Math.floor(Math.min(460,(e-32)/2)):460:n?Math.round(e*.9):window.innerWidth>=1400?640:560,FSB=T.split?Math.floor(Math.min(460,(e-32)/2)):Math.round(e*.9);let s=F?Math.max(Math.min(FW,FH),T.split?FSB:FB):Math.min(window.innerWidth-',
    ),
    (
        'return T.split?Math.floor(Math.min((window.innerWidth-200)/2,window.innerHeight-170)):Math.floor(s)}return T.split?n?',
        'return T.split?Math.floor(F?Math.max(Math.min((FW-24)/2,FH),FSB):Math.min((window.innerWidth-200)/2,window.innerHeight-170)):Math.floor(s)}return T.split?n?',
    ),
    # Historical vortex globe: lift the 560 px cap inside the focus view.
    (
        'var css = Math.max(240, Math.min(560, Math.floor(stage.clientWidth || 480)));',
        'var css = Math.max(240, Math.min((stage.closest && stage.closest(".pv-focus-body")) ? Math.max(560, Math.min(stage.clientWidth || 480, (window.innerHeight || 800) - 330)) : 560, Math.floor(stage.clientWidth || 480)));',
    ),
    # Vertical view curtain: fixed 520 px tall normally; taller inside the focus view.
    (
        'const cssH = 520;',
        'const cssH = (canvas.closest && canvas.closest(".pv-focus-body")) ? Math.max(520, Math.round((window.innerHeight || 800) * 0.68)) : 520;',
    ),
]


def strip_block(html: str, start: str, end: str) -> str:
    while start in html:
        a = html.find(start)
        b = html.find(end, a)
        if b < 0:
            raise SystemExit(f"marker {start} has no matching {end}")
        b += len(end)
        # swallow one trailing newline
        if html[b:b + 1] == "\n":
            b += 1
        if html[a - 1:a] == "\n" and start == CSS_START:
            a -= 1
        html = html[:a] + html[b:]
    return html


def inject(html: str) -> str:
    css = (PATCHES / "focus_mode.css").read_text(encoding="utf-8").rstrip() + "\n"
    js = (PATCHES / "focus_mode.js").read_text(encoding="utf-8").rstrip() + "\n"

    html = strip_block(html, CSS_START, CSS_END)
    html = strip_block(html, JS_START, JS_END)

    if "</style>" not in html or "</body>" not in html:
        raise SystemExit("expected </style> and </body> in html")
    # Own <style> after the main stylesheet so later patch scripts that rewrite
    # up to </style> cannot remove it.
    css_block = f"{CSS_START}\n<style id=\"pv-focus-mode-css\">\n{css}</style>\n{CSS_END}\n"
    a = html.find("</style>") + len("</style>")
    html = html[:a] + "\n" + css_block + html[a:]

    js_block = f"{JS_START}\n<script id=\"pv-focus-mode-js\">\n{js}</script>\n{JS_END}\n"
    html = html.replace("</body>", js_block + "</body>", 1)

    for old, new in HOOKS:
        if new in html:
            continue
        n = html.count(old)
        if n != 1:
            raise SystemExit(f"sizing hook anchor found {n} times: {old[:60]}")
        html = html.replace(old, new, 1)

    for old, new in VERSION_SWAPS:
        html = html.replace(old, new)
    return html


def main() -> None:
    for path in TARGETS:
        if not path.exists():
            print(f"skip missing {path}")
            continue
        before = path.read_text(encoding="utf-8")
        after = inject(before)
        path.write_text(after, encoding="utf-8")
        print(f"Patched {path.relative_to(ROOT)} ({len(before)} -> {len(after)} chars)")


if __name__ == "__main__":
    main()

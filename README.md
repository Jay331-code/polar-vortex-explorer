# Polar Vortex Explorer v1.8.7

Phase 1 lift-and-host repository for the standalone **Polar Vortex Explorer** web app (WebGL 3D globe, GFS/GEFS polar data, isotherms, wind flow, Seviour et al. 2013 vortex classification).

## Repository layout

| Path | Description |
|------|-------------|
| [`index.html`](index.html) | **Untouched v1.8.7 live app** — copied verbatim from the single-file release (~8.3 MB). No bundler or transform; serve as static HTML. |
| [`sources/`](sources/) | Original v1.8.5–v1.8.7 **build and patch scripts** (`build_v185.py`, `build_v186.py`, `build_v187.py`, `pv186.js`, `pv187.js`, `early187.js`, `wiring187.js`) for version control and a future Phase 2 modular refactor. |

## Run locally

From the repository root:

```bash
# Python 3
python3 -m http.server 8080

# or Node (npx)
npx --yes serve -l 8080
```

Open **http://localhost:8080/** in a browser. The app loads built-in GFS/GEFS runs and may fetch live data over the network.

## Live preview

**https://jay331-code.github.io/polar-vortex-explorer/** (GitHub Pages, `main` branch)

Canonical private git remote (Cursor Origin): `https://origin.cursor.com/git/jay-fc9wr/polar-vortex-explorer.git`

## Phase 2 (not in this repo yet)

Modularizing the monolithic `index.html` will use the scripts under `sources/` as reference; behavior of the served app should remain unchanged until that work is done explicitly.
# Polar Vortex Explorer v1.11.0

Standalone **Polar Vortex Explorer** with a twice-daily **GitHub Actions** data refresh (NOAA GFS/GEFS + ECMWF IFS/AIFS open data) and **GitHub Pages** deploy from `dist/` (no huge HTML commits on `main`).

## Layout

| Path | Purpose |
|------|---------|
| `templates/index.v187.html` | Frozen **v1.8.7** UI shell (WebGL globe, charts, theme) |
| `scripts/refresh_all.py` | Fetches all datasets into `data/` (+ `data/manifest.json`) |
| `scripts/build_v190.py` | Bakes fresh data into **`dist/index.html`** (and can update root `index.html` when run locally) |
| `scripts/fetch_*.py` | Per-dataset NOAA/ECMWF byte-range fetchers |
| `scripts/fetch_historical_r1.py` | One-time 1958–2025 R1 60°N 10 hPa u-wind series |
| `sources/historical_60n_10hpa_1958-2025.json` | Static historical zonal-mean u (u-only) |
| `scripts/build_historical_3d.py` | One-time real R1 grids for eight historical 3D events |
| `data/historical-3d/` | Lazy-loaded event bundles and `manifest.json` |
| `scripts/requirements.txt` | Python deps (`eccodes`, `numpy`, `requests`) |
| `.github/workflows/refresh-data.yml` | Cron refresh + Pages deploy |

## Local development

```bash
pip install -r scripts/requirements.txt
# Ubuntu: sudo apt-get install libeccodes0 libeccodes-dev

python3 scripts/refresh_all.py              # all 6 datasets
python3 scripts/refresh_all.py --skip-accuracy   # afternoon-style run

python3 scripts/fetch_historical_r1.py   # once, if the historical JSON is missing
python3 scripts/build_v190.py
python3 -m http.server 8080
# open http://localhost:8080/dist/
```

## v1.11.0 behavior

- **Historical 3D playback** inside Historical Mode: eight curated Reanalysis 1 events (10 hPa height and temperature, 850 hPa cold air).
- Event bundles live in `data/historical-3d/` and download only after you select an event. Build them once with `python3 scripts/build_historical_3d.py`.
- Play, pause, 1×/2×/4×, and the date scrubber stay on the same day as the 1958–2025 wind chart. Live forecast mode is unchanged.

## v1.10.0 behavior

- **Historical chart mode** on the Wind at 60°N card: Live (16-day GFS) or Historical (1958–2025 Reanalysis 1).
- Globe, KPI cards, and forecast maps stay on the live/forecast snapshot.

## v1.9.0 behavior

- **No auto NOAA download on page open** — manual **Refresh GFS now** only (~105 MB).
- **Per-model cycle stamps** (GFS, IFS, AIFS, GEFS) in the status banner.
- **Mobile chart detail** banners dismiss on scroll / outside tap.
- GitHub Actions: **07:30 UTC** full refresh (incl. accuracy); **19:30 UTC** skips accuracy.

## GitHub Pages setup (Jay)

1. Repo **Settings → Pages → Build and deployment → Source: GitHub Actions** (not “Deploy from branch”).
2. After the first successful `Refresh Polar Vortex data` workflow, the site serves `dist/index.html` from the workflow artifact.

Live site (until Actions deploy): [jay331-code.github.io/polar-vortex-explorer](https://jay331-code.github.io/polar-vortex-explorer/) — update via workflow after switching Pages source.

## Phase 2

Modular refactor scripts remain under `sources/` (v1.8.5–v1.8.7 patch history).
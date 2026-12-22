# Polar Vortex Explorer v1.12.0

Standalone **Polar Vortex Explorer** with a twice-daily **GitHub Actions** data refresh (NOAA GFS/GEFS + ECMWF IFS/AIFS open data) and **GitHub Pages** deploy from `dist/` (no huge HTML commits on `main`).

## Layout

| Path | Purpose |
|------|---------|
| `templates/index.v187.html` | Frozen **v1.8.7** UI shell (WebGL globe, charts, theme) |
| `scripts/refresh_all.py` | Fetches all datasets into `data/` (+ `data/manifest.json`) |
| `scripts/build_v190.py` | Bakes fresh data into **`dist/index.html`** (and can update root `index.html` when run locally) |
| `scripts/fetch_*.py` | Per-dataset NOAA/ECMWF byte-range fetchers |
| `scripts/fetch_historical_r1.py` | One-time 1958–2025 R1 60°N 10 hPa u-wind series |
| `sources/historical_60n_10hpa_1958-2025.json` | Frozen NCEP/NCAR Reanalysis 1 archive (not updated) |
| `scripts/fetch_ozonewatch_wind.py` | NASA Ozone Watch daily 60°N 10 hPa wind from 2026-01-01 |
| `data/current_season_ozonewatch.json` | MERRA-2 / GEOS FP analysis days, kept if a fetch fails |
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
python3 scripts/fetch_ozonewatch_wind.py  # NASA Ozone Watch; keeps the previous file if NASA is down
python3 scripts/build_v190.py
python3 -m http.server 8080
# open http://localhost:8080/dist/
```

## v1.12.0 behavior

- **NASA Ozone Watch daily wind** extends Historical Chart Mode past the frozen Reanalysis 1 archive, which ends 2025-12-31. That archive file is not modified.
- Season files are `u60n_10_{July year}_merra2.txt` (2025 covers March–June 2026; 2026 covers the current winter). Forecast leads in those files are dropped.
- The chart line is dashed after the handoff date in the Ozone Watch JSON (currently **Mar 17, 2026**). Days from 2026-01-01 through 2026-11-30 are labeled **MERRA-2 · NASA Ozone Watch**. Days on or after 2026-12-01 are labeled **GEOS FP · NASA Ozone Watch**. Through 2025-12-31 the label stays **NCEP/NCAR Reanalysis 1**.
- An Ozone Watch outage keeps `data/current_season_ozonewatch.json` and does not fail the GFS/ECMWF refresh.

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
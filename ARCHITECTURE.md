# Architecture

```
Browser (static files, :5112)
   │  JSON over HTTP
FastAPI (:8112) ── SQLite (data/app.sqlite)
   ├── ingest workers ── rasterio windowed reads ──> Planetary Computer HREA COGs (signed, keyless)
   ├── indicators ─────────────────────────────────> World Bank API
   ├── places (cached, 1 req/s) ───────────────────> OSM Nominatim
   └── stats (numpy)
Map tiles go straight from the browser to Planetary Computer's tile API and OSM.
```

## Decisions (ADR summary)

| Decision | Chosen | Considered | Why |
|---|---|---|---|
| Nighttime-lights source | HREA `light-composite` on Planetary Computer | NASA Black Marble VNP46A4 (needs Earthdata login, HDF5), EOG VNL v2.1 (needs EOG login, multi-GB global files), World Bank Light Every Night (nightly swaths, heavy compositing), Earth Engine (needs Google project) | Only tested source that is keyless, cloud-optimised and already composited per year. Cost: ends in 2019 and covers 89 countries. |
| Raster access | `rasterio` windowed reads over HTTP | `rio-tiler`, `odc-stac`/`xarray`, raw GDAL | Wheels exist for Python 3.13 (run and tested on 3.13.16: rasterio 1.5.2, GDAL 3.12.2); smallest install (92 MB venv); nothing stored on disk. |
| Language and API | Python + FastAPI | Flask, Node | The raster and numeric work is Python; FastAPI gives validation and docs for free. |
| Database | SQLite (stdlib) | Postgres/PostGIS, DuckDB | A few thousand rows, single user, zero setup, fits the disk limit. No spatial queries are needed because regions are bounding boxes. |
| Statistics | numpy, hand-written and unit-tested | scipy, statsmodels | Needs only Pearson, Spearman, Fisher CI, bootstrap and one-variable OLS; avoids about 100 MB of dependencies on a machine with 5.6 GB free. |
| Frontend | Static HTML + ES modules, vendored Leaflet and uPlot | React/Vite, MapLibre GL | No `node_modules` (disk), no build step, and the app is five views. |
| Map imagery | Planetary Computer tile API for the same HREA items | Rendering tiles ourselves, NASA GIBS | The map shows the exact rasters the numbers come from. GIBS kept as a fallback layer. |
| HTTP client | `httpx` | `urllib`, `requests` | The system Python has no CA bundle; httpx ships with certifi so TLS verification stays on. |

## Data flow and honesty
Each stored light row keeps the source item id and retrieval time; every external fetch is logged in a provenance table. Both sources are `historical`; rows served from SQLite are additionally marked `cached`. Nothing is synthetic. The light values are on a log-like scale whose exact transform the catalog does not document; the UI and `LIMITATIONS.md` say so.

## Not tested
Docker (not installed on this machine).

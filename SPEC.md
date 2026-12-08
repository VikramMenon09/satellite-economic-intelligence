# Build spec: Satellite Economic Intelligence (Project 12)

This file is the contract between backend and frontend.

## Verified facts (checked 2026-12-07, do not re-derive)

- Interpreter: `.venv.nosync` (Python 3.13.16, made by `run.sh` with `uv venv --python 3.13`; `.venv` is a symlink to it). `numpy 2.5.5`, `rasterio 1.5.2`, `httpx`, `certifi`, `truststore` are installed and work.
- **TLS:** this Python has no default CA bundle, so `urllib` fails with `CERTIFICATE_VERIFY_FAILED`. Use `httpx` (it uses certifi). Never disable verification.
- Nighttime lights source: Planetary Computer collection `hrea`, asset `light-composite` (file `<Country>_rade9lnmu_<year>.tif`), annual 2012–2019, 89 countries, CC-BY-4.0, EPSG:4326, about 0.0041667° pixels, float32, nodata about -3.4e38, overviews 2 and 4, 512 blocks.
  - List items: `POST https://planetarycomputer.microsoft.com/api/stac/v1/search` body `{"collections":["hrea"],"limit":250}`, follow the `next` link (711 items). Item id looks like `HREA_Kenya_2019_v1`; country name is the middle part (`Burkina_Faso`, `DR_Congo`, `Ivory_Coast`, `Congo_Republic`, `Cape_Verde`, `Hong_Kong`, `South_Korea`, `Timor-Leste`, `Guinea-Bissau`, ...).
  - Sign: `GET https://planetarycomputer.microsoft.com/api/sas/v1/token/hrea` → `{"token": ...}`; append `?<token>` to the asset href. Token lasts about a day; cache it and refresh on 403.
  - Read: `rasterio.open(signed_url)` inside `rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3")`. A 96×120 window took 3–4 s; a whole Kenya raster (1914×2361) is fine. Large countries must be read in row strips, never all at once, and nothing is written to disk.
  - Values are on a log-like scale: Kenya 2019 percentiles p50 0.976, p95 1.032, p99 1.268, p99.9 2.655, max about 4.9. Background is about 0.97. The exact transform is not documented in the catalog, so say so in the UI and docs.
  - Map tiles (real imagery, keyless): `https://planetarycomputer.microsoft.com/api/data/v1/collections/hrea/items/{item_id}/tiles/WebMercatorQuad/{z}/{x}/{y}@1x?assets=light-composite&colormap_name=magma&rescale=0.9,4`
- Economic source: World Bank API, one indicator per call: `https://api.worldbank.org/v2/country/all/indicator/{id}?format=json&date=2012:2019&per_page=20000`. Indicators: `NY.GDP.MKTP.KD` (GDP, constant 2015 US$), `NY.GDP.MKTP.PP.KD` (GDP PPP), `SP.POP.TOTL` (population), `EG.ELC.ACCS.ZS` (electricity access %), `EG.USE.ELEC.KH.PC` (kWh per person, sparse). Country list with ISO3: `https://api.worldbank.org/v2/country?format=json&per_page=400`. Do not combine indicators with `;`.
- Place search: Nominatim `https://nominatim.openstreetmap.org/search?q=..&format=json&limit=5`, max 1 request per second, send `User-Agent: satellite-economic-intelligence/0.1 (local research app)`, cache results.

## Light metrics (per region, per year)

Let `v` be valid pixels, `b` the median of `v` for that raster read (background), `A` each pixel's area in km² (0.0041667° squared, scaled by cos(latitude)).

- `mean_light` = mean(v)
- `excess_light` = Σ max(v − b, 0) · A  (background-subtracted light, log units × km²)
- `lit_area_km2` = Σ A where v > b + `lit_threshold` (setting, default 0.05)
- also store `valid_pixels`, `background`, `item_id`, `retrieved_at`.

## Statistics (numpy only, no scipy)

- Pearson r with 95% CI by Fisher z; Spearman rho; bootstrap 95% CI (2000 resamples, fixed seed, resampling **countries**, not rows).
- Cross-section: log10(metric) vs log10(indicator) across countries for one year.
- Within-country: correlation of 2013→2019 log growth in the metric vs log growth in the indicator (one point per country). This is the hard test; report it even when weak.
- Held-out: fit OLS log(indicator) ~ log(metric) on a seeded 70% of **countries**, score on the other 30%: R², median absolute percentage error, compared with a baseline that predicts the training mean. 
- Every result carries `n`, the years used, and a plain `verdict` string: `strong` (|r| CI lower bound ≥ 0.5), `moderate`, `weak`, or `not supported` (CI includes 0). List excluded countries and why (missing indicator, zero metric).

## Backend (`backend/`, FastAPI + uvicorn on port 8112, SQLite via stdlib `sqlite3` at `data/app.sqlite`)

All JSON. CORS allows `http://localhost:5112` and `http://127.0.0.1:5112`. Every data payload includes `label` (`historical` for both sources, `cached` when served from SQLite with `retrieved_at`) and `source`. Errors: `{"error": {"code", "message"}}` with a proper status. Validate inputs (ISO3 pattern, bbox ranges and max size 5°×5°, year range).

| Method and path | Returns |
|---|---|
| `GET /api/health` | `{status, db_ok, sources: {planetary_computer: {ok, checked_at, detail}, world_bank: {...}}, counts: {countries, light_rows, indicator_rows}}` |
| `GET /api/countries` | `[{iso3, name, hrea_name, bbox, years_available, years_ingested}]` |
| `POST /api/ingest` body `{iso3: [..] or "all", years?: [..]}` | `{job_id}`; runs in a background thread pool (4 workers), skips rows already stored |
| `GET /api/jobs/{id}` and `GET /api/jobs` | `{id, status: queued/running/done/failed, total, done, failed, errors: [...], started_at, finished_at}` |
| `GET /api/countries/{iso3}/series` | `{country, lights: [{year, mean_light, excess_light, lit_area_km2, valid_pixels, background, item_id, retrieved_at}], indicators: {id: [{year, value}]}, label, source}` |
| `GET /api/indicators` | `[{id, name, unit, non_null}]` |
| `GET /api/analysis?indicator=&metric=&year=` | `{cross_section: {...}, within: {...}, holdout: {...}, points: [{iso3, name, x, y, year}], growth_points: [...], excluded: [...], method_notes: [...]}` |
| `GET /api/places?q=` | `[{name, lat, lon, bbox, iso3_guess}]` (Nominatim, cached, rate limited) |
| `POST /api/regions/series` body `{iso3, bbox: [w,s,e,n], name?}` | full-resolution windowed read per year → same `lights` shape; cached by rounded bbox |
| `GET /api/tiles?iso3=&year=` | `{url_template, attribution, rescale, item_id}` |
| `GET /api/settings`, `PUT /api/settings` | `{lit_threshold, default_indicator, default_metric, holdout_seed}` (changing `lit_threshold` marks stored rows stale; say so) |
| `GET /api/export/lights.csv`, `GET /api/export/analysis.json?...` | downloads |

Also: `backend/migrations/001_init.sql` applied by a tiny migration runner with a `schema_version` table; a provenance table recording every external fetch (url without token, status, bytes or pixels, time); structured logging to `logs/app.log`; a simple in-memory rate limit on `/api/ingest`, `/api/places` and `/api/regions/series`.

`backend/cli.py`: `python -m backend.cli ingest --iso3 KEN TZA ...|--all`, `indicators`, `health`.

## Launch (`run.sh`, repo root)

Creates `.venv` with `uv` if missing (falls back to `python3 -m venv`), installs from `requirements.txt` with pinned versions (`uv pip compile` or freeze to `requirements.lock`), runs migrations, validates config, loads World Bank indicators and the HREA item list if the DB is empty, starts an ingest of a 12-country starter set in the background if no light rows exist (`KEN TZA UGA RWA ETH GHA NGA SEN ZMB BGD NPL VNM`), starts the API on 8112 and a static server for `frontend/` on 5112, prints both URLs, and stops both on Ctrl-C. Works with no `.env`. `./run.sh --check` runs health only.

## Frontend (`frontend/`, static files served on 5112, no build step)

Plain HTML, CSS and ES modules. Vendor Leaflet and uPlot into `frontend/vendor/` (small, no CDN at runtime). API base `http://localhost:8112`.

Views (hash routes): 
1. **Overview** (`#/`): what the app measures in two sentences, the headline measured result from `/api/analysis` with its CI and verdict, data freshness, ingest progress.
2. **Explore** (`#/explore`): Leaflet map with OSM base and the real HREA nighttime-lights tile layer for the chosen country and year (year slider 2012–2019), a country list with search, place search to draw a sub-region box, and a chart of the light metric beside the chosen indicator (two y-axes, indexed to first year = 100).
3. **Evidence** (`#/evidence`): log-log scatter with fit line, within-country growth scatter, held-out table, verdict stated in plain words including failures, excluded countries list, controls for indicator, metric, year.
4. **Data** (`#/data`): table of ingested country-years with filters, provenance, CSV and JSON export, an "ingest more countries" control with job progress.
5. **Settings** (`#/settings`): lit threshold, defaults, source health.

Every number shows its data label. Loading, empty and error states for every panel (backend down, no data yet, source failed). First-visit intro that can be dismissed. Keyboard reachable, visible focus, contrast AA, works at 375 px. Design: a quiet scientific-instrument look on a dark map-first canvas; no gradients, no card grids, no decorative elements; charts are the content.

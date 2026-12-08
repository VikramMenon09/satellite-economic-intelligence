# Satellite Economic Intelligence

A local app that reads real nighttime-light satellite imagery, reduces it to a number per country and year, and tests how well those numbers track published economic figures. It reports the tests that fail as plainly as the ones that pass.

## Start it

```bash
./run.sh
```

No API keys and no `.env` are needed. If you change the API port (`SEI_API_PORT=8192 ./run.sh`), open the page with `?api=8192` on the end of the address. The first run builds a Python 3.13 environment (`.venv.nosync`, about 114 MB), creates the SQLite database, loads World Bank indicators and the imagery catalogue, then starts:

- the app at http://localhost:5112
- the API at http://localhost:8112/api/health

If the database is missing any of the 12 starter countries, they are ingested in the background (this resumes if interrupted). `./run.sh --check` does the setup and a health check, then exits.

Requirements: macOS or Linux, `uv` (preferred) or Python 3.13, and an internet connection for the first data load.

## What is in it

| View | What it shows |
|---|---|
| Overview | The headline result, data freshness, source health, ingest progress |
| Explore | The real light imagery on a map, a country's light series against an economic series, an optional sub-region box, place search |
| Evidence | Three tests (cross-country, within-country growth, held-out prediction) with confidence intervals, excluded countries and the method |
| Data | Stored rows with their labels, CSV and JSON export |
| Settings | Lit threshold, held-out seed, re-ingest |

## Data

- Nighttime lights: the HREA `light-composite` annual rasters on Microsoft Planetary Computer, 2012 to 2019, 89 countries, CC-BY-4.0. Read as windowed cloud-optimised GeoTIFFs; nothing is downloaded whole.
- Economic series: World Bank API v2 (GDP, GDP PPP, population, electricity access, electricity use).
- Place search: OpenStreetMap Nominatim.

Every number in the app carries a label (`live`, `cached`, `historical`, and so on). See `DATA_SOURCES.md`.

## Tests

```bash
.venv.nosync/bin/python -m pip install -r requirements-dev.txt
.venv.nosync/bin/python -m pytest -q
```

See `TEST_REPORT.md` for the last run.

## Read next

`MODEL_EVALUATION.md` for the measured results, `LIMITATIONS.md` for what this does not show, `ARCHITECTURE.md` and `SPEC.md` for how it is built.

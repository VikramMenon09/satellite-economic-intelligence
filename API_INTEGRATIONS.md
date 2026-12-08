# API integrations

This page summarises the API discovery results.

| Provider | Role | Status | Key needed | Used for | Code |
|---|---|---|---|---|---|
| Microsoft Planetary Computer (STAC, token, HREA rasters, tile API) | primary | integrated | no | Nighttime-lights rasters and map image layer | `backend/hrea.py` |
| World Bank Indicators API v2 | primary | integrated | no | GDP, population, electricity series; country list | `backend/worldbank.py` |
| OpenStreetMap Nominatim | primary | integrated | no | Place search for sub-regions | `backend/places.py` |
| NASA GIBS | fallback | endpoint tested | no | Fallback image layer (not wired in) | — |
| Element 84 Earth Search | fallback | endpoint tested | no | Candidate for optical indices | — |
| Copernicus Data Space STAC | none | endpoint tested | for downloads | Candidate for optical indices | — |
| USGS LandsatLook STAC | none | endpoint tested | for assets | — | — |
| NASA Earthdata (Black Marble VNP46A4) | fallback | authentication required | free Earthdata login | Would extend lights past 2019 | — |
| EOG VIIRS Nighttime Lights | none | authentication required | free EOG login | — | — |
| NASA FIRMS | none | authentication required | free MAP_KEY | — | — |
| Google Earth Engine | none | authentication required | Google Cloud project | — | — |
| World Bank Light Every Night (AWS) | none | rejected | no | Too heavy to composite here | — |

## How the primary integrations behave
- **Planetary Computer.** The catalog is listed once and cached in SQLite (711 items). A read token comes from the keyless token endpoint, is cached in memory and refreshed on failure. Rasters are opened over HTTP and read by window or by row strips; nothing is saved to disk. Every fetch is written to the `provenance` table without its query string.
- **World Bank.** One call per indicator for all countries, 2012–2019, stored in SQLite. Combining indicators with `;` returned a non-JSON body in testing, so the code does not do that.
- **Nominatim.** Results are cached in SQLite; calls are spaced to one per second and carry an identifying User-Agent, as its usage policy requires.

## Failure behaviour
`GET /api/health` reports each source separately. If a source is down the app still starts and serves what is cached; ingest jobs record per-item errors and continue.

## Credentials
None are required. A free NASA Earthdata login is the only credential that would add capability (years after 2019).

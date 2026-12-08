# Data sources

All checked on 2026-12-07.

## In use

| Source | What we take | Label | Licence | Coverage | How it is read |
|---|---|---|---|---|---|
| HREA collection on Microsoft Planetary Computer (University of Michigan, from VIIRS) | Annual nighttime-lights composite rasters (`light-composite`) | historical | CC-BY-4.0 (collection metadata) | 89 countries, 2012–2019, about 15 arc-second pixels | Signed, keyless HTTP range reads of cloud-optimised GeoTIFFs; nothing stored on disk |
| World Bank Indicators API v2 | GDP (constant US$ and PPP), population, electricity access, electricity use per person | historical | CC-BY-4.0 for most indicators (World Bank terms; per-indicator licence not checked) | All countries, national level, annual | One JSON call per indicator |
| OpenStreetMap Nominatim | Place search and bounding boxes | live | ODbL 1.0 | Global | Cached, at most one request per second |
| OpenStreetMap tiles, Planetary Computer tile API | Map background and the nighttime-lights image layer | live / historical | ODbL; CC-BY-4.0 | — | Loaded by the browser |

## Known properties and gaps
- The light values are on a log-like scale (Kenya 2019: median 0.976, 99th percentile 1.268, maximum about 4.9). The catalog does not document the exact transform, so the app reports background-subtracted values in the product's own units and does not convert to radiance.
- The series has 8 annual points per country and stops in 2019. 2019 has 88 countries, not 89.
- Electricity use per person is sparse (1,547 of 2,128 country-years non-null across all countries).
- The World Bank API has no sub-national figures, so sub-region light series are shown without an economic comparison.

## Tested but not used
| Source | Result | Why not used |
|---|---|---|
| NASA Black Marble VNP46A4 (Earthdata) | Catalog open; file download returned 401 | Needs a free Earthdata login. Would extend the series to the present. |
| EOG VIIRS Nighttime Lights v2.1 | File URL returned a login page | Needs a free EOG login; global files are multi-GB |
| NASA FIRMS | 400 "Invalid MAP_KEY" | Needs a free key; fires are not in scope yet |
| Google Earth Engine | 401 | Needs a Google Cloud project |
| World Bank Light Every Night (AWS) | Listing open | Nightly swaths; compositing is too heavy for this machine |
| NASA GIBS | Tiles returned 200 | Kept as a fallback image layer (pictures only, no values) |
| Element 84 Earth Search, Copernicus Data Space STAC, USGS LandsatLook | Catalogs returned 200 | Candidates for the planned optical-index work |

## Synthetic data
None in the running app. The frontend has a mock mode (`?mock=1`) for layout checks only; it shows a banner and labels every value `synthetic`.

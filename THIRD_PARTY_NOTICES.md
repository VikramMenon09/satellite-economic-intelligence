# Third-party notices

## Vendored into `frontend/vendor/`

Details below come from `frontend/vendor/VERSIONS.txt` and the file headers. The vendored files do not include separate licence text files.

| Component | Version | Files | Licence (as stated in `VERSIONS.txt`) | Source recorded there |
|---|---|---|---|---|
| Leaflet | 1.9.4 (file header: "(c) 2010-2023 Vladimir Agafonkin, (c) 2010-2011 CloudMade") | `leaflet.js`, `leaflet.css`, `images/*` | BSD-2-Clause | https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/ |
| uPlot | 1.6.31 (file header: https://github.com/leeoniya/uPlot) | `uPlot.iife.min.js`, `uPlot.min.css` | MIT | https://cdn.jsdelivr.net/npm/uplot@1.6.31/dist/ |
| Source Serif 4 (latin and latin-ext subsets) | variable font, woff2 | `css/fonts/source-serif-4-latin.woff2`, `css/fonts/source-serif-4-latin-ext.woff2` | SIL OFL 1.1 | not recorded (copied from the shared theme folder) |
| Source Sans 3 (latin and latin-ext subsets) | variable font, woff2 | `css/fonts/source-sans-3-latin.woff2`, `css/fonts/source-sans-3-latin-ext.woff2` | SIL OFL 1.1 | not recorded (copied from the shared theme folder) |

License texts are bundled beside the files: `frontend/vendor/LICENSE-leaflet.txt`, `frontend/vendor/LICENSE-uplot.txt` (Copyright (c) 2022 Leon Sorokin) and `frontend/css/fonts/OFL-source-sans.txt`, `OFL-source-serif.txt` (Copyright Adobe).

## External data sources

Copied from `DATA_SOURCES.md` (data is fetched at runtime, not vendored):

| Source | Licence as stated in `DATA_SOURCES.md` |
|---|---|
| HREA collection on Microsoft Planetary Computer (University of Michigan, from VIIRS) | CC-BY-4.0 (collection metadata) |
| World Bank Indicators API v2 | CC-BY-4.0 for most indicators (World Bank terms; per-indicator licence not checked) |
| OpenStreetMap Nominatim | ODbL 1.0 |
| OpenStreetMap tiles, Planetary Computer tile API | ODbL; CC-BY-4.0 |

`DATA_SOURCES.md` does not state attribution lines beyond these licence names.

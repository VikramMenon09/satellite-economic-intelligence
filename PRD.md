# PRD: Satellite Economic Intelligence

## Problem
Official economic statistics for many countries arrive late, cover only the national level, and are sometimes unreliable. Satellite nighttime lights are often proposed as a proxy. This app lets someone check that claim against real data instead of taking it on trust.

## Users
Students, analysts and researchers who want to see how well a satellite signal tracks a published economic series for a country or a sub-region, and where it fails.

## What it does
1. Pulls real annual VIIRS nighttime-lights rasters (HREA collection, 89 countries, 2012–2019) by windowed reads, with no bulk downloads.
2. Computes light metrics per country and per user-drawn sub-region, per year.
3. Pulls GDP, population, electricity access and electricity use from the World Bank.
4. Measures the relationship: cross-country correlation with confidence intervals, within-country growth correlation, and a held-out prediction check against a naive baseline.
5. Shows the imagery on a map, the series on charts, and the verdict in plain words, including when the relationship is weak or unsupported.
6. Exports data and analysis.

## Not in this version
- Years after 2019 (the keyless source ends there; newer products need a free NASA or EOG login).
- Optical indices (vegetation, built-up change): planned next, not built.
- Sub-national economic validation (the World Bank API is national only).
- Any language-model output. All numbers are computed.

## Plan
See `SPEC.md` for the build contract.

## Done when
`./run.sh` starts the app with no API keys; real light values fetched from the source show for at least one region with a measured relationship to an economic series; tests pass.

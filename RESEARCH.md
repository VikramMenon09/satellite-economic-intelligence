# Research notes

## Question
How well do satellite nighttime lights track published economic figures, and where does the relationship fail?

## Method
1. **Signal.** For each country and year, read the annual VIIRS-derived light composite and compute three metrics: mean light, background-subtracted "excess light" weighted by pixel area, and lit area above a threshold (definitions in `SPEC.md`).
2. **Reference.** World Bank GDP (constant US$ and PPP), population, electricity access and electricity use.
3. **Tests.**
   - *Cross-country*: correlation of log metric against log indicator in one year, with a Fisher 95% interval and a bootstrap interval that resamples countries.
   - *Within-country*: correlation of 2013→2019 growth in the metric against growth in the indicator. Levels correlate easily because big countries are big in everything; growth is the harder and more useful test.
   - *Held-out*: fit on 70% of countries, predict the other 30%, compare with a baseline that predicts the training mean.
4. **Reporting.** Every result states `n`, years, interval and a verdict. A result whose interval includes zero is reported as "not supported".

## Prior work this follows
The approach follows the well-known literature on lights as an economic proxy (Henderson, Storeygard and Weil, "Measuring Economic Growth from Outer Space", American Economic Review 2012; Chen and Nordhaus 2011). Those papers were **not re-read in this session**; they are cited from memory as background and no number in this app comes from them.

## Threats to validity
- Eight annual points per country: within-country time-series correlations are unstable, so the app pools growth across countries instead.
- The sample is 89 mostly low and middle income countries chosen by the HREA project, not a random sample.
- The light scale is log-like with an undocumented transform, so "excess light" is not radiance.
- Bounding-box and country-raster extents include some neighbouring territory or sea where the raster has valid pixels.
- Gas flares, fires and snow can add light unrelated to the economy; no masking is applied.

Measured results are in `MODEL_EVALUATION.md`.

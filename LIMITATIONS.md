# LIMITATIONS

What this app does not show, and where its results should not be trusted. Measured numbers are in `MODEL_EVALUATION.md`.

## The data

- **Coverage ends in 2019 and starts in 2012.** The keyless source (HREA on Planetary Computer) has annual composites for 2012 to 2019 only. Nothing here is current. Extending it needs a free NASA Earthdata login (VNP46A4), which the owner has not set up.
- **89 countries, not the world.** HREA covers lower-income countries, mostly in Africa, South Asia and Latin America. High-income countries are absent, so the cross-country result says nothing about them.
- **The light values are not radiance.** The catalogue does not document the transform; values sit on a log-like scale (Kenya 2019: median 0.976, 99th percentile 1.268, maximum about 4.9). All metrics are relative. `excess_light` has no physical unit.
- **The background level moves between years.** The median pixel value, used as the background, rose by about 0.03 to 0.05 between 2013 and 2019 in almost every country, and fell by 0.13 in Argentina. That is a property of the product, not of the countries. It contaminates growth comparisons (below).
- **2012 is treated as a partial year** and left out of growth tests. This is an inference from VIIRS history, not checked against HREA documentation.
- **Very large countries are read in strips** and their background is taken from a reduced-resolution overview, which is recorded on each row (`background_method`).
- **Annual data, national level.** There are eight points per country at most. Sub-region boxes are computed on request, but no economic series exists at that level, so sub-regions are never tested against anything.

## The statistics

- **The cross-country correlation is mostly about size.** Bigger countries have more light and more GDP. A strong correlation in levels is expected and is not evidence that lights track economic change.
- **The within-country growth result is weak.** With 87 countries it is r = 0.44 and does not change verdict when any one country is removed, but light growth explains only about a fifth of the variation in GDP growth. The background shift is not flagged as a confound by the app's rule, yet its interval only just includes zero, so it cannot be ruled out. See `MODEL_EVALUATION.md` for the measured values.
- **`mean_light` growth is almost entirely the background shift** and should not be used for growth claims at all.
- **Small samples.** The growth test has one point per country (87 at the time of writing, 89 at most). The held-out test set is a handful of countries and its scores move a lot with the random seed.
- **"Beats the baseline" is a low bar.** The baseline is the training-set mean, and the comparison uses squared error in log units. For some indicators the fitted line wins on that measure while its median percentage error is worse than the baseline's. Both are shown.
- **Correlation, not causation**, and no out-of-time test: the held-out check holds out countries, not years.
- **Confidence intervals assume independent countries.** Neighbouring countries are not independent, so the intervals are too narrow by an unknown amount.

## The software

- **Local, single user.** No authentication. Not deployed. Docker untested.
- **Ingest is slow.** A country-year is one windowed read of a remote raster; all 89 countries take on the order of an hour or more, and large countries take longest. Jobs run one after another, so a small request queued behind a big one waits.
- **Restarting the API fails any running ingest job.** Stored rows are kept and re-queuing skips them, but the job has to be started again by hand (the 12-country starter set resumes by itself).
- **Place search** depends on the public Nominatim service (1 request per second) and can return near-duplicate entries, which the interface merges.
- **The map layer** is drawn by the browser from Planetary Computer's tile service with a fixed colour scale (0.9 to 4); it is a picture of the data, and the numbers come from separate raster reads.
- **Not done:** optical indices (NDVI and similar), any dependency or secret scan, automated accessibility audit, cross-browser testing, independent acceptance review.

## Known issues left open

- **A duplicate ingest request can report "done" with a total of 0.** Found by the second review at confidence below 80; not fixed.
- **Raster library messages may bypass redaction.** GDAL or rasterio could write a signed URL straight to stderr, which lands in `logs/starter-ingest.log` without passing through `backend/redact.py`. Unconfirmed: no such line has been seen, and no test covers it. The log is git-ignored and the token is a short-lived public one.
- **Non-default API port needs a URL parameter.** If `SEI_API_PORT` is changed, open the page with `?api=PORT`, or it looks for the API on 8112.

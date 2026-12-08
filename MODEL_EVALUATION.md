# MODEL_EVALUATION

Every number here was read from the running app (`GET /api/analysis` on port 8112) on 2026-12-08. Nothing is estimated or carried over from an earlier run. Limits are in `LIMITATIONS.md`.

## What was tested

Does night-time light measured from satellite imagery move with a country's economy?

- **Light:** `excess_light` per country and year, computed by this project from HREA `light-composite` annual rasters (Microsoft Planetary Computer, CC-BY-4.0). It is the sum of pixel values above the country's background level (the median valid pixel), weighted by pixel area. Rasters fetched 2026-12-08; data label in the app: "cached", underlying "historical".
- **Economy:** World Bank WDI `NY.GDP.MKTP.KD`, GDP in constant 2015 US$. Fetched 2026-12-08.
- **Sample:** 87 countries for 2019. Two of the 89 HREA countries are left out: COG (no light data ingested for 2019) and ERI (no GDP value for 2019).
- **Method:** Pearson r with a Fisher 95% interval, Spearman rho, bootstrap 95% intervals (2000 resamples, fixed seed), a least-squares line, a held-out split (70/30, seed 42), a background-shift check and a leave-one-out check. Code in `backend/stats.py` and `backend/analysis.py`; 79 known-answer tests in `tests/test_stats.py`.

The verdict rule is fixed in code: if the interval includes zero the relationship is "not supported"; otherwise the end of the interval nearest zero decides (0.5 or more "strong", 0.3 or more "moderate", else "weak").

## Result 1: levels across countries, 2019 (log10 light vs log10 GDP)

| Measure | Value |
|---|---|
| n | 87 |
| Pearson r | 0.904 |
| Fisher 95% CI | [0.856, 0.936] |
| Bootstrap 95% CI | [0.824, 0.951] |
| Spearman rho | 0.891, bootstrap CI [0.799, 0.944] |
| Fitted line | slope 0.911, intercept 7.157, r² 0.816 |
| Verdict | strong |
| Leave-one-out | r stays between 0.896 and 0.931; verdict never changes. Most influential: Hong Kong (r = 0.931 without it) |

**How to read it:** countries with more light have more GDP. This is mostly a size effect (bigger economies are bigger in both) and is not evidence that light tracks economic change.

## Result 2: growth within countries, 2013 to 2019 (ln ratio of light vs ln ratio of GDP)

| Measure | Value |
|---|---|
| n | 87 |
| Pearson r | 0.438 |
| Fisher 95% CI | [0.251, 0.594] |
| Bootstrap 95% CI | [0.276, 0.585] |
| Spearman rho | 0.446, bootstrap CI [0.258, 0.601] |
| Fitted line | slope 0.304, intercept 0.160, r² 0.192 |
| Verdict | weak |
| Leave-one-out | r stays between 0.413 and 0.467; verdict never changes. Most influential: Ethiopia (r = 0.467 without it) |

**Background check:** the background level shifted by a median of 0.037 between the two years. That shift correlates with light growth at r = 0.210, CI [-0.001, 0.402], and with GDP growth at r = 0.291. The app's rule did not flag the result as confounded, but the first interval only just includes zero, so the shift cannot be ruled out as part of the signal.

**How to read it:** this is the honest test of the idea, and it is weak. Light growth explains about 19% of the variation in GDP growth across these countries over six years.

## Result 3: predicting GDP for countries the line never saw

| Measure | Value |
|---|---|
| Split | 61 countries to fit, 26 held out, seed 42 |
| Line fitted on the 61 | slope 0.939, intercept 7.059 |
| r² on the 26 held out (log units) | 0.645 |
| Median absolute percentage error | 43.5% for the line, 79.3% for the baseline (training mean) |
| Beats the baseline | yes |

**How to read it:** the line beats a naive guess, but a typical error of 43.5% is far too large to estimate a country's GDP from light. One seed only; the score moves with the split.

## What changed from earlier runs

Earlier documents quoted n = 31 (r = 0.91 for levels, r = 0.51 for growth, flagged as fragile and confounded). Those came from a partial ingest. With 87 countries the levels result is the same, the growth result is weaker (0.44) and no longer changes verdict when one country is removed.

## Not evaluated

- Any indicator other than GDP constant 2015 US$, and any metric other than `excess_light`, were not re-read for this document (the app computes them on request).
- No out-of-time test: countries are held out, years are not.
- No sub-national test: there is no economic series at that level here.
- No optical indices (not started).
- No comparison against published night-light studies.

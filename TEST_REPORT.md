# TEST_REPORT

Last run: 2026-12-08 (local), at commit `2a26374`, after both rounds of review fixes.

## Automated tests

Command: `.venv.nosync/bin/python -m pytest -q` (Python 3.13.16, pytest 9.2.0)

**Result: 255 passed, 0 failed, 1 warning (a Starlette deprecation notice).**
Offline subset (`-m "not network"`): 249 passed, 6 deselected, about 3 s.

| File | Tests | What it covers |
|---|---|---|
| `tests/test_stats.py` | 79 | Pearson, Spearman, Fisher interval, bootstrap, OLS, held-out split, verdict rules, against hand-computed known answers; NaN and tiny-sample handling |
| `tests/test_metrics.py` | 30 | Zonal statistics on small synthetic rasters with known answers: pixel area with latitude, background median, excess light, lit area, nodata |
| `tests/test_countries.py` | 45 | Country name to ISO3 mapping for the HREA catalogue |
| `tests/test_api.py` | 49 | Every API route on a temporary database: shapes, validation errors, rate limits, exports, settings and stale handling |
| `tests/test_sensitivity.py` | 4 | Leave-one-out verdict flips in both directions |
| `tests/test_fixes.py` | 44 | Regression tests for the review findings (below), job and token handling |
| `tests/test_integration_real_tile.py` | 4 (+2 network tests elsewhere) | A real window of a real HREA raster through the project's own code, the real SAS token endpoint and the real World Bank API |

Tests run on a temporary database; a guard in `tests/conftest.py` refuses to run against the real one. Synthetic rasters are used only inside tests and are named as synthetic.

## Bugs the tests found (all fixed, each with a test)

1. `pearson_r` returned 1.0 for input containing NaN (`min(1.0, nan)` is 1.0 in Python). Now returns NaN.
2. `spearman_rho` accepted NaN input and returned a number. Now returns NaN.
3. Changing the lit threshold marked rows stale but changing it back never cleared the flag.

## Review findings (confidence 80 or higher; all fixed)

Overlapping ingest jobs repeating work; sub-region reads hiding partial failures; a race on the config write probe; restart marking another process's jobs failed; a race between a settings change and a row write; growth results for `lit_area_km2` and `mean_light` confounded by background shifts (now flagged in the API and UI, metric definitions unchanged); a partial World Bank load never repaired; the starter ingest never resuming; a raw GDAL error string that could carry a signed URL into the database, logs and API (now redacted, with tests that assert no signature fragment survives); missing tests for job and token code; CSV rows labelled `historical` instead of `cached`.

Of the new tests, 21 failed and 4 errored against the pre-fix code, as reported when the fixes were made. That run was not repeated here; I ran the suite on the fixed code (245 passed at that point) and read the diff.

A second review pass covered the later diff (leave-one-out check, stale-job handling). Its findings at confidence 80 or higher were fixed in commit `0a1f6c1`, with 10 more tests in `2a26374` (255 in total). Two lower-confidence items were left and are listed in `LIMITATIONS.md`.

## Manual and browser checks

See the "Browser check" section at the end of this file.

## Not tested

- The `Dockerfile` (no Docker on this machine).
- `run.sh` on Linux.
- Load, concurrency beyond the unit tests, and long-running soak.
- Browsers other than Chromium.
- No dependency vulnerability scan, no secret scan.
- Accessibility was reviewed by eye in the design pass, not with an automated audit.

## Browser check

Done in a Chromium browser on 2026-12-08, against the running app with real data.

| Check | Desktop | 375 px |
|---|---|---|
| Overview, Evidence, Explore load with real numbers | yes | yes |
| No horizontal overflow | yes | yes |
| Fonts load (Source Serif 4 headings, Source Sans 3 body) | yes | yes |
| Every number carries a data label ("cached", "historical") | yes | yes |

Screenshots of all five views at both widths, in mock and real mode, were taken and looked at (20 files); they are not included in this repository.

**Clean-checkout check:** a fresh `git clone` at `2a26374`, started with `SEI_API_PORT=8192 SEI_FRONTEND_PORT=5192 ./run.sh` and no API keys, built its own environment and database. Opened at `http://localhost:5192/?api=8192`: the page showed "API online", every API call returned 200, and the headline rendered from its own starter data (12 countries, r = 0.87). The clone's servers were then stopped by port. This was not repeated on the default ports, which the main app was using.

Not checked in the browser: the Data and Settings views beyond the screenshots, keyboard-only use, any browser other than Chromium.

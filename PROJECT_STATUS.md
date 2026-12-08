# PROJECT_STATUS

Last updated 2026-12-08. Only things that were run and seen are stated as done.

| Field | Value |
|---|---|
| Phase | test (built and tested; not independently accepted) |
| Application status | Runs locally with `./run.sh`, no API keys. Five views (Overview, Evidence, Explore, Data, Settings). Checked in the browser at desktop and 375 px. |
| API integration status | 3 keyless sources live in the app: HREA rasters on Planetary Computer, World Bank WDI, Nominatim. Discovery calls are summarised in `API_INTEGRATIONS.md`. |
| Testing status | 255 passed, 0 failed, 1 warning (249 offline, 6 network). See `TEST_REPORT.md`. |
| Research status | Measured on 87 countries: levels r = 0.904 (strong), growth 2013 to 2019 r = 0.438 (weak). See `MODEL_EVALUATION.md`. |
| Acceptance decision | not independently reviewed |
| Deployment URL | none (local only) |
| Outstanding blockers | none |

## Done-when check

| Condition | State |
|---|---|
| `./run.sh` starts from a clean checkout with no API keys | Seen on 2026-12-08: fresh clone, ports 8192 and 5192, API online, headline result rendered from its own starter data (12 countries). Not repeated on the default ports, which the main app was using. |
| Real imagery-derived values for at least one region | 87 countries for 2019, from real HREA rasters fetched during testing. |
| Measured relationship to an economic series | Yes, with intervals, a held-out test and two robustness checks. |
| Tests pass | 255 passed. |

## Not done

- Optical index pipeline : not started.
- Independent acceptance review.
- Docker build and run (no Docker on this machine).
- Dependency vulnerability scan and secret scan.
- Automated accessibility audit; browsers other than Chromium.
- Nothing has been pushed or deployed; both need the owner's approval.

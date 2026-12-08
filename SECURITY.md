# Security

This is a single-user local research app. It has no accounts and stores no personal data.

## What is in place (read from the code on 2026-12-08)
- **Network exposure:** `run.sh` binds the API and the static server to `127.0.0.1` by default (`SEI_HOST`). Nothing listens on the network unless you change that.
- **CORS:** only the origins in `SEI_CORS_ORIGINS` (default `http://localhost:5112` and `http://127.0.0.1:5112`).
- **Input validation:** ISO3 codes must match three letters and exist in the catalog; bounding boxes are range-checked and capped at 5° × 5°; years are limited to the catalog's range. Bad input returns a 4xx with `{"error": {"code", "message"}}`.
- **Rate limits (in memory, per client):** ingest 10 per minute, place search 30 per minute, region reads 12 per minute. Outbound Nominatim calls are cached and spaced to its 1 request per second policy.
- **Secrets:** none are needed. Planetary Computer issues a short-lived read token from a keyless endpoint; it is kept in memory only, and the provenance log strips query strings so the token is never written to the database or logs. `.env` is git-ignored and `.env.example` contains no values.
- **TLS:** outbound calls use `httpx` with the certifi bundle; verification is never disabled.
- **SQL:** stdlib `sqlite3` with parameterised queries.
- **Dependencies:** seven direct pins in `requirements.txt`, full set frozen in `requirements.lock`.

## Not in place
- No authentication or authorisation. Do not expose the ports to a network as is; anyone who can reach the API can start ingest jobs and change settings.
- The rate limiter is per process and resets on restart.
- No dependency vulnerability scan has been run (`pip-audit` is not installed; not done to save disk).
- No secret scanner has been run; the repository was checked by hand for keys (there are none to leak).
- The `Dockerfile` binds to `0.0.0.0` and is untested.
- The browser loads map tiles directly from Planetary Computer and OpenStreetMap, so those services see the user's IP address.

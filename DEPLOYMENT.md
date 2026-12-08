# DEPLOYMENT

**Status: local only. Nothing is deployed, pushed or published.** Deploying needs the owner's go-ahead.

## Local run (tested)

```bash
./run.sh          # API on 127.0.0.1:8112, frontend on 127.0.0.1:5112
./run.sh --check  # set up, health check, exit
```

Tested on this machine on 2026-12-07 (macOS, Apple Silicon, Python 3.13.16 from `uv`): from a folder with no environment and no `.env`, `./run.sh --check` built the environment and passed in about 9 seconds; `./run.sh` then served the app with real data.

What `run.sh` does: creates `.venv.nosync` (with `.venv` as a symlink) and `data.nosync` (with `data` as a symlink), installs from `requirements.lock`, applies SQL migrations, loads World Bank data and the HREA catalogue if missing, checks both ports are free, starts `uvicorn` and a static file server bound to 127.0.0.1, resumes the starter ingest if any starter country-year is missing, and on exit stops only the processes it started.

## Configuration

All optional (with a non-default `SEI_API_PORT`, open the page with `?api=PORT` so the frontend finds the API), see `.env.example`: `SEI_API_PORT`, `SEI_FRONTEND_PORT`, `SEI_HOST`, `SEI_DB_PATH`, `SEI_LOG_PATH`, `SEI_LOG_LEVEL`, `SEI_CORS_ORIGINS`, `SEI_USER_AGENT`, plus `SEI_VENV` and `SEI_PYTHON` for the launcher. No secrets are required.

## Stopping

Ctrl-C in the `run.sh` terminal. From elsewhere, stop by port only:

```bash
lsof -ti tcp:8112 -sTCP:LISTEN | xargs kill
```

## Docker (untested)

A `Dockerfile` exists but **has never been built or run**: this machine has no Docker. Treat it as a draft.

## Before any public deployment (not done)

- The API has rate limits but no authentication. It is built for one local user.
- The static server is Python's `http.server`, which is for development only. Put the frontend behind a real web server.
- SQLite with one API process. Running more than one API process is not supported: the guard against duplicate ingest work is per process.
- No dependency vulnerability scan and no secret scan have been run.
- Map tiles are requested by the browser straight from Planetary Computer and OpenStreetMap; check their usage policies for public traffic.

## Data and backups

Everything lives in `data.nosync/app.sqlite` (about 1 MB now). It can be deleted and rebuilt from the sources; the only cost is ingest time (a full 89-country ingest takes hours, see `LIMITATIONS.md`).

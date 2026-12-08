#!/usr/bin/env bash
# Satellite Economic Intelligence: one command to install, check config, init the DB
# and start the API (8112) and the static frontend (5112).
#   ./run.sh          start everything (Ctrl-C stops both)
#   ./run.sh --check  install, migrate, health report, exit
set -euo pipefail
cd "$(dirname "$0")"

API_PORT="${SEI_API_PORT:-8112}"
FRONT_PORT="${SEI_FRONTEND_PORT:-5112}"
# This folder syncs to iCloud, which evicts files and makes imports take minutes.
# iCloud skips names ending in .nosync, so the environment and data live there and the
# usual names are symlinks.
VENV="${SEI_VENV:-.venv.nosync}"
PY="$VENV/bin/python"
MODE="run"
[[ "${1:-}" == "--check" ]] && MODE="check"
mkdir -p data.nosync logs
[[ -e data || -L data ]] || ln -s data.nosync data

# 1. environment ---------------------------------------------------------------
if [[ ! -x "$PY" ]]; then
  echo "[run] creating $VENV"
  # Python 3.13 is the version the test suite runs on; uv fetches it if it is missing.
  if command -v uv >/dev/null 2>&1; then uv venv --python "${SEI_PYTHON:-3.13}" "$VENV"; else python3 -m venv "$VENV"; fi
fi
if [[ "$VENV" == ".venv.nosync" ]]; then [[ -e .venv || -L .venv ]] || ln -s .venv.nosync .venv; fi
STAMP="$(cat requirements.txt requirements.lock 2>/dev/null | shasum | cut -d' ' -f1)"
if [[ ! -f $VENV/.req-stamp || "$(cat $VENV/.req-stamp)" != "$STAMP" ]]; then
  echo "[run] installing dependencies"
  REQ="requirements.txt"; [[ -f requirements.lock ]] && REQ="requirements.lock"
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$PY" -r "$REQ"
    [[ -f requirements.lock ]] || uv pip freeze --python "$PY" > requirements.lock
  else
    "$PY" -m pip install -r "$REQ"
    [[ -f requirements.lock ]] || "$PY" -m pip freeze > requirements.lock
  fi
  STAMP="$(cat requirements.txt requirements.lock 2>/dev/null | shasum | cut -d' ' -f1)"
  echo "$STAMP" > $VENV/.req-stamp
fi
[[ -f .env ]] || echo "[run] no .env found: using defaults (no keys are needed)"

# 2. config check, migrations, catalogs -------------------------------------------
"$PY" -m backend.cli init

if [[ "$MODE" == "check" ]]; then
  "$PY" -m backend.cli health
  echo "[run] check passed"
  exit 0
fi

# 3. start ---------------------------------------------------------------------------
for p in "$API_PORT" "$FRONT_PORT"; do
  if lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "[run] port $p is already in use; stop that process first" >&2
    exit 1
  fi
done

PIDS=()
cleanup() {
  trap - INT TERM EXIT
  echo; echo "[run] stopping"
  for pid in "${PIDS[@]:-}"; do [[ -n "$pid" ]] && kill "$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

"$PY" -m uvicorn backend.main:app --host "${SEI_HOST:-127.0.0.1}" --port "$API_PORT" \
  --log-level warning &
PIDS+=($!)

if [[ -f frontend/index.html ]]; then
  "$PY" -m http.server "$FRONT_PORT" --directory frontend --bind 127.0.0.1 \
    >/dev/null 2>&1 &
  PIDS+=($!)
  FRONT_URL="http://localhost:$FRONT_PORT"
  # The page assumes API port 8112; tell it when the port is overridden.
  [[ "$API_PORT" != "8112" ]] && FRONT_URL="$FRONT_URL/?api=$API_PORT"
  echo "[run] frontend: $FRONT_URL"
else
  echo "[run] NOTE: frontend/index.html not found; serving the API only"
fi
echo "[run] API:      http://localhost:$API_PORT/api/health"

# Starter ingest in the background whenever any starter country is missing years (this
# resumes an interrupted ingest; `backend.cli starter` is a no-op when nothing is missing).
MISSING="$("$PY" -c "from backend import config, ingest; print(len(ingest.missing_pairs(config.STARTER_SET)))" 2>/dev/null)" || MISSING=0
if [[ "$MISSING" != "0" ]]; then
  echo "[run] $MISSING starter country-years missing: ingesting them (logs/starter-ingest.log)"
  (
    stopping=0
    "$PY" -m backend.cli starter >logs/starter-ingest.log 2>&1 &
    child=$!
    trap 'stopping=1; kill "$child" 2>/dev/null' INT TERM
    rc=0; wait "$child" || rc=$?
    if [[ $rc -ne 0 && $stopping -eq 0 ]]; then
      echo "[run] starter ingest failed (exit $rc): see logs/starter-ingest.log" >&2
    fi
  ) &
  PIDS+=($!)
fi
echo "[run] Ctrl-C to stop"
wait

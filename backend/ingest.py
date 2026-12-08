"""Catalog loading, background ingest jobs (4 daemon workers), region reads."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import queue
import threading
import uuid

from . import config, db, hrea, logging_setup, worldbank
from .redact import redact

log = logging_setup.get("ingest")

# ---- catalog --------------------------------------------------------------


def load_catalog(force: bool = False) -> int:
    """Load the HREA item list into SQLite if empty (or force)."""
    with db.session() as c:
        n = c.execute("SELECT COUNT(*) FROM hrea_items").fetchone()[0]
    if n and not force:
        return n
    if not _wb_countries_loaded():
        worldbank.load_countries()  # also verifies the ISO3 table against World Bank
    items = hrea.list_items()
    with db.session() as c:
        c.executemany(
            "INSERT INTO hrea_items (item_id,iso3,hrea_name,year,bbox_json,href) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(item_id) DO UPDATE SET "
            "bbox_json=excluded.bbox_json, href=excluded.href",
            [(i["item_id"], i["iso3"], i["hrea_name"], i["year"], json.dumps(i["bbox"]),
              i["href"]) for i in items],
        )
    return len(items)


def _wb_countries_loaded() -> bool:
    with db.session() as c:
        return c.execute("SELECT COUNT(*) FROM wb_countries").fetchone()[0] > 0


def hrea_iso3_set() -> set[str]:
    with db.session() as c:
        return {r[0] for r in c.execute("SELECT DISTINCT iso3 FROM hrea_items")}


# ---- worker pool ----------------------------------------------------------
_q: "queue.Queue[tuple]" = queue.Queue()
_workers: list[threading.Thread] = []
_pool_lock = threading.Lock()
_job_lock = threading.Lock()
N_WORKERS = 4
# (iso3, year) pairs queued or running in this process, so overlapping jobs do not
# read the same raster twice.
_inflight: set[tuple[str, int]] = set()
_inflight_lock = threading.Lock()


def _ensure_workers() -> None:
    with _pool_lock:
        if _workers:
            return
        for i in range(N_WORKERS):
            t = threading.Thread(target=_worker, name=f"ingest-{i}", daemon=True)
            t.start()
            _workers.append(t)


def _worker() -> None:
    while True:
        job_id, iso3, year = _q.get()
        _run_task(job_id, iso3, year)
        _q.task_done()


def _current_threshold(c) -> float:
    r = c.execute("SELECT value FROM settings WHERE key='lit_threshold'").fetchone()
    return json.loads(r["value"]) if r else config.DEFAULT_SETTINGS["lit_threshold"]


def _upsert_light(c, iso3: str, region_key: str, region_name: str | None, year: int,
                  m: dict, threshold: float, item_id: str) -> None:
    # The threshold was read before a long raster read; if the setting changed meanwhile
    # the row is already stale. Decide at write time, in the same transaction.
    stale = 0 if threshold == _current_threshold(c) else 1
    c.execute(
        "INSERT OR REPLACE INTO light_stats (iso3,region_key,region_name,year,mean_light,"
        "excess_light,lit_area_km2,valid_pixels,background,background_method,lit_threshold,"
        "stale,item_id,retrieved_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (iso3, region_key, region_name, year, m["mean_light"], m["excess_light"],
         m["lit_area_km2"], m["valid_pixels"], m["background"], m["background_method"],
         threshold, stale, item_id, db.now_iso()),
    )


def _run_task(job_id: str, iso3: str, year: int) -> None:
    _mark_started(job_id)
    err = None
    try:
        with db.session() as c:
            it = c.execute("SELECT item_id, href FROM hrea_items WHERE iso3=? AND year=?",
                           (iso3, year)).fetchone()
            thr = _current_threshold(c)
            # Another job may have stored this pair while this task waited in the queue.
            current = c.execute(
                "SELECT 1 FROM light_stats WHERE iso3=? AND region_key='' AND year=? "
                "AND stale=0 AND lit_threshold=?", (iso3, year, thr)).fetchone()
        if it is None:
            raise RuntimeError(f"no HREA item for {iso3} {year}")
        if current:
            log.info("skipped %s %s: already stored", iso3, year)
        else:
            m = hrea.read_country_year(it["href"], thr)
            with db.session() as c:
                _upsert_light(c, iso3, "", None, year, m, thr, it["item_id"])
            log.info("ingested %s %s", iso3, year)
    except Exception as e:  # recorded on the job, never crashes the worker
        err = redact(f"{iso3} {year}: {type(e).__name__}: {redact(e)[:200]}")
        log.error("ingest failed: %s", err)
    try:
        _mark_result(job_id, err)
    except Exception as e:  # a DB error here must not kill the worker thread
        log.error("could not record result for job %s: %s", job_id, redact(e)[:200])
    finally:
        with _inflight_lock:
            _inflight.discard((iso3, year))


def _mark_started(job_id: str) -> None:
    with _job_lock, db.session() as c:
        c.execute("UPDATE jobs SET status='running', started_at=COALESCE(started_at,?) "
                  "WHERE id=? AND status='queued'", (db.now_iso(), job_id))


def _mark_result(job_id: str, err: str | None) -> None:
    with _job_lock, db.session() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        errors = json.loads(row["errors_json"])
        done, failed = row["done"], row["failed"]
        if err:
            failed += 1
            if len(errors) < 50:
                errors.append(redact(err))
        else:
            done += 1
        status, fin = row["status"], row["finished_at"]
        if done + failed >= row["total"]:
            status = "failed" if done == 0 and failed > 0 else "done"
            fin = db.now_iso()
        c.execute("UPDATE jobs SET done=?, failed=?, errors_json=?, status=?, finished_at=? "
                  "WHERE id=?", (done, failed, json.dumps(errors), status, fin, job_id))


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by another user
    except OSError:
        return False
    return True


def _proc_start(pid: int) -> str | None:
    """Start time of a process as `ps` prints it, or None if it cannot be read. Stored
    with owner_pid so a PID the OS has reused for another process is not mistaken for
    the job's owner."""
    try:
        out = subprocess.run(["ps", "-p", str(int(pid)), "-o", "lstart="],
                             capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return " ".join(out.split()) or None


_my_start: str | None = None


def _own_start() -> str | None:
    global _my_start
    if _my_start is None:
        _my_start = _proc_start(os.getpid())
    return _my_start


def _owner_alive(pid: int, started: str | None) -> bool:
    if not _pid_alive(pid):
        return False
    if started is None:
        return True  # row from before migration 003: the PID is all there is to go on
    now = _proc_start(pid)
    return now is None or now == started  # unreadable start time: assume still the owner


def fail_interrupted_jobs(include_self: bool = True) -> int:
    """Fail queued/running jobs that cannot finish: no recorded owner (created before
    migration 002), owned by a process that is gone (its PID is dead, or now belongs to
    a process with a different start time), or, with include_self (API startup), owned
    by this process. A job owned by another live process (for example the starter ingest
    that run.sh runs as a separate backend.cli process) is left alone. Job reads call
    this with include_self=False so a job whose owner died while the API is up does not
    stay 'running' for ever."""
    me = os.getpid()
    with db.session() as c:
        rows = c.execute("SELECT id, owner_pid, owner_started FROM jobs "
                         "WHERE status IN ('queued','running')").fetchall()
        dead = []
        for r in rows:
            pid, started = r["owner_pid"], r["owner_started"]
            if pid is None:
                dead.append(r["id"])
            elif pid == me and (started is None or started == _own_start()):
                if include_self:
                    dead.append(r["id"])
            elif not _owner_alive(pid, started):
                dead.append(r["id"])
        for job_id in dead:
            c.execute("UPDATE jobs SET status='failed', finished_at=?, errors_json="
                      "json_insert(errors_json,'$[#]','interrupted by restart') WHERE id=?",
                      (db.now_iso(), job_id))
        return len(dead)


def missing_pairs(iso3_list: list[str], years: list[int] | None = None) -> list[tuple[str, int]]:
    """(iso3, year) pairs that have an HREA item but no current (non-stale,
    current-threshold) country row, in request order."""
    years = sorted(set(years or range(config.YEAR_MIN, config.YEAR_MAX + 1)))
    with db.session() as c:
        thr = _current_threshold(c)
        have = {(r["iso3"], r["year"]) for r in c.execute(
            "SELECT iso3, year FROM light_stats WHERE region_key='' AND stale=0 "
            "AND lit_threshold=?", (thr,))}
        avail = {(r["iso3"], r["year"]) for r in c.execute("SELECT iso3, year FROM hrea_items")}
    return list(dict.fromkeys((i, y) for i in iso3_list for y in years
                              if (i, y) in avail and (i, y) not in have))


def start_ingest(iso3_list: list[str], years: list[int] | None = None) -> str:
    """Queue every missing or stale (iso3, year) not already queued or running in this
    process; returns the job id."""
    years = sorted(set(years or range(config.YEAR_MIN, config.YEAR_MAX + 1)))
    wanted = missing_pairs(iso3_list, years)
    with _inflight_lock:
        tasks = [t for t in wanted if t not in _inflight]
        _inflight.update(tasks)
    job_id = uuid.uuid4().hex[:12]
    now = db.now_iso()
    status = "queued" if tasks else "done"
    try:
        with db.session() as c:
            c.execute("INSERT INTO jobs (id,status,total,params_json,created_at,started_at,"
                      "finished_at,owner_pid,owner_started) VALUES (?,?,?,?,?,?,?,?,?)",
                      (job_id, status, len(tasks),
                       json.dumps({"iso3": iso3_list, "years": years}), now,
                       None if tasks else now, None if tasks else now, os.getpid(),
                       _own_start()))
    except BaseException:
        with _inflight_lock:
            _inflight.difference_update(tasks)
        raise
    if tasks:
        _ensure_workers()
        for iso3, year in tasks:
            _q.put((job_id, iso3, year))
    log.info("job %s queued %d tasks", job_id, len(tasks))
    return job_id


def job_to_dict(r) -> dict:
    return {"id": r["id"], "status": r["status"], "total": r["total"], "done": r["done"],
            "failed": r["failed"], "errors": [redact(e) for e in json.loads(r["errors_json"])],
            "started_at": r["started_at"], "finished_at": r["finished_at"],
            "created_at": r["created_at"], "params": json.loads(r["params_json"])}


def _reap() -> None:
    try:
        fail_interrupted_jobs(include_self=False)
    except Exception as e:  # reading jobs must still work if the reaper cannot
        log.error("job reaper failed: %s", redact(e)[:200])


def get_job(job_id: str) -> dict | None:
    _reap()
    with db.session() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return job_to_dict(r) if r else None


def list_jobs(limit: int = 50) -> list[dict]:
    _reap()
    with db.session() as c:
        rows = c.execute("SELECT * FROM jobs ORDER BY created_at DESC, rowid DESC LIMIT ?",
                         (limit,)).fetchall()
    return [job_to_dict(r) for r in rows]


# ---- sub-regions ----------------------------------------------------------

def region_key(bbox: list[float]) -> str:
    return ",".join(f"{v:.3f}" for v in bbox)


class RegionRows(list):
    """Light rows for a region, plus how the read went (a list so callers that only
    want the rows keep working)."""
    missing_years: list[int] = []   # years whose read failed in this call
    errors: list[str] = []          # sanitised reasons, "<year>: <message>"
    fresh_all = False               # True only if every year was read from source in this call


def region_series(iso3: str, bbox: list[float], name: str | None) -> tuple[list[dict], bool]:
    """Windowed full-resolution read per available year. Returns (rows, all_cached)."""
    from concurrent.futures import ThreadPoolExecutor

    key = region_key(bbox)
    thr = db.get_settings()["lit_threshold"]
    with db.session() as c:
        items = c.execute("SELECT year,item_id,href FROM hrea_items WHERE iso3=? ORDER BY year",
                          (iso3,)).fetchall()
        have = {r["year"] for r in c.execute(
            "SELECT year FROM light_stats WHERE iso3=? AND region_key=? AND stale=0 "
            "AND lit_threshold=?", (iso3, key, thr))}
    todo = [i for i in items if i["year"] not in have]
    errors: dict[int, str] = {}

    def one(it):
        try:
            m = hrea.read_region_year(it["href"], [float(v) for v in key.split(",")], thr)
            with db.session() as c:
                _upsert_light(c, iso3, key, name, it["year"], m, thr, it["item_id"])
        except Exception as e:
            errors[it["year"]] = redact(f"{it['year']}: {redact(e)[:150]}")

    if todo:
        with ThreadPoolExecutor(max_workers=N_WORKERS) as ex:
            list(ex.map(one, todo))
    if errors:
        log.error("region read failed for %s %s: %s", iso3, key, "; ".join(errors.values()))
    if todo and len(errors) == len(todo):
        raise RuntimeError("; ".join(list(errors.values())[:3]))
    rows = RegionRows(fetch_light_rows(iso3, key))
    rows.missing_years = sorted(errors)
    rows.errors = [errors[y] for y in sorted(errors)]
    rows.fresh_all = bool(items) and not have and not errors
    return rows, not todo


def fetch_light_rows(iso3: str, key: str = "") -> list[dict]:
    with db.session() as c:
        rows = c.execute(
            "SELECT year,mean_light,excess_light,lit_area_km2,valid_pixels,background,"
            "background_method,lit_threshold,stale,item_id,retrieved_at FROM light_stats "
            "WHERE iso3=? AND region_key=? ORDER BY year", (iso3, key)).fetchall()
    return [dict(r) | {"stale": bool(r["stale"])} for r in rows]

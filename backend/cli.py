"""CLI: python -m backend.cli {init,ingest,starter,indicators,health}."""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import config, db, health, ingest, logging_setup, worldbank


def _init() -> None:
    problems = config.validate_config()
    if problems:
        print("config problems:\n  " + "\n  ".join(problems), file=sys.stderr)
        raise SystemExit(2)
    logging_setup.setup()
    applied = db.migrate()
    print(f"migrations applied: {applied or 'none (up to date)'}")


def cmd_init(_a) -> int:
    _init()
    rc = 0
    try:
        r = worldbank.ensure_loaded()
        print(f"world bank: {r or 'already loaded'}")
        if r.get("failed"):
            print(f"WARNING: indicators failed to load: {r['failed']}", file=sys.stderr)
        n = ingest.load_catalog()
        print(f"HREA catalog items: {n}")
    except Exception as e:
        print(f"WARNING: could not load remote catalogs: {e}", file=sys.stderr)
        rc = 0  # offline start is allowed; data endpoints stay empty
    print(json.dumps(db.counts()))
    return rc


def cmd_indicators(_a) -> int:
    _init()
    res = worldbank.load_all_indicators()
    for k, v in res.items():
        print(f"{k}: {v} rows stored")
    print(json.dumps(db.counts()))
    return 0


def cmd_ingest(a) -> int:
    _init()
    ingest.load_catalog()
    known = ingest.hrea_iso3_set()
    if a.all:
        targets = sorted(known)
    else:
        targets = [i.upper() for i in a.iso3]
        bad = [i for i in targets if i not in known]
        if bad:
            print(f"not HREA countries: {bad}", file=sys.stderr)
            return 2
    before = db.counts()
    job_id = ingest.start_ingest(targets, a.years)
    print(f"job {job_id} started for {len(targets)} countries")
    last = None
    while True:
        job = ingest.get_job(job_id)
        cur = (job["done"], job["failed"])
        if cur != last:
            print(f"  {job['status']}: {job['done']}/{job['total']} done, {job['failed']} failed",
                  flush=True)
            last = cur
        if job["status"] in ("done", "failed"):
            break
        time.sleep(2)
    for e in job["errors"]:
        print("  error:", e)
    after = db.counts()
    print("row counts before:", json.dumps(before))
    print("row counts after: ", json.dumps(after))
    with db.session() as c:
        for r in c.execute("SELECT iso3, COUNT(*) n FROM light_stats WHERE region_key='' "
                           f"AND iso3 IN ({','.join('?' * len(targets))}) GROUP BY iso3 "
                           "ORDER BY iso3", targets):
            print(f"  {r['iso3']}: {r['n']} years")
    return 0 if job["status"] == "done" and job["failed"] == 0 else 1


def cmd_starter(_a) -> int:
    """Ingest only the starter-set country-years that are missing; no-op when complete."""
    _init()
    ingest.load_catalog()
    missing = ingest.missing_pairs(config.STARTER_SET)
    if not missing:
        print("starter set complete: nothing to ingest")
        return 0
    print(f"{len(missing)} starter country-years missing")
    return cmd_ingest(argparse.Namespace(all=False, iso3=config.STARTER_SET, years=None))


def cmd_health(a) -> int:
    _init()
    rep = health.report(force=True)
    print(json.dumps(rep, indent=2))
    if not rep["db_ok"] or rep["config_problems"]:
        return 1
    if a.strict and rep["status"] != "ok":
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="backend.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="migrate DB, load World Bank + HREA catalogs if empty")
    sub.add_parser("indicators", help="(re)load World Bank indicators")
    pi = sub.add_parser("ingest", help="ingest nighttime-light rows")
    g = pi.add_mutually_exclusive_group(required=True)
    g.add_argument("--iso3", nargs="+", metavar="ISO3")
    g.add_argument("--all", action="store_true")
    pi.add_argument("--years", nargs="+", type=int)
    sub.add_parser("starter", help="ingest only the missing starter-set country-years")
    ph = sub.add_parser("health", help="DB, config and source checks")
    ph.add_argument("--strict", action="store_true", help="exit 1 if a source is down")
    a = p.parse_args(argv)
    return {"init": cmd_init, "indicators": cmd_indicators, "ingest": cmd_ingest,
            "starter": cmd_starter, "health": cmd_health}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())

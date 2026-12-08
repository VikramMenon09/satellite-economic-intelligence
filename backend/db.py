"""SQLite access (stdlib sqlite3) and a tiny migration runner."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from . import config

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    """Connection that commits on success, rolls back on error, always closes."""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def migrate() -> list[str]:
    """Apply any NNN_*.sql not yet recorded. Returns the files applied."""
    applied: list[str] = []
    conn = _connect()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        conn.commit()
        current = conn.execute("SELECT COALESCE(MAX(version),0) FROM schema_version").fetchone()[0]
        for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
            m = re.match(r"(\d+)_", f.name)
            if not m:
                continue
            version = int(m.group(1))
            if version <= current:
                continue
            # executescript commits; run the script then record the version.
            conn.executescript(f.read_text())
            conn.execute(
                "INSERT INTO schema_version (version, name, applied_at) VALUES (?,?,?)",
                (version, f.name, now_iso()),
            )
            conn.commit()
            applied.append(f.name)
    finally:
        conn.close()
    return applied


def record_provenance(kind: str, url: str, status: str, *, bytes_: int | None = None,
                      pixels: int | None = None, elapsed_ms: int | None = None,
                      detail: str | None = None) -> None:
    """Log an external fetch. Any query string (SAS token) is stripped."""
    clean = url.split("?")[0] if kind.startswith("raster") else url
    try:
        with session() as c:
            c.execute(
                "INSERT INTO provenance (kind,url,status,bytes,pixels,elapsed_ms,detail,fetched_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (kind, clean, status, bytes_, pixels, elapsed_ms, detail, now_iso()),
            )
    except sqlite3.Error:
        pass  # provenance must never break a fetch


# ---- settings -------------------------------------------------------------

def get_settings() -> dict:
    out = dict(config.DEFAULT_SETTINGS)
    with session() as c:
        for r in c.execute("SELECT key, value FROM settings"):
            if r["key"] in out:
                out[r["key"]] = json.loads(r["value"])
    return out


def set_settings(values: dict) -> None:
    with session() as c:
        for k, v in values.items():
            c.execute(
                "INSERT INTO settings (key,value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, json.dumps(v)),
            )


def counts() -> dict:
    with session() as c:
        return {
            "countries": c.execute("SELECT COUNT(DISTINCT iso3) FROM hrea_items").fetchone()[0],
            "light_rows": c.execute(
                "SELECT COUNT(*) FROM light_stats WHERE region_key=''"
            ).fetchone()[0],
            "indicator_rows": c.execute("SELECT COUNT(*) FROM indicator_values").fetchone()[0],
        }

"""Health: DB check plus live source probes (cached 60 s so polling does not hammer them)."""
from __future__ import annotations

import threading
import time

from . import config, db
from .http import client

_lock = threading.Lock()
_cache: dict = {"at": 0.0, "sources": None}
_cfg_cache: dict = {"at": 0.0, "problems": None}
TTL = 60.0


def config_problems(force: bool = False) -> list[str]:
    """validate_config() writes a probe file, so do not run it on every health poll."""
    with _lock:
        if force or _cfg_cache["problems"] is None or time.time() - _cfg_cache["at"] >= TTL:
            _cfg_cache.update(at=time.time(), problems=config.validate_config())
        return list(_cfg_cache["problems"])


def _probe(name: str, url: str) -> dict:
    t0 = time.time()
    try:
        r = client().get(url, timeout=10.0)
        ok = r.status_code == 200
        detail = f"HTTP {r.status_code} in {int((time.time() - t0) * 1000)} ms"
        db.record_provenance("health_" + name, url, str(r.status_code), bytes_=len(r.content),
                             elapsed_ms=int((time.time() - t0) * 1000))
    except Exception as e:
        ok, detail = False, f"{type(e).__name__}: {str(e)[:150]}"
    return {"ok": ok, "checked_at": db.now_iso(), "detail": detail, "label": "live"}


def sources(force: bool = False) -> dict:
    with _lock:
        if not force and _cache["sources"] and time.time() - _cache["at"] < TTL:
            return _cache["sources"]
        s = {
            "planetary_computer": _probe("pc", config.PC_STAC_COLLECTION),
            "world_bank": _probe("wb", f"{config.WB_BASE}/country/KEN?format=json"),
        }
        _cache.update(at=time.time(), sources=s)
        return s


def report(force: bool = False) -> dict:
    try:
        counts = db.counts()
        db_ok = True
    except Exception:
        counts, db_ok = {"countries": 0, "light_rows": 0, "indicator_rows": 0}, False
    src = sources(force)
    return {
        "status": "ok" if db_ok and all(s["ok"] for s in src.values()) else "degraded",
        "db_ok": db_ok,
        "sources": src,
        "counts": counts,
        "config_problems": config_problems(force),
    }

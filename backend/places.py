"""Nominatim place search: cached, max 1 request per second, identifying User-Agent."""
from __future__ import annotations

import json
import threading
import time

from . import config, db
from .http import client

_lock = threading.Lock()
_last = 0.0


def _wait_turn() -> None:
    global _last
    with _lock:
        gap = 1.1 - (time.time() - _last)
        if gap > 0:
            time.sleep(gap)
        _last = time.time()


def search(q: str) -> tuple[list[dict], str, str]:
    """Returns (results, label, retrieved_at). label is 'cached' or 'live'."""
    key = " ".join(q.lower().split())
    with db.session() as c:
        row = c.execute("SELECT result_json, retrieved_at FROM places_cache WHERE q=?",
                        (key,)).fetchone()
        if row:
            return json.loads(row["result_json"]), "cached", row["retrieved_at"]
        iso2_to_3 = {r["iso2"].upper(): r["iso3"] for r in
                     c.execute("SELECT iso2, iso3 FROM wb_countries WHERE iso2 IS NOT NULL")}
    _wait_turn()
    t0 = time.time()
    r = client().get(config.NOMINATIM_URL, params={
        "q": q, "format": "json", "limit": 5, "addressdetails": 1})
    db.record_provenance("nominatim", f"{config.NOMINATIM_URL}?q={key}", str(r.status_code),
                         bytes_=len(r.content), elapsed_ms=int((time.time() - t0) * 1000))
    r.raise_for_status()
    out = []
    for p in r.json():
        s, n, w, e = (float(v) for v in p["boundingbox"])
        cc = (p.get("address", {}).get("country_code") or "").upper()
        out.append({"name": p.get("display_name"), "lat": float(p["lat"]),
                    "lon": float(p["lon"]), "bbox": [w, s, e, n],
                    "iso3_guess": iso2_to_3.get(cc)})
    now = db.now_iso()
    with db.session() as c:
        c.execute("INSERT OR REPLACE INTO places_cache (q,result_json,retrieved_at) "
                  "VALUES (?,?,?)", (key, json.dumps(out), now))
    return out, "live", now

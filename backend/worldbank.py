"""World Bank API: country list and indicators (one indicator per call)."""
from __future__ import annotations

import time

from . import config, db, logging_setup
from .countries import check_against_world_bank
from .http import client
from .redact import redact

log = logging_setup.get("worldbank")

# (id, unit). Names come from the API response when available.
INDICATORS: dict[str, tuple[str, str]] = {
    "NY.GDP.MKTP.KD": ("GDP (constant 2015 US$)", "constant 2015 US$"),
    "NY.GDP.MKTP.PP.KD": ("GDP, PPP (constant international $)", "constant international $"),
    "SP.POP.TOTL": ("Population, total", "people"),
    "EG.ELC.ACCS.ZS": ("Access to electricity (% of population)", "% of population"),
    "EG.USE.ELEC.KH.PC": ("Electric power consumption (kWh per capita)", "kWh per person"),
}


def _get_json(url: str, kind: str):
    last: Exception | None = None
    for attempt in range(3):
        t0 = time.time()
        try:
            r = client().get(url)
            db.record_provenance(kind, url, str(r.status_code), bytes_=len(r.content),
                                 elapsed_ms=int((time.time() - t0) * 1000))
            r.raise_for_status()
            return r.json()
        except Exception as e:  # network or HTTP error: retry with backoff
            last = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"World Bank request failed: {url}: {last}")


def load_countries() -> int:
    """Store real countries (not aggregates). Also verifies the HREA ISO3 table."""
    data = _get_json(f"{config.WB_BASE}/country?format=json&per_page=400", "wb_countries")
    rows = [c for c in data[1] if c["region"]["id"] != "NA"]
    check_against_world_bank({c["id"] for c in rows})
    with db.session() as c:
        c.executemany(
            "INSERT INTO wb_countries (iso3,iso2,name) VALUES (?,?,?) "
            "ON CONFLICT(iso3) DO UPDATE SET iso2=excluded.iso2, name=excluded.name",
            [(r["id"], r["iso2Code"], r["name"]) for r in rows],
        )
    return len(rows)


def load_indicator(ind_id: str) -> int:
    url = (f"{config.WB_BASE}/country/all/indicator/{ind_id}"
           f"?format=json&date={config.YEAR_MIN}:{config.YEAR_MAX}&per_page=20000")
    data = _get_json(url, "wb_indicator")
    if not isinstance(data, list) or len(data) < 2 or data[1] is None:
        raise RuntimeError(f"World Bank returned no data for {ind_id}: {str(data)[:200]}")
    with db.session() as c:
        real = {r[0] for r in c.execute("SELECT iso3 FROM wb_countries")}
        now = db.now_iso()
        name = INDICATORS.get(ind_id, (ind_id, ""))[0]
        rows = []
        for rec in data[1]:
            iso3 = rec.get("countryiso3code")
            if rec.get("value") is None or iso3 not in real:
                continue
            name = rec["indicator"]["value"] or name
            rows.append((ind_id, iso3, int(rec["date"]), float(rec["value"]), now))
        unit = INDICATORS.get(ind_id, ("", ""))[1]
        c.execute(
            "INSERT INTO indicators (id,name,unit) VALUES (?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, unit=excluded.unit",
            (ind_id, name, unit),
        )
        c.executemany(
            "INSERT INTO indicator_values (indicator_id,iso3,year,value,retrieved_at) "
            "VALUES (?,?,?,?,?) ON CONFLICT(indicator_id,iso3,year) DO UPDATE SET "
            "value=excluded.value, retrieved_at=excluded.retrieved_at",
            rows,
        )
    return len(rows)


def load_all_indicators() -> dict[str, int]:
    if _count("wb_countries") == 0:
        load_countries()
    return {i: load_indicator(i) for i in INDICATORS}


def _count(table: str) -> int:
    with db.session() as c:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def ensure_loaded() -> dict:
    """Load countries and any indicator that has no rows yet. One indicator failing does
    not stop the others; failures are returned under "failed" (id -> reason)."""
    out: dict = {}
    if _count("wb_countries") == 0:
        out["countries"] = load_countries()
    failed: dict[str, str] = {}
    for ind_id in INDICATORS:
        with db.session() as c:
            n = c.execute("SELECT COUNT(*) FROM indicator_values WHERE indicator_id=?",
                          (ind_id,)).fetchone()[0]
        if n:
            continue
        try:
            out.setdefault("indicators", {})[ind_id] = load_indicator(ind_id)
        except Exception as e:
            failed[ind_id] = redact(e)[:200]
            log.error("indicator %s failed to load: %s", ind_id, failed[ind_id])
    if failed:
        out["failed"] = failed
    return out

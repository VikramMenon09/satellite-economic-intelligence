"""Shared fixtures.

IMPORTANT: backend.config reads SEI_DB_PATH / SEI_LOG_PATH at import time, so the
environment is pointed at a throwaway temp directory BEFORE anything from `backend`
is imported. The real database (data/app.sqlite) is never touched by this suite.
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="sei-tests-"))
os.environ["SEI_DB_PATH"] = str(_TMP / "test.sqlite")
os.environ["SEI_LOG_PATH"] = str(_TMP / "app.log")
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)

import pytest  # noqa: E402

from backend import config, db, health, ratelimit  # noqa: E402

# Hard guard: refuse to run if the config did not pick up the temp path.
assert config.DB_PATH == _TMP / "test.sqlite", (
    f"backend.config.DB_PATH is {config.DB_PATH}, expected the temp DB; "
    "something imported backend before conftest set SEI_DB_PATH"
)

_TABLES = ["wb_countries", "hrea_items", "light_stats", "indicators", "indicator_values",
           "provenance", "jobs", "settings", "places_cache"]


@pytest.fixture(scope="session", autouse=True)
def _migrated():
    db.migrate()
    yield


@pytest.fixture
def clean_db():
    """Empty every data table (schema stays) and reset in-process state."""
    with db.session() as c:
        for t in _TABLES:
            c.execute(f"DELETE FROM {t}")
    ratelimit.reset()
    health._cache.update(at=0.0, sources=None)
    yield


# ---------------------------------------------------------------------------
# SYNTHETIC seed data for API tests.
# ISO3 codes are REAL (the API validates against hrea_items) but every number is
# obviously synthetic: GDP = 10 * excess_light**2 exactly, so log10(GDP) =
# 1 + 2*log10(excess_light) and the expected statistics are known in closed form.
# Item ids are "SYNTH_..." and hrefs point at example.invalid (never fetched).
# ---------------------------------------------------------------------------
from synthetic import BBOX, EXCESS_2019, GROWTH, INDICATOR, RETRIEVED, SEED_NAMES  # noqa: E402


def _light(c, iso3, year, excess, thr=0.05):
    c.execute(
        "INSERT INTO light_stats (iso3,region_key,year,mean_light,excess_light,lit_area_km2,"
        "valid_pixels,background,background_method,lit_threshold,stale,item_id,retrieved_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,0,?,?)",
        (iso3, "", year, 1.0 + excess / 1000.0, excess, 5.0 * excess, 1000, 0.97,
         "full_median", thr, f"SYNTH_{iso3}_{year}", RETRIEVED))


@pytest.fixture
def seeded(clean_db):
    with db.session() as c:
        for iso3, name in SEED_NAMES.items():
            c.execute("INSERT INTO wb_countries (iso3,iso2,name) VALUES (?,?,?)",
                      (iso3, iso3[:2], name))
            for year in range(2013, 2020):
                c.execute("INSERT INTO hrea_items (item_id,iso3,hrea_name,year,bbox_json,href) "
                          "VALUES (?,?,?,?,?,?)",
                          (f"SYNTH_{iso3}_{year}", iso3, name, year, json.dumps(BBOX),
                           f"https://example.invalid/{iso3}_{year}.tif"))
        c.execute("INSERT INTO indicators (id,name,unit) VALUES (?,?,?)",
                  (INDICATOR, "GDP (synthetic test values)", "constant 2015 US$"))
        c.execute("INSERT INTO indicators (id,name,unit) VALUES (?,?,?)",
                  ("SP.POP.TOTL", "Population (no values seeded)", "people"))
        for iso3, e19 in EXCESS_2019.items():
            e13 = e19 / GROWTH[iso3]
            for year, e in ((2013, e13), (2019, e19)):
                _light(c, iso3, year, e)
                c.execute("INSERT INTO indicator_values VALUES (?,?,?,?,?)",
                          (INDICATOR, iso3, year, 10.0 * e * e, RETRIEVED))
        # ZMB: light is exactly zero in 2019 -> cannot take log -> must be excluded
        _light(c, "ZMB", 2019, 0.0)
        c.execute("INSERT INTO indicator_values VALUES (?,?,?,?,?)",
                  (INDICATOR, "ZMB", 2019, 123.0, RETRIEVED))
        # SEN: light present but no indicator value -> must be excluded
        _light(c, "SEN", 2019, 55.0)
    yield

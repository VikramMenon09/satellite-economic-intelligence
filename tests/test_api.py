"""API tests with FastAPI's TestClient against a temp SQLite DB (see conftest.py).

The seeded rows use REAL ISO3 codes (the API only accepts HREA countries from the
`hrea_items` table) with obviously SYNTHETIC values: GDP = 10 * excess_light^2, item ids
"SYNTH_*", hrefs on example.invalid. The TestClient is used WITHOUT the `with` block so the
lifespan (which would start the network bootstrap thread) does not run.
"""
import csv
import io
import math

import pytest
from fastapi.testclient import TestClient

from backend import config, db, health, ratelimit
from backend.main import app
from synthetic import EXCESS_2019, GROWTH, INDICATOR, SEED_NAMES

client = TestClient(app)


def err(resp):
    body = resp.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    return body["error"]


# ------------------------------------------------------------------ health ---
def test_health_shape(seeded, monkeypatch):
    # The two live source probes are the only external boundary; stub just those.
    monkeypatch.setattr(health, "_probe", lambda name, url: {
        "ok": True, "checked_at": "2026-01-01T00:00:00Z", "detail": "stub", "label": "live"})
    r = client.get("/api/health")
    assert r.status_code == 200
    h = r.json()
    assert h["status"] == "ok" and h["db_ok"] is True
    assert set(h["sources"]) == {"planetary_computer", "world_bank"}
    for s in h["sources"].values():
        assert {"ok", "checked_at", "detail"} <= set(s)
    # counts come from the real (temp) DB, not the stub
    assert h["counts"] == {"countries": len(SEED_NAMES),
                           "light_rows": len(EXCESS_2019) * 2 + 2,
                           "indicator_rows": len(EXCESS_2019) * 2 + 1}


def test_health_is_degraded_when_a_source_is_down(seeded, monkeypatch):
    monkeypatch.setattr(health, "_probe", lambda name, url: {
        "ok": name != "wb", "checked_at": "x", "detail": "stub", "label": "live"})
    h = client.get("/api/health?refresh=true").json()
    assert h["status"] == "degraded"
    assert h["sources"]["world_bank"]["ok"] is False


# ----------------------------------------------------------------- series ---
def test_series_shape(seeded):
    r = client.get("/api/countries/KEN/series")
    assert r.status_code == 200
    d = r.json()
    assert d["country"]["iso3"] == "KEN" and d["country"]["name"] == "Kenya"
    assert len(d["country"]["bbox"]) == 4
    assert [row["year"] for row in d["lights"]] == [2013, 2019]
    row = d["lights"][1]
    for k in ("year", "mean_light", "excess_light", "lit_area_km2", "valid_pixels",
              "background", "item_id", "retrieved_at"):
        assert k in row
    assert row["excess_light"] == EXCESS_2019["KEN"]
    ind = d["indicators"][INDICATOR]
    assert [i["year"] for i in ind] == [2013, 2019]
    assert ind[0]["value"] == pytest.approx(10.0 * (10.0 / GROWTH["KEN"]) ** 2)
    assert ind[1]["value"] == pytest.approx(1000.0)
    assert d["label"] == "cached" and d["source"]


def test_series_is_case_insensitive_on_iso3(seeded):
    assert client.get("/api/countries/ken/series").json()["country"]["iso3"] == "KEN"


def test_series_for_country_with_no_ingested_light_rows_returns_empty_lights(seeded):
    from backend import db as _db
    with _db.session() as c:
        c.execute("DELETE FROM light_stats WHERE iso3='RWA'")
        c.execute("DELETE FROM indicator_values WHERE iso3='RWA'")
    d = client.get("/api/countries/RWA/series").json()
    assert d["country"]["iso3"] == "RWA"
    assert d["lights"] == [] and d["indicators"] == {}


# ---------------------------------------------------------------- analysis ---
def test_analysis_shape(seeded):
    r = client.get("/api/analysis", params={"indicator": INDICATOR, "metric": "excess_light",
                                            "year": 2019})
    assert r.status_code == 200
    a = r.json()
    for k in ("cross_section", "within", "holdout", "points", "growth_points", "excluded",
              "method_notes", "params", "label", "source"):
        assert k in a
    cs = a["cross_section"]
    for k in ("n", "years_used", "r", "r_ci_fisher", "r_ci_bootstrap", "rho", "slope",
              "intercept", "verdict"):
        assert k in cs
    assert cs["n"] == len(EXCESS_2019) == len(a["points"])
    assert cs["years_used"] == [2019]
    assert {"iso3", "name", "x", "y", "year"} <= set(a["points"][0])
    assert a["params"] == {"indicator": INDICATOR, "metric": "excess_light", "year": 2019,
                           "holdout_seed": 42}


def test_analysis_known_answer_on_synthetic_data(seeded):
    # y = 10 * m^2  =>  log10 y = 1 + 2*log10 m exactly: r = 1, slope 2, intercept 1.
    a = client.get("/api/analysis", params={"indicator": INDICATOR, "metric": "excess_light",
                                            "year": 2019}).json()
    cs = a["cross_section"]
    assert cs["r"] == pytest.approx(1.0, abs=1e-9)
    assert cs["slope"] == pytest.approx(2.0, abs=1e-9)
    assert cs["intercept"] == pytest.approx(1.0, abs=1e-9)
    assert cs["verdict"] == "strong"
    p = {pt["iso3"]: pt for pt in a["points"]}
    assert p["KEN"]["x"] == pytest.approx(math.log10(10.0))
    assert p["KEN"]["y"] == pytest.approx(math.log10(1000.0))
    # within-country: ln growth of y is exactly 2 * ln growth of x  => slope 2, intercept 0
    w = a["within"]
    assert w["n"] == len(EXCESS_2019)
    assert w["slope"] == pytest.approx(2.0, abs=1e-9)
    assert w["intercept"] == pytest.approx(0.0, abs=1e-9)
    gp = {pt["iso3"]: pt for pt in a["growth_points"]}
    assert gp["RWA"]["x"] == pytest.approx(math.log(2.0))
    # held-out: perfect line => R2 = 1, model error 0, 4 train / 2 test
    h = a["holdout"]
    assert h["ok"] is True and (h["n_train"], h["n_test"]) == (4, 2)
    assert h["r2"] == pytest.approx(1.0, abs=1e-9)
    assert h["mape_model"] == pytest.approx(0.0, abs=1e-6)
    assert len(h["test_iso3"]) == 2 and set(h["test_iso3"]) <= set(EXCESS_2019)


def test_analysis_lists_excluded_countries_with_reasons(seeded):
    a = client.get("/api/analysis", params={"indicator": INDICATOR, "metric": "excess_light",
                                            "year": 2019}).json()
    ex = {e["iso3"]: e["reason"] for e in a["excluded"]}
    assert "zero or negative" in ex["ZMB"]      # light == 0
    assert "missing indicator" in ex["SEN"]
    assert not {"KEN", "TZA"} & set(ex)
    assert "ZMB" not in {p["iso3"] for p in a["points"]}


def test_analysis_defaults_come_from_settings(seeded):
    a = client.get("/api/analysis").json()
    assert a["params"]["indicator"] == config.DEFAULT_SETTINGS["default_indicator"]
    assert a["params"]["metric"] == config.DEFAULT_SETTINGS["default_metric"]
    assert a["params"]["year"] == config.YEAR_MAX


def test_analysis_with_no_data_is_insufficient_not_an_error(clean_db):
    with db.session() as c:
        c.execute("INSERT INTO indicators (id,name,unit) VALUES (?,?,?)", (INDICATOR, "g", "u"))
    r = client.get("/api/analysis", params={"indicator": INDICATOR, "year": 2019})
    assert r.status_code == 200
    a = r.json()
    assert a["cross_section"]["verdict"] == "insufficient data"
    assert a["holdout"]["ok"] is False


def test_analysis_rejects_bad_parameters(seeded):
    assert err(client.get("/api/analysis", params={"year": 2025})) ["code"] == "invalid_year"
    assert client.get("/api/analysis", params={"year": 2025}).status_code == 400
    r = client.get("/api/analysis", params={"metric": "bogus"})
    assert r.status_code == 400 and err(r)["code"] == "invalid_metric"
    r = client.get("/api/analysis", params={"indicator": "NOT.AN.INDICATOR"})
    assert r.status_code == 400 and err(r)["code"] == "unknown_indicator"


# ------------------------------------------------------------- error codes ---
@pytest.mark.parametrize("bad", ["AB", "ABCD", "K3N", "12", "K-N"])
def test_bad_iso3_is_400(seeded, bad):
    r = client.get(f"/api/countries/{bad}/series")
    assert r.status_code == 400
    assert err(r)["code"] == "invalid_iso3"


def test_bad_iso3_in_tiles_and_ingest_is_400(seeded):
    assert client.get("/api/tiles", params={"iso3": "K1", "year": 2019}).status_code == 400
    r = client.post("/api/ingest", json={"iso3": ["KE"], "years": [2019]})
    assert r.status_code == 400 and err(r)["code"] == "invalid_iso3"


def test_unknown_country_is_404(seeded):
    r = client.get("/api/countries/ZZZ/series")
    assert r.status_code == 404
    assert err(r)["code"] == "unknown_country"


def test_ingest_unknown_country_is_404_and_empty_list_is_400(seeded):
    r = client.post("/api/ingest", json={"iso3": ["ZZZ"]})
    assert r.status_code == 404 and err(r)["code"] == "unknown_country"
    r = client.post("/api/ingest", json={"iso3": []})
    assert r.status_code == 400


def test_unknown_route_uses_the_error_envelope(seeded):
    r = client.get("/api/nope")
    assert r.status_code == 404 and err(r)["code"] == "not_found"


def test_oversize_bbox_is_400(seeded):
    # 6 deg wide x 3 deg high: wider than MAX_BBOX_DEG = 5
    r = client.post("/api/regions/series", json={"iso3": "KEN", "bbox": [34.0, -1.0, 40.0, 2.0]})
    assert r.status_code == 400
    assert err(r)["code"] == "bbox_too_large"


def test_oversize_bbox_in_height_is_400(seeded):
    r = client.post("/api/regions/series", json={"iso3": "KEN", "bbox": [34.0, -4.0, 36.0, 2.0]})
    assert r.status_code == 400 and err(r)["code"] == "bbox_too_large"


@pytest.mark.parametrize("bbox", [
    [36.0, -1.0, 35.0, 0.0],        # west > east
    [36.0, 0.0, 37.0, -1.0],        # south > north
    [36.0, -1.0, 37.0, 95.0],       # latitude out of range
    [36.0, -1.0, 37.0],             # wrong length
])
def test_malformed_bbox_is_400(seeded, bbox):
    r = client.post("/api/regions/series", json={"iso3": "KEN", "bbox": bbox})
    assert r.status_code == 400 and err(r)["code"] == "invalid_bbox"


def test_bbox_outside_country_is_400(seeded):
    r = client.post("/api/regions/series", json={"iso3": "KEN", "bbox": [100.0, 10.0, 101.0, 11.0]})
    assert r.status_code == 400 and err(r)["code"] == "bbox_outside_country"


def test_bbox_of_exactly_the_maximum_size_passes_validation(seeded, monkeypatch):
    # Boundary: 5 x 5 degrees is allowed. Stub only the raster read (the network boundary).
    from backend import ingest
    monkeypatch.setattr(ingest, "region_series", lambda iso3, bbox, name: ([], True))
    r = client.post("/api/regions/series", json={"iso3": "KEN", "bbox": [34.0, -2.0, 39.0, 3.0]})
    assert r.status_code == 200
    body = r.json()
    assert body["region"]["bbox"] == [34.0, -2.0, 39.0, 3.0]
    assert body["label"] == "cached" and body["lights"] == []


def test_tiles_unknown_item_is_404_and_known_has_url(seeded):
    assert client.get("/api/tiles", params={"iso3": "KEN", "year": 2012}).status_code == 404
    d = client.get("/api/tiles", params={"iso3": "KEN", "year": 2019}).json()
    assert d["item_id"] == "SYNTH_KEN_2019"
    assert "{z}/{x}/{y}" in d["url_template"] and "SYNTH_KEN_2019" in d["url_template"]
    assert d["label"] == "historical"


# ---------------------------------------------------------------- listings ---
def test_countries_and_indicators_listing_shape(seeded):
    cs = client.get("/api/countries").json()
    assert len(cs) == len(SEED_NAMES)
    ken = next(c for c in cs if c["iso3"] == "KEN")
    assert ken["name"] == "Kenya"
    assert ken["years_available"] == list(range(2013, 2020))
    assert ken["years_ingested"] == [2013, 2019]
    assert len(ken["bbox"]) == 4
    ind = {i["id"]: i for i in client.get("/api/indicators").json()}
    assert ind[INDICATOR]["non_null"] == len(EXCESS_2019) * 2 + 1
    assert ind["SP.POP.TOTL"]["non_null"] == 0


def test_job_unknown_is_404_and_ingest_with_nothing_to_do_is_done(seeded):
    assert client.get("/api/jobs/doesnotexist").status_code == 404
    # 2012 has no seeded HREA items, so there is nothing to fetch: no network, no workers
    r = client.post("/api/ingest", json={"iso3": ["KEN"], "years": [2012]})
    assert r.status_code == 202
    job = client.get(f"/api/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "done" and job["total"] == 0 and job["errors"] == []
    assert job["id"] in {j["id"] for j in client.get("/api/jobs").json()}


# ---------------------------------------------------------------- settings ---
def test_settings_default_then_round_trip(seeded):
    assert client.get("/api/settings").json() == config.DEFAULT_SETTINGS
    r = client.put("/api/settings", json={"holdout_seed": 7, "default_metric": "mean_light"})
    assert r.status_code == 200
    assert r.json()["holdout_seed"] == 7 and r.json()["stale_rows"] == 0
    got = client.get("/api/settings").json()
    assert got == config.DEFAULT_SETTINGS | {"holdout_seed": 7, "default_metric": "mean_light"}
    # the new seed is actually used by the analysis
    assert client.get("/api/analysis", params={"year": 2019, "indicator": INDICATOR}
                      ).json()["params"]["holdout_seed"] == 7


def test_changing_lit_threshold_marks_stored_rows_stale_and_says_so(seeded):
    n_rows = len(EXCESS_2019) * 2 + 2   # all seeded with threshold 0.05
    r = client.put("/api/settings", json={"lit_threshold": 0.2})
    body = r.json()
    assert r.status_code == 200
    assert body["lit_threshold"] == 0.2
    assert body["stale_rows"] == n_rows
    assert "stale" in body["message"]
    with db.session() as c:
        assert c.execute("SELECT COUNT(*) FROM light_stats WHERE stale=1").fetchone()[0] == n_rows
    # setting the same value again marks nothing new
    assert client.put("/api/settings", json={"lit_threshold": 0.2}).json()["stale_rows"] == 0
    notes = client.get("/api/analysis", params={"year": 2019, "indicator": INDICATOR}
                       ).json()["method_notes"]
    assert any("stale" in n for n in notes)


@pytest.mark.parametrize("payload", [
    {"lit_threshold": -0.1}, {"lit_threshold": 3.5}, {"default_metric": "nope"},
    {"default_indicator": "NOT.AN.INDICATOR"}, {"holdout_seed": -1},
])
def test_invalid_settings_are_rejected_and_not_stored(seeded, payload):
    r = client.put("/api/settings", json=payload)
    assert r.status_code == 400
    assert client.get("/api/settings").json() == config.DEFAULT_SETTINGS


# ------------------------------------------------------------------ export ---
def test_csv_export_is_non_empty_with_header_and_one_row_per_light_row(seeded):
    r = client.get("/api/export/lights.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == len(EXCESS_2019) * 2 + 2
    assert {"iso3", "name", "year", "mean_light", "excess_light", "lit_area_km2",
            "valid_pixels", "background", "label", "source"} <= set(rows[0])
    ken19 = next(x for x in rows if x["iso3"] == "KEN" and x["year"] == "2019")
    assert float(ken19["excess_light"]) == 10.0 and ken19["name"] == "Kenya"
    # rows served from SQLite are "cached"; the origin is a separate column (item 11)
    assert ken19["label"] == "cached" and ken19["underlying_label"] == "historical"


def test_csv_export_of_empty_db_is_header_only(clean_db):
    lines = client.get("/api/export/lights.csv").text.strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith("iso3,name,year")


def test_analysis_json_export_matches_the_analysis_endpoint(seeded):
    params = {"indicator": INDICATOR, "metric": "excess_light", "year": 2019}
    r = client.get("/api/export/analysis.json", params=params)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.json() == client.get("/api/analysis", params=params).json()


# ------------------------------------------------------------- rate limiter ---
def test_ingest_is_rate_limited_with_429_and_retry_after_once_the_bucket_is_full(seeded):
    limit, window = ratelimit.LIMITS["ingest"]
    body = {"iso3": ["KEN"], "years": [2012]}      # no tasks -> no network
    codes = [client.post("/api/ingest", json=body).status_code for _ in range(limit)]
    assert codes == [202] * limit
    r = client.post("/api/ingest", json=body)
    assert r.status_code == 429
    assert err(r)["code"] == "rate_limited"
    assert 1 <= int(r.headers["retry-after"]) <= window


def test_rate_limit_buckets_are_independent(seeded):
    limit, _ = ratelimit.LIMITS["ingest"]
    for _ in range(limit + 1):
        client.post("/api/ingest", json={"iso3": ["KEN"], "years": [2012]})
    assert client.get("/api/settings").status_code == 200       # unlimited endpoint
    r = client.post("/api/regions/series",                       # separate bucket
                    json={"iso3": "KEN", "bbox": [34.0, -1.0, 40.0, 2.0]})
    assert r.status_code == 400


def test_ratelimiter_window_slides_without_sleeping(monkeypatch):
    ratelimit.reset()
    now = [1000.0]
    monkeypatch.setattr(ratelimit.time, "monotonic", lambda: now[0])
    limit, window = ratelimit.LIMITS["places"]
    assert all(ratelimit.check("places", "1.2.3.4") == 0.0 for _ in range(limit))
    wait = ratelimit.check("places", "1.2.3.4")
    assert wait == pytest.approx(window)                  # blocked, must wait the full window
    assert ratelimit.check("places", "5.6.7.8") == 0.0    # other client unaffected
    now[0] += window + 0.1
    assert ratelimit.check("places", "1.2.3.4") == 0.0    # window passed, allowed again
    ratelimit.reset()


# ------------------------------------------------- extra contract checks ---
def test_ingest_all_and_list_forms_are_accepted_when_there_is_nothing_to_fetch(seeded):
    # years=[2012]: no seeded HREA item for that year -> no tasks -> no network
    for iso3 in ("all", "ALL", ["KEN", "TZA"]):
        r = client.post("/api/ingest", json={"iso3": iso3, "years": [2012]})
        assert r.status_code == 202, (iso3, r.text)
    r = client.post("/api/ingest", json={"iso3": "KEN", "years": [2012]})  # bare string != "all"
    assert r.status_code == 400 and err(r)["code"] == "invalid_iso3"


def test_ingest_year_outside_range_is_400(seeded):
    r = client.post("/api/ingest", json={"iso3": ["KEN"], "years": [1999]})
    assert r.status_code == 400 and err(r)["code"] == "invalid_year"


def test_missing_required_query_param_uses_the_error_envelope_with_422(seeded):
    r = client.get("/api/tiles", params={"iso3": "KEN"})
    assert r.status_code == 422 and err(r)["code"] == "validation_error"


def test_cors_allows_the_frontend_origin_only(seeded):
    ok = client.options("/api/settings", headers={
        "Origin": "http://localhost:5112", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5112"
    other = client.options("/api/settings", headers={
        "Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in other.headers


def test_reverting_lit_threshold_clears_stale_flag_on_rows_computed_with_that_value(seeded):
    client.put("/api/settings", json={"lit_threshold": 0.2})
    client.put("/api/settings", json={"lit_threshold": 0.05})
    with db.session() as c:
        n = c.execute("SELECT COUNT(*) FROM light_stats WHERE stale=1 AND lit_threshold=0.05"
                      ).fetchone()[0]
    assert n == 0

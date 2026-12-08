"""Regression tests for the reviewed backend defects (ingest races, partial failures,
signed-URL redaction, job ownership, labels, science caveat, World Bank repair).

Nothing here touches the network: raster reads, HTTP and the World Bank are stubbed at
the module boundary, and the DB is the temp DB from conftest.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend import analysis, config, db, health, hrea, ingest, worldbank
from backend.main import app
from backend.redact import redact
from synthetic import INDICATOR, RETRIEVED

client = TestClient(app)

SIGNED = ("https://hreasa.blob.core.windows.net/hrea/Kenya_rade9lnmu_2019.tif"
          "?st=2026-12-01T00%3A00%3A00Z&se=2026-12-02T00%3A00%3A00Z&sp=r&sv=2021-06-08"
          "&skoid=1234-abcd-5678&sktid=tenant&sig=SECRETSIGNATURE%2Bxyz%3D")
M = {"mean_light": 1.0, "excess_light": 2.0, "lit_area_km2": 3.0, "valid_pixels": 10,
     "background": 0.97, "background_method": "full_median"}


def _job(job_id="j1", total=1, status="queued", owner_pid=None):
    with db.session() as c:
        c.execute("INSERT INTO jobs (id,status,total,created_at,owner_pid) VALUES (?,?,?,?,?)",
                  (job_id, status, total, RETRIEVED, owner_pid))


def _jobrow(job_id="j1"):
    with db.session() as c:
        return dict(c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())


@pytest.fixture
def isolated_queue(monkeypatch):
    """start_ingest without worker threads: tasks stay in a private queue."""
    q = queue.Queue()
    monkeypatch.setattr(ingest, "_q", q)
    monkeypatch.setattr(ingest, "_ensure_workers", lambda: None)
    monkeypatch.setattr(ingest, "_inflight", set())
    return q


@pytest.fixture
def log_records():
    """Collect records from the sei.* loggers (they do not propagate to caplog)."""
    recs: list[logging.LogRecord] = []

    class H(logging.Handler):
        def emit(self, record):
            recs.append(record)

    h, root = H(), logging.getLogger("sei")
    root.addHandler(h)
    yield recs
    root.removeHandler(h)


def _assert_clean(text: str):
    for bad in ("sig=", "skoid", "SECRETSIGNATURE", "?", "sktid", "se="):
        assert bad not in text, f"{bad!r} leaked in {text!r}"


# ---------------------------------------------------------------- item 1 -------
def test_run_task_skips_the_read_when_a_current_row_already_exists(seeded, monkeypatch):
    # seeded has a current (stale=0, threshold 0.05) KEN 2019 row
    def boom(*a, **k):
        raise AssertionError("raster was read twice")
    monkeypatch.setattr(hrea, "read_country_year", boom)
    _job()
    ingest._run_task("j1", "KEN", 2019)
    j = _jobrow()
    assert (j["done"], j["failed"], j["status"]) == (1, 0, "done")


def test_run_task_still_reads_when_the_row_is_stale(seeded, monkeypatch):
    with db.session() as c:
        c.execute("UPDATE light_stats SET stale=1 WHERE iso3='KEN' AND year=2019")
    calls = []
    monkeypatch.setattr(hrea, "read_country_year", lambda href, thr: calls.append(href) or dict(M))
    _job()
    ingest._run_task("j1", "KEN", 2019)
    assert len(calls) == 1 and _jobrow()["done"] == 1


def test_overlapping_jobs_do_not_queue_the_same_pair_twice(seeded, isolated_queue):
    a = ingest.start_ingest(["KEN"], [2014, 2015])
    b = ingest.start_ingest(["KEN"], [2014, 2015])
    c = ingest.start_ingest(["KEN"], [2014, 2016])
    assert [ingest.get_job(j)["total"] for j in (a, b, c)] == [2, 0, 1]
    assert ingest.get_job(b)["status"] == "done"
    assert sorted((t[1], t[2]) for t in list(isolated_queue.queue)) == [
        ("KEN", 2014), ("KEN", 2015), ("KEN", 2016)]


def test_pair_can_be_queued_again_after_its_task_finished(seeded, isolated_queue, monkeypatch):
    monkeypatch.setattr(hrea, "read_country_year", lambda href, thr: dict(M))
    a = ingest.start_ingest(["KEN"], [2014])
    job_id, iso3, year = isolated_queue.get_nowait()
    ingest._run_task(job_id, iso3, year)
    assert ingest.get_job(a)["status"] == "done" and ingest._inflight == set()
    with db.session() as c:
        c.execute("DELETE FROM light_stats WHERE iso3='KEN' AND year=2014")
    assert ingest.get_job(ingest.start_ingest(["KEN"], [2014]))["total"] == 1


# ---------------------------------------------------------------- item 2 + 11 ---
def _region_body():
    return {"iso3": "KEN", "bbox": [34.0, -1.0, 36.0, 1.0], "name": "box"}


def test_region_partial_failure_reports_missing_years_errors_and_incomplete(seeded, monkeypatch):
    def read(href, bbox, thr):
        if href.endswith("KEN_2015.tif") or href.endswith("KEN_2017.tif"):
            raise RuntimeError(f"read failed {SIGNED}")
        return dict(M)
    monkeypatch.setattr(hrea, "read_region_year", read)
    r = client.post("/api/regions/series", json=_region_body())
    assert r.status_code == 200
    d = r.json()
    assert d["complete"] is False and d["missing_years"] == [2015, 2017]
    assert len(d["errors"]) == 2 and all(isinstance(e, str) for e in d["errors"])
    assert [row["year"] for row in d["lights"]] == [2013, 2014, 2016, 2018, 2019]
    assert d["label"] == "cached"          # not every year was fetched fresh
    _assert_clean(r.text)


def test_region_all_years_fresh_is_complete_and_historical_then_cached(seeded, monkeypatch):
    monkeypatch.setattr(hrea, "read_region_year", lambda href, bbox, thr: dict(M))
    d = client.post("/api/regions/series", json=_region_body()).json()
    assert d["complete"] is True and d["missing_years"] == [] and d["errors"] == []
    assert d["label"] == "historical" and d["underlying_label"] == "historical"
    again = client.post("/api/regions/series", json=_region_body()).json()
    assert again["label"] == "cached" and again["complete"] is True


def test_region_mixed_fresh_and_cached_years_is_labelled_cached(seeded, monkeypatch):
    calls = []
    def read(href, bbox, thr):
        calls.append(href)
        if href.endswith("KEN_2015.tif") and len(calls) <= 7:
            raise RuntimeError("boom")
        return dict(M)
    monkeypatch.setattr(hrea, "read_region_year", read)
    client.post("/api/regions/series", json=_region_body())       # 2015 fails
    d = client.post("/api/regions/series", json=_region_body()).json()   # only 2015 fresh
    assert d["complete"] is True and d["label"] == "cached"


def test_csv_rows_are_cached_with_underlying_label_historical(seeded):
    import csv, io
    rows = list(csv.DictReader(io.StringIO(client.get("/api/export/lights.csv").text)))
    assert rows and {r["label"] for r in rows} == {"cached"}
    assert {r["underlying_label"] for r in rows} == {"historical"}


# ---------------------------------------------------------------- item 3 -------
def test_validate_config_ignores_a_fixed_write_probe_name(tmp_path, monkeypatch):
    (tmp_path / ".write_probe").mkdir()      # the old fixed name cannot be written
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "a.sqlite")
    monkeypatch.setattr(config, "LOG_PATH", tmp_path / "app.log")
    assert config.validate_config() == []


def test_validate_config_is_safe_to_call_concurrently(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "a.sqlite")
    monkeypatch.setattr(config, "LOG_PATH", tmp_path / "app.log")
    results = []
    ts = [threading.Thread(target=lambda: [results.append(config.validate_config())
                                           for _ in range(30)]) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(results) == 240 and all(r == [] for r in results)
    assert not list(tmp_path.glob(".write_probe*"))


def test_health_does_not_write_probe_on_every_call(clean_db, monkeypatch):
    n = []
    monkeypatch.setattr(config, "validate_config", lambda: n.append(1) or [])
    monkeypatch.setattr(health, "_cfg_cache", {"at": 0.0, "problems": None})
    monkeypatch.setattr(health, "_probe", lambda name, url: {
        "ok": True, "checked_at": "x", "detail": "stub", "label": "live"})
    for _ in range(5):
        assert client.get("/api/health").json()["config_problems"] == []
    assert len(n) == 1
    client.get("/api/health?refresh=true")
    assert len(n) == 2


# ---------------------------------------------------------------- item 4 -------
def _dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_fail_interrupted_jobs_spares_jobs_owned_by_another_live_process(seeded):
    live_other = os.getppid()               # the pytest launcher: alive and not us
    assert live_other != os.getpid()
    _job("live", status="running", owner_pid=live_other)
    _job("dead", status="running", owner_pid=_dead_pid())
    _job("mine", status="queued", owner_pid=os.getpid())
    _job("legacy", status="running", owner_pid=None)
    _job("finished", status="done", owner_pid=_dead_pid())
    assert ingest.fail_interrupted_jobs() == 3
    status = {j: _jobrow(j)["status"] for j in ("live", "dead", "mine", "legacy", "finished")}
    assert status == {"live": "running", "dead": "failed", "mine": "failed",
                      "legacy": "failed", "finished": "done"}
    assert "interrupted by restart" in _jobrow("dead")["errors_json"]


def test_start_ingest_records_the_owner_pid(seeded, isolated_queue):
    job_id = ingest.start_ingest(["KEN"], [2014])
    assert _jobrow(job_id)["owner_pid"] == os.getpid()


# ---------------------------------------------------------------- item 5 -------
def test_row_written_after_the_threshold_changed_is_stale(seeded, monkeypatch):
    with db.session() as c:
        c.execute("DELETE FROM light_stats WHERE iso3='KEN' AND year=2019")

    def slow_read(href, thr):                 # setting changes during the raster read
        db.set_settings({"lit_threshold": 0.2})
        return dict(M)
    monkeypatch.setattr(hrea, "read_country_year", slow_read)
    _job()
    ingest._run_task("j1", "KEN", 2019)
    with db.session() as c:
        r = c.execute("SELECT stale, lit_threshold FROM light_stats "
                      "WHERE iso3='KEN' AND year=2019").fetchone()
    assert (r["stale"], r["lit_threshold"]) == (1, 0.05)


def test_row_written_with_the_current_threshold_is_not_stale(seeded, monkeypatch):
    with db.session() as c:
        c.execute("DELETE FROM light_stats WHERE iso3='KEN' AND year=2019")
    monkeypatch.setattr(hrea, "read_country_year", lambda href, thr: dict(M))
    _job()
    ingest._run_task("j1", "KEN", 2019)
    with db.session() as c:
        assert c.execute("SELECT stale FROM light_stats WHERE iso3='KEN' AND year=2019"
                         ).fetchone()[0] == 0


def test_start_ingest_does_not_treat_stale_or_old_threshold_rows_as_present(seeded, isolated_queue):
    with db.session() as c:
        c.execute("UPDATE light_stats SET stale=1 WHERE iso3='KEN' AND year=2013")
        # stale=0 but computed with another threshold (the race left it unflagged)
        c.execute("UPDATE light_stats SET lit_threshold=0.2 WHERE iso3='KEN' AND year=2019")
    job = ingest.get_job(ingest.start_ingest(["KEN"], [2013, 2019]))
    assert job["total"] == 2


# ---------------------------------------------------------------- item 6 -------
def _set_backgrounds(metric_bg: dict):
    with db.session() as c:
        for (iso3, year), b in metric_bg.items():
            c.execute("UPDATE light_stats SET background=? WHERE iso3=? AND year=? "
                      "AND region_key=''", (b, iso3, year))


@pytest.fixture
def shifted(seeded):
    # backgrounds rise 0.935 -> 0.976 (shift 0.041) for four countries; 0.06 for the rest
    bg = {}
    for i, iso3 in enumerate(("KEN", "TZA", "UGA", "RWA", "ETH", "GHA")):
        bg[(iso3, 2013)] = 0.935
        bg[(iso3, 2019)] = 0.935 + (0.041 if i < 4 else 0.06)
    _set_backgrounds(bg)


def _an(metric, **kw):
    return client.get("/api/analysis", params={"indicator": INDICATOR, "metric": metric,
                                               "year": 2019}).json()


def test_growth_points_carry_background_start_end_and_shift(shifted):
    gp = {p["iso3"]: p for p in _an("excess_light")["growth_points"]}
    k = gp["KEN"]
    assert k["background_start"] == 0.935 and k["background_end"] == pytest.approx(0.976)
    assert k["background_shift"] == pytest.approx(0.041)


def test_lit_area_is_flagged_confounded_when_shift_exceeds_threshold(shifted):
    # median |shift| = 0.041 < threshold 0.05 -> not confounded at the default threshold
    assert _an("lit_area_km2")["within"]["background_confounded"] is False
    db.set_settings({"lit_threshold": 0.03})
    try:
        a = _an("lit_area_km2")
        w = a["within"]
        assert w["background_confounded"] is True
        assert w["median_abs_background_shift"] == pytest.approx(0.041)
        assert "confounded" in w["caveat"] and "excess_light" in w["caveat"]
        assert any("confounded" in n and "background" in n for n in a["method_notes"])
        assert _an("mean_light")["within"]["background_confounded"] is True
        # excess_light is never flagged
        e = _an("excess_light")
        assert e["within"]["background_confounded"] is False and e["within"]["caveat"] is None
        assert not any("confounded" in n for n in e["method_notes"])
    finally:
        db.set_settings({"lit_threshold": 0.05})


def test_excess_light_noise_note_is_always_present(seeded):
    for metric in config.METRICS:
        notes = _an(metric)["method_notes"]
        assert any("excess_light" in n and "above-median noise" in n and "area" in n
                   for n in notes)


# ---------------------------------------------------------------- item 7 -------
def test_ensure_loaded_repairs_a_partially_loaded_world_bank(clean_db, monkeypatch):
    with db.session() as c:
        c.execute("INSERT INTO wb_countries (iso3,iso2,name) VALUES ('KEN','KE','Kenya')")
    loaded, fail = [], {"EG.ELC.ACCS.ZS"}

    def load(ind_id):
        if ind_id in fail:
            raise RuntimeError(f"World Bank request failed: {SIGNED}")
        loaded.append(ind_id)
        with db.session() as c:
            c.execute("INSERT INTO indicator_values VALUES (?,?,?,?,?)",
                      (ind_id, "KEN", 2019, 1.0, RETRIEVED))
        return 1
    monkeypatch.setattr(worldbank, "load_indicator", load)

    out = worldbank.ensure_loaded()
    assert set(out["failed"]) == {"EG.ELC.ACCS.ZS"}
    assert "sig=" not in json.dumps(out) and "?" not in json.dumps(out)
    assert sorted(loaded) == sorted(set(worldbank.INDICATORS) - fail)   # others not aborted

    fail.clear(); loaded.clear()                    # second run repairs only the gap
    out2 = worldbank.ensure_loaded()
    assert loaded == ["EG.ELC.ACCS.ZS"] and "failed" not in out2
    assert worldbank.ensure_loaded() == {}          # complete: no-op


# ---------------------------------------------------------------- item 8 -------
def test_missing_pairs_reports_only_missing_years_and_is_empty_when_complete(seeded):
    # KEN has current 2013 and 2019 rows; items exist for 2013..2019
    assert ingest.missing_pairs(["KEN"]) == [("KEN", y) for y in range(2014, 2019)]
    with db.session() as c:
        for y in range(2014, 2019):
            c.execute("INSERT INTO light_stats (iso3,region_key,year,lit_threshold,stale,"
                      "retrieved_at) VALUES ('KEN','',?,0.05,0,?)", (y, RETRIEVED))
    assert ingest.missing_pairs(["KEN"]) == []


def test_cli_starter_is_a_noop_when_complete_and_ingests_only_the_gap(seeded, monkeypatch, capsys):
    from backend import cli
    monkeypatch.setattr(config, "STARTER_SET", ["KEN"])
    monkeypatch.setattr(ingest, "load_catalog", lambda force=False: 1)
    started = []
    monkeypatch.setattr(ingest, "start_ingest", lambda iso3, years=None: started.append(iso3)
                        or "nojob")
    monkeypatch.setattr(ingest, "get_job", lambda j: {"status": "done", "done": 5, "failed": 0,
                                                      "total": 5, "errors": []})
    assert cli.main(["starter"]) == 0 and started == [["KEN"]]
    with db.session() as c:
        for y in range(2014, 2019):
            c.execute("INSERT INTO light_stats (iso3,region_key,year,lit_threshold,stale,"
                      "retrieved_at) VALUES ('KEN','',?,0.05,0,?)", (y, RETRIEVED))
    started.clear()
    assert cli.main(["starter"]) == 0 and started == []
    assert "nothing to ingest" in capsys.readouterr().out


# ---------------------------------------------------------------- item 9 -------
def test_redact_removes_query_strings_and_sas_fragments():
    for text in (SIGNED, f"GDAL: /vsicurl/{SIGNED}: HTTP 403", "bad ?sv=2021&sig=abc",
                 "sig%3DABC&skoid%3Dxyz", f"'{SIGNED}'"):
        _assert_clean(redact(text))
    assert redact(SIGNED) == SIGNED.split("?")[0]
    assert redact("plain error 404") == "plain error 404"


def test_signed_url_never_reaches_db_api_or_logs_for_country_ingest(seeded, monkeypatch,
                                                                    log_records):
    def boom(href, thr):
        raise RuntimeError(f"HTTP 403 reading /vsicurl/{SIGNED}")
    monkeypatch.setattr(hrea, "read_country_year", boom)
    with db.session() as c:
        c.execute("DELETE FROM light_stats WHERE iso3='KEN' AND year=2019")
    _job()
    ingest._run_task("j1", "KEN", 2019)
    _assert_clean(_jobrow()["errors_json"])
    assert _jobrow()["failed"] == 1
    _assert_clean(client.get("/api/jobs").text)
    _assert_clean(client.get("/api/jobs/j1").text)
    assert log_records
    for rec in log_records:
        _assert_clean(rec.getMessage())


def test_old_jobs_with_a_stored_url_are_redacted_when_listed(seeded):
    with db.session() as c:
        c.execute("INSERT INTO jobs (id,status,total,failed,errors_json,created_at) "
                  "VALUES ('old','failed',1,1,?,?)", (json.dumps([f"KEN 2019: {SIGNED}"]), RETRIEVED))
    _assert_clean(client.get("/api/jobs/old").text)


def test_mark_result_redacts_whatever_it_is_given(seeded):
    _job()
    ingest._mark_result("j1", f"KEN 2019: {SIGNED}")
    _assert_clean(_jobrow()["errors_json"])


def test_region_502_body_and_logs_are_redacted(seeded, monkeypatch, log_records):
    def boom(href, bbox, thr):
        raise RuntimeError(f"HTTP 403 {SIGNED}")
    monkeypatch.setattr(hrea, "read_region_year", boom)
    r = client.post("/api/regions/series", json=_region_body())
    assert r.status_code == 502
    _assert_clean(r.text)
    assert log_records
    for rec in log_records:
        _assert_clean(rec.getMessage())


def test_hrea_read_error_and_log_are_redacted(monkeypatch, log_records):
    from rasterio.errors import RasterioIOError
    monkeypatch.setattr(hrea, "sign", lambda href, force=False: f"{href}?sig=SECRETSIGNATURE")
    monkeypatch.setattr(hrea.time, "sleep", lambda s: None)

    def fake_open(url):
        raise RasterioIOError(f"'{SIGNED}' not recognized as a supported file format")
    monkeypatch.setattr(hrea.rasterio, "open", fake_open)
    with pytest.raises(hrea.RasterReadError) as ei:
        hrea._with_retries(SIGNED.split("?")[0], lambda src: None)
    _assert_clean(str(ei.value))
    assert log_records
    for rec in log_records:
        _assert_clean(rec.getMessage())


# ---------------------------------------------------------------- item 10 ------
@pytest.mark.parametrize("done,failed,total,status", [
    (1, 0, 1, "done"),          # single success
    (0, 1, 1, "failed"),        # every task failed
    (2, 1, 3, "done"),          # mixed: job is done, failures are counted
])
def test_mark_result_terminal_states(seeded, done, failed, total, status):
    _job(total=total, status="running")
    for i in range(done + failed):
        ingest._mark_result("j1", None if i < done else f"KEN 20{i}: boom")
    j = _jobrow()
    assert (j["status"], j["done"], j["failed"]) == (status, done, failed)
    assert j["finished_at"] is not None
    assert len(json.loads(j["errors_json"])) == failed


def test_mark_result_is_not_terminal_until_every_task_reported(seeded):
    _job(total=3, status="running")
    ingest._mark_result("j1", None)
    ingest._mark_result("j1", "KEN 2013: boom")
    j = _jobrow()
    assert (j["status"], j["finished_at"], j["done"], j["failed"]) == ("running", None, 1, 1)
    ingest._mark_result("j1", None)
    assert _jobrow()["status"] == "done"


def test_mark_result_caps_stored_errors_at_50(seeded):
    _job(total=60, status="running")
    for i in range(60):
        ingest._mark_result("j1", f"KEN {i}: boom")
    j = _jobrow()
    assert j["failed"] == 60 and len(json.loads(j["errors_json"])) == 50
    assert j["status"] == "failed"


class _Resp:
    def __init__(self, token="tok", expiry=None, status=200):
        self.status_code, self.content = status, b"{}"
        self._d = {"token": token} | ({"msft:expiry": expiry} if expiry else {})

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._d


class _Client:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), 0

    def get(self, url):
        self.calls += 1
        return self.responses.pop(0)


@pytest.fixture
def token_state(monkeypatch):
    state = {"token": None, "expires": 0.0}
    monkeypatch.setattr(hrea, "_tok", state)
    return state


def test_get_token_fetches_once_then_serves_from_cache(clean_db, token_state, monkeypatch):
    cl = _Client(_Resp("t1"), _Resp("t2"))
    monkeypatch.setattr(hrea, "client", lambda: cl)
    assert hrea.get_token() == "t1" and hrea.get_token() == "t1"
    assert cl.calls == 1
    assert hrea.get_token(force=True) == "t2" and cl.calls == 2   # force refreshes


def test_get_token_refreshes_inside_the_five_minute_expiry_margin(clean_db, token_state,
                                                                  monkeypatch):
    cl = _Client(_Resp("new"))
    monkeypatch.setattr(hrea, "client", lambda: cl)
    token_state.update(token="old", expires=time.time() + 120)      # < 300 s left
    assert hrea.get_token() == "new" and cl.calls == 1
    cl2 = _Client(_Resp("never"))
    monkeypatch.setattr(hrea, "client", lambda: cl2)
    token_state.update(token="fresh", expires=time.time() + 3600)   # plenty left
    assert hrea.get_token() == "fresh" and cl2.calls == 0


def test_get_token_uses_the_expiry_in_the_response_and_a_6h_default(clean_db, token_state,
                                                                    monkeypatch):
    far = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() + 86400))
    monkeypatch.setattr(hrea, "client", lambda: _Client(_Resp("a", expiry=far)))
    hrea.get_token(force=True)
    assert 86000 < token_state["expires"] - time.time() <= 86400
    monkeypatch.setattr(hrea, "client", lambda: _Client(_Resp("b")))
    hrea.get_token(force=True)
    assert 6 * 3600 - 60 < token_state["expires"] - time.time() <= 6 * 3600


def test_get_token_http_error_raises_and_keeps_the_old_token(clean_db, token_state, monkeypatch):
    monkeypatch.setattr(hrea, "client", lambda: _Client(_Resp(status=403)))
    token_state.update(token="old", expires=time.time() + 10)       # due for refresh
    with pytest.raises(RuntimeError):
        hrea.get_token()
    assert token_state["token"] == "old"
    with db.session() as c:        # the failed call is still recorded as provenance
        assert c.execute("SELECT status FROM provenance WHERE kind='sas_token'"
                         ).fetchone()[0] == "403"


def test_sign_appends_the_token_as_a_query_string(clean_db, token_state, monkeypatch):
    monkeypatch.setattr(hrea, "client", lambda: _Client(_Resp("abc")))
    assert hrea.sign("https://h/x.tif") == "https://h/x.tif?abc"


def test_within_reports_the_measured_background_correlation_and_leave_one_out(shifted):
    a = _an("mean_light")
    w = a["within"]
    for k in ("background_shift_r", "background_shift_r_ci_fisher",
              "background_shift_r_indicator", "leave_one_out"):
        assert k in w
    assert w["background_shift_r"] is None or -1.0 <= w["background_shift_r"] <= 1.0
    assert "leave_one_out" in a["cross_section"]
    if w["background_confounded"]:
        assert "background" in w["caveat"]


def test_cors_default_follows_frontend_port(monkeypatch):
    """Overriding the frontend port must not leave CORS pinned to 5112."""
    import importlib

    from backend import config

    monkeypatch.setenv("SEI_FRONTEND_PORT", "5192")
    monkeypatch.delenv("SEI_CORS_ORIGINS", raising=False)
    try:
        importlib.reload(config)
        assert config.CORS_ORIGINS == ["http://localhost:5192", "http://127.0.0.1:5192"]
    finally:
        monkeypatch.undo()
        importlib.reload(config)


# ------------------------------------------- review pass: reused PIDs, reaper --
def _set_started(job_id, started):
    with db.session() as c:
        c.execute("UPDATE jobs SET owner_started=? WHERE id=?", (started, job_id))


def test_job_whose_owner_pid_was_reused_by_another_process_is_failed(seeded):
    live = os.getppid()                       # alive, but not the process that queued it
    _job("reused", owner_pid=live)
    _set_started("reused", "Thu Jan  1 00:00:00 1970")
    _job("same", owner_pid=live)
    _set_started("same", ingest._proc_start(live))
    assert ingest.fail_interrupted_jobs() == 1
    assert _jobrow("reused")["status"] == "failed"
    assert "interrupted by restart" in _jobrow("reused")["errors_json"]
    assert _jobrow("same")["status"] == "queued"


def test_include_self_false_spares_this_process_own_jobs(seeded):
    _job("mine", owner_pid=os.getpid())
    _set_started("mine", ingest._own_start())
    _job("dead", owner_pid=_dead_pid())
    assert ingest.fail_interrupted_jobs(include_self=False) == 1
    assert _jobrow("mine")["status"] == "queued"
    assert _jobrow("dead")["status"] == "failed"


def test_reading_jobs_reaps_a_job_whose_owner_died(seeded):
    _job("orphan", status="running", owner_pid=_dead_pid())
    _job("mine", owner_pid=os.getpid())
    _set_started("mine", ingest._own_start())
    assert ingest.get_job("orphan")["status"] == "failed"
    by_id = {j["id"]: j["status"] for j in ingest.list_jobs()}
    assert by_id["orphan"] == "failed"
    assert by_id["mine"] == "queued"


def test_start_ingest_records_when_the_owner_started(seeded, isolated_queue):
    job_id = ingest.start_ingest(["KEN"], [2014])
    row = _jobrow(job_id)
    assert row["owner_started"] is not None
    assert row["owner_started"] == ingest._own_start()

"""FastAPI app: all routes under /api. Errors use {"error": {"code", "message"}}."""
from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import analysis, config, db, health, ingest, logging_setup, places, ratelimit, worldbank
from .redact import redact

log = logging_setup.get("api")

SOURCE_LIGHTS = ("HREA nighttime lights (light-composite), Microsoft Planetary Computer, "
                 "CC-BY-4.0")
SOURCE_WB = "World Bank World Development Indicators API"
ISO3_RE = re.compile(r"^[A-Za-z]{3}$")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        self.status, self.code, self.message, self.headers = status, code, message, headers


def _err(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status,
                        headers=headers)


def _bootstrap_data() -> None:
    """If the DB is empty (API started without run.sh), load catalogs in the background."""
    try:
        worldbank.ensure_loaded()
        ingest.load_catalog()
    except Exception as e:
        log.error("background catalog load failed: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging_setup.setup()
    problems = config.validate_config()
    if problems:
        raise RuntimeError("; ".join(problems))
    db.migrate()
    n = ingest.fail_interrupted_jobs()
    if n:
        log.warning("marked %d interrupted jobs as failed", n)
    threading.Thread(target=_bootstrap_data, daemon=True, name="bootstrap").start()
    log.info("api started on port %s", config.API_PORT)
    yield


app = FastAPI(title="Satellite Economic Intelligence", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"],
    allow_headers=["*"], expose_headers=["Content-Disposition", "X-Data-Label", "X-Data-Source", "Retry-After"],
)


@app.exception_handler(ApiError)
async def _api_error(_: Request, e: ApiError):
    return _err(e.status, e.code, e.message, e.headers)


@app.exception_handler(StarletteHTTPException)
async def _http_error(_: Request, e: StarletteHTTPException):
    code = {404: "not_found", 405: "method_not_allowed"}.get(e.status_code, "http_error")
    return _err(e.status_code, code, str(e.detail))


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, e: RequestValidationError):
    first = e.errors()[0] if e.errors() else {}
    loc = ".".join(str(p) for p in first.get("loc", []))
    return _err(422, "validation_error", f"{loc}: {first.get('msg', 'invalid request')}")


@app.exception_handler(Exception)
async def _unhandled(_: Request, e: Exception):
    log.exception("unhandled error")
    return _err(500, "internal_error", "internal server error")


@app.middleware("http")
async def _access_log(request: Request, call_next):
    t0 = time.time()
    resp = await call_next(request)
    logging_setup.log(log, logging.INFO, "request", method=request.method,
                      path=request.url.path, status=resp.status_code,
                      ms=int((time.time() - t0) * 1000))
    return resp


# ---- helpers ----------------------------------------------------------------

def _limit(bucket: str, request: Request) -> None:
    wait = ratelimit.check(bucket, request.client.host if request.client else "?")
    if wait > 0:
        raise ApiError(429, "rate_limited", f"too many requests; retry in {math.ceil(wait)} s",
                       {"Retry-After": str(math.ceil(wait))})


def _iso3(value: str) -> str:
    if not isinstance(value, str) or not ISO3_RE.match(value):
        raise ApiError(400, "invalid_iso3", f"{value!r} is not a 3-letter ISO3 code")
    return value.upper()


def _hrea_country(iso3: str) -> dict:
    iso3 = _iso3(iso3)
    with db.session() as c:
        rows = c.execute("SELECT hrea_name, bbox_json FROM hrea_items WHERE iso3=?",
                         (iso3,)).fetchall()
        if not rows:
            raise ApiError(404, "unknown_country",
                           f"{iso3} is not an HREA country (or the catalog is not loaded yet)")
        wb = c.execute("SELECT name FROM wb_countries WHERE iso3=?", (iso3,)).fetchone()
    boxes = [json.loads(r["bbox_json"]) for r in rows]
    bbox = [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]
    return {"iso3": iso3, "name": wb["name"] if wb else rows[0]["hrea_name"].replace("_", " "),
            "hrea_name": rows[0]["hrea_name"], "bbox": bbox}


def _year(value: int | None, name: str = "year") -> int:
    if value is None or not (config.YEAR_MIN <= value <= config.YEAR_MAX):
        raise ApiError(400, "invalid_year",
                       f"{name} must be between {config.YEAR_MIN} and {config.YEAR_MAX}")
    return value


def _indicator_ok(ind: str) -> str:
    with db.session() as c:
        if not c.execute("SELECT 1 FROM indicators WHERE id=?", (ind,)).fetchone():
            raise ApiError(400, "unknown_indicator",
                           f"indicator {ind!r} is not loaded (run `python -m backend.cli indicators`)")
    return ind


def _metric_ok(m: str) -> str:
    if m not in config.METRICS:
        raise ApiError(400, "invalid_metric", f"metric must be one of {', '.join(config.METRICS)}")
    return m


def _label_headers(label: str, source: str) -> dict:
    """Bare-array endpoints also carry label and source as headers."""
    return {"X-Data-Label": label, "X-Data-Source": source.encode("ascii", "ignore").decode()}


def _latest(rows: list[dict]) -> str | None:
    return max((r["retrieved_at"] for r in rows), default=None)


# ---- health / meta ----------------------------------------------------------

@app.get("/api/health")
def get_health(refresh: bool = False):
    return health.report(force=refresh)


@app.get("/api/countries")
def get_countries():
    with db.session() as c:
        names = {r["iso3"]: r["name"] for r in c.execute("SELECT iso3,name FROM wb_countries")}
        items = c.execute("SELECT iso3,hrea_name,year,bbox_json FROM hrea_items "
                          "ORDER BY iso3, year").fetchall()
        ingested: dict[str, list[int]] = {}
        for r in c.execute("SELECT iso3,year FROM light_stats WHERE region_key='' "
                           "ORDER BY year"):
            ingested.setdefault(r["iso3"], []).append(r["year"])
        retrieved = c.execute("SELECT MAX(retrieved_at) FROM light_stats").fetchone()[0]
    by: dict[str, dict] = {}
    for r in items:
        b = json.loads(r["bbox_json"])
        d = by.setdefault(r["iso3"], {
            "iso3": r["iso3"], "name": names.get(r["iso3"], r["hrea_name"].replace("_", " ")),
            "hrea_name": r["hrea_name"], "bbox": b, "years_available": [],
            "years_ingested": ingested.get(r["iso3"], [])})
        d["years_available"].append(r["year"])
        d["bbox"] = [min(d["bbox"][0], b[0]), min(d["bbox"][1], b[1]),
                     max(d["bbox"][2], b[2]), max(d["bbox"][3], b[3])]
    out = sorted(by.values(), key=lambda d: d["name"])
    for d in out:
        d.update(label="cached", source=SOURCE_LIGHTS, retrieved_at=retrieved)
    return JSONResponse(out, headers=_label_headers("cached", SOURCE_LIGHTS))


@app.get("/api/indicators")
def get_indicators():
    with db.session() as c:
        rows = c.execute(
            "SELECT i.id,i.name,i.unit,COUNT(v.value) non_null FROM indicators i "
            "LEFT JOIN indicator_values v ON v.indicator_id=i.id GROUP BY i.id ORDER BY i.id"
        ).fetchall()
        retrieved = c.execute("SELECT MAX(retrieved_at) FROM indicator_values").fetchone()[0]
    out = [dict(r) | {"label": "cached", "source": SOURCE_WB, "retrieved_at": retrieved}
           for r in rows]
    return JSONResponse(out, headers=_label_headers("cached", SOURCE_WB))


# ---- ingest / jobs ------------------------------------------------------------

class IngestBody(BaseModel):
    iso3: list[str] | str
    years: list[int] | None = None


@app.post("/api/ingest", status_code=202)
def post_ingest(body: IngestBody, request: Request):
    _limit("ingest", request)
    known = ingest.hrea_iso3_set()
    if not known:
        raise ApiError(503, "catalog_not_loaded",
                       "HREA catalog is not loaded yet; retry shortly or run `python -m backend.cli init`")
    if body.iso3 == "all" or (isinstance(body.iso3, str) and body.iso3.lower() == "all"):
        targets = sorted(known)
    elif isinstance(body.iso3, str):
        raise ApiError(400, "invalid_iso3", 'iso3 must be a list of codes or "all"')
    else:
        targets = [_iso3(i) for i in body.iso3]
        unknown = [i for i in targets if i not in known]
        if unknown:
            raise ApiError(404, "unknown_country", f"not HREA countries: {', '.join(unknown)}")
        if not targets:
            raise ApiError(400, "invalid_iso3", "iso3 list is empty")
    years = [_year(y) for y in body.years] if body.years else None
    return {"job_id": ingest.start_ingest(sorted(set(targets)), years)}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = ingest.get_job(job_id)
    if not job:
        raise ApiError(404, "unknown_job", f"no job {job_id!r}")
    return job


@app.get("/api/jobs")
def get_jobs():
    return ingest.list_jobs()


# ---- series ---------------------------------------------------------------------

@app.get("/api/countries/{iso3}/series")
def get_series(iso3: str):
    country = _hrea_country(iso3)
    lights = ingest.fetch_light_rows(country["iso3"])
    with db.session() as c:
        ind: dict[str, list] = {}
        ret = None
        for r in c.execute("SELECT indicator_id,year,value,retrieved_at FROM indicator_values "
                           "WHERE iso3=? ORDER BY indicator_id, year", (country["iso3"],)):
            ind.setdefault(r["indicator_id"], []).append({"year": r["year"], "value": r["value"]})
            ret = max(ret or "", r["retrieved_at"])
    return {"country": country, "lights": lights, "indicators": ind,
            "label": "cached", "underlying_label": "historical",
            "source": {"lights": SOURCE_LIGHTS, "indicators": SOURCE_WB},
            "retrieved_at": {"lights": _latest(lights), "indicators": ret}}


class RegionBody(BaseModel):
    iso3: str
    bbox: list[float]
    name: str | None = None


@app.post("/api/regions/series")
def post_region(body: RegionBody, request: Request):
    _limit("regions", request)
    country = _hrea_country(body.iso3)
    b = body.bbox
    if len(b) != 4 or not all(math.isfinite(v) for v in b):
        raise ApiError(400, "invalid_bbox", "bbox must be four finite numbers [west,south,east,north]")
    w, s, e, n = b
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ApiError(400, "invalid_bbox",
                       "bbox must satisfy -180<=west<east<=180 and -90<=south<north<=90")
    if (e - w) > config.MAX_BBOX_DEG or (n - s) > config.MAX_BBOX_DEG:
        raise ApiError(400, "bbox_too_large",
                       f"bbox may be at most {config.MAX_BBOX_DEG} x {config.MAX_BBOX_DEG} degrees")
    cb = country["bbox"]
    if e < cb[0] or w > cb[2] or n < cb[1] or s > cb[3]:
        raise ApiError(400, "bbox_outside_country", f"bbox does not overlap {country['iso3']}")
    bbox = [round(v, 3) for v in b]
    try:
        rows, cached = ingest.region_series(country["iso3"], bbox, body.name)
    except Exception as ex:
        raise ApiError(502, "source_error", f"could not read the region: {redact(ex)[:300]}")
    missing = list(getattr(rows, "missing_years", []))
    # "historical" only if every year in the response was fetched fresh in this call.
    fresh = bool(getattr(rows, "fresh_all", False))
    return {"region": {"iso3": country["iso3"], "name": body.name, "bbox": bbox,
                       "region_key": ingest.region_key(bbox)},
            "lights": rows, "label": "historical" if fresh else "cached",
            "underlying_label": "historical", "source": SOURCE_LIGHTS,
            "complete": not missing, "missing_years": missing,
            "errors": list(getattr(rows, "errors", [])),
            "retrieved_at": _latest(rows),
            "note": "Background is the median of this window, not of the whole country."}


# ---- analysis -------------------------------------------------------------------

def _analysis(indicator: str | None, metric: str | None, year: int | None):
    st = db.get_settings()
    indicator = _indicator_ok(indicator or st["default_indicator"])
    metric = _metric_ok(metric or st["default_metric"])
    year = _year(year if year is not None else config.YEAR_MAX)
    return analysis.build(indicator, metric, year)


@app.get("/api/analysis")
def get_analysis(indicator: str | None = None, metric: str | None = None,
                 year: int | None = None):
    return _analysis(indicator, metric, year)


# ---- places / tiles ---------------------------------------------------------------

@app.get("/api/places")
def get_places(q: str, request: Request):
    q = q.strip()
    if not (2 <= len(q) <= 100):
        raise ApiError(400, "invalid_query", "q must be 2 to 100 characters")
    _limit("places", request)
    try:
        results, label, ret = places.search(q)
    except Exception as ex:
        raise ApiError(502, "source_error", f"place search failed: {redact(ex)[:200]}")
    out = [r | {"label": label, "source": "OpenStreetMap Nominatim", "retrieved_at": ret}
           for r in results]
    return JSONResponse(out, headers=_label_headers(label, "OpenStreetMap Nominatim"))


@app.get("/api/tiles")
def get_tiles(iso3: str, year: int):
    iso3 = _iso3(iso3)
    year = _year(year)
    with db.session() as c:
        r = c.execute("SELECT item_id FROM hrea_items WHERE iso3=? AND year=?",
                      (iso3, year)).fetchone()
    if not r:
        raise ApiError(404, "no_item", f"no HREA item for {iso3} {year}")
    return {"url_template": config.PC_TILE_TEMPLATE.format(item_id=r["item_id"]),
            "attribution": "Nighttime lights: HREA via Microsoft Planetary Computer (CC-BY-4.0)",
            "rescale": [0.9, 4], "item_id": r["item_id"], "label": "historical",
            "source": SOURCE_LIGHTS}


# ---- settings ---------------------------------------------------------------------

class SettingsBody(BaseModel):
    lit_threshold: float | None = None
    default_indicator: str | None = None
    default_metric: str | None = None
    holdout_seed: int | None = None


@app.get("/api/settings")
def get_settings():
    return db.get_settings()


@app.put("/api/settings")
def put_settings(body: SettingsBody):
    new = {k: v for k, v in body.model_dump().items() if v is not None}
    if "lit_threshold" in new and not (0.0 <= new["lit_threshold"] <= 3.0):
        raise ApiError(400, "invalid_setting", "lit_threshold must be between 0 and 3")
    if "default_indicator" in new:
        _indicator_ok(new["default_indicator"])
    if "default_metric" in new:
        _metric_ok(new["default_metric"])
    if "holdout_seed" in new and not (0 <= new["holdout_seed"] < 2 ** 31):
        raise ApiError(400, "invalid_setting", "holdout_seed must be 0..2147483647")
    old = db.get_settings()
    db.set_settings(new)
    out = db.get_settings()
    stale = 0
    if "lit_threshold" in new and new["lit_threshold"] != old["lit_threshold"]:
        with db.session() as c:
            # Rows computed with the new threshold are current again; all others are stale.
            c.execute("UPDATE light_stats SET stale=0 WHERE lit_threshold = ?",
                      (new["lit_threshold"],))
            stale = c.execute("UPDATE light_stats SET stale=1 WHERE lit_threshold != ?",
                              (new["lit_threshold"],)).rowcount
    out["stale_rows"] = stale
    if stale:
        out["message"] = (f"lit_threshold changed: {stale} stored rows were computed with the "
                          "old threshold and are marked stale. Their lit_area_km2 is out of "
                          "date; re-run ingest to recompute them (rasters are not stored).")
    return out


# ---- export -----------------------------------------------------------------------

@app.get("/api/export/lights.csv")
def export_lights():
    with db.session() as c:
        rows = c.execute(
            "SELECT l.iso3, COALESCE(w.name,l.iso3) name, l.year, l.mean_light, l.excess_light, "
            "l.lit_area_km2, l.valid_pixels, l.background, l.background_method, "
            "l.lit_threshold, l.stale, l.item_id, l.retrieved_at FROM light_stats l "
            "LEFT JOIN wb_countries w ON w.iso3=l.iso3 WHERE l.region_key='' "
            "ORDER BY l.iso3, l.year").fetchall()
    buf = io.StringIO()
    wtr = csv.writer(buf)
    cols = ["iso3", "name", "year", "mean_light", "excess_light", "lit_area_km2",
            "valid_pixels", "background", "background_method", "lit_threshold", "stale",
            "item_id", "retrieved_at", "label", "source", "underlying_label"]
    wtr.writerow(cols)
    for r in rows:
        wtr.writerow(list(r) + ["cached", "HREA via Microsoft Planetary Computer (CC-BY-4.0)",
                                "historical"])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="lights.csv"'})


@app.get("/api/export/analysis.json")
def export_analysis(indicator: str | None = None, metric: str | None = None,
                    year: int | None = None):
    data = _analysis(indicator, metric, year)
    return Response(json.dumps(data, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="analysis.json"'})

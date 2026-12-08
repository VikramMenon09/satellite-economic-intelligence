"""Planetary Computer HREA nighttime lights: STAC catalog, SAS tokens, raster reads.

Nothing is ever written to disk: rasters are read over HTTP through GDAL's
vsicurl (rasterio), by whole-raster read for ordinary countries or in row strips
for very large ones.
"""
from __future__ import annotations

import calendar
import logging
import re
import threading
import time

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.windows import Window, from_bounds

from . import config, db, logging_setup, metrics
from .countries import hrea_to_iso3
from .http import client
from .redact import redact

log = logging_setup.get("hrea")

GDAL_OPTS = dict(
    GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
    GDAL_HTTP_MAX_RETRY="3",
    GDAL_HTTP_RETRY_DELAY="2",
    GDAL_HTTP_TIMEOUT="60",
    CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
)

# Rasters above this many pixels are read in row strips (Indonesia, Mexico,
# Algeria, Argentina). Kenya (4.5 M px) is read whole.
BIG_RASTER_PIXELS = 16_000_000
STRIP_ROWS = 512
OVERVIEW_FACTOR = 4


class RasterReadError(RuntimeError):
    pass


# ---- SAS token ------------------------------------------------------------
_tok_lock = threading.Lock()
_tok: dict = {"token": None, "expires": 0.0}


def _parse_expiry(s: str | None) -> float:
    if s:
        m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)", s)
        if m:
            return float(calendar.timegm(tuple(int(g) for g in m.groups()) + (0, 0, 0)))
    return time.time() + 6 * 3600


def get_token(force: bool = False) -> str:
    with _tok_lock:
        if not force and _tok["token"] and time.time() < _tok["expires"] - 300:
            return _tok["token"]
        t0 = time.time()
        r = client().get(config.PC_TOKEN_URL)
        db.record_provenance("sas_token", config.PC_TOKEN_URL, str(r.status_code),
                             bytes_=len(r.content), elapsed_ms=int((time.time() - t0) * 1000))
        r.raise_for_status()
        data = r.json()
        _tok["token"] = data["token"]
        _tok["expires"] = _parse_expiry(data.get("msft:expiry"))
        return _tok["token"]


def sign(href: str, force: bool = False) -> str:
    return f"{href}?{get_token(force)}"


# ---- STAC catalog ---------------------------------------------------------
_ITEM_RE = re.compile(r"^HREA_(.+)_(\d{4})_v\d+$")


def list_items() -> list[dict]:
    """All HREA items (711 expected). Fails loudly on an unmapped country name."""
    items: list[dict] = []
    body: dict = {"collections": ["hrea"], "limit": 250}
    t0 = time.time()
    while True:
        r = client().post(config.PC_STAC_SEARCH, json=body)
        r.raise_for_status()
        d = r.json()
        for f in d["features"]:
            m = _ITEM_RE.match(f["id"])
            if not m:
                raise ValueError(f"unexpected HREA item id {f['id']!r}")
            name, year = m.group(1), int(m.group(2))
            href = f["assets"]["light-composite"]["href"]
            items.append({
                "item_id": f["id"], "hrea_name": name, "iso3": hrea_to_iso3(name),
                "year": year, "bbox": f["bbox"], "href": href,
            })
        nxt = [l for l in d.get("links", []) if l.get("rel") == "next"]
        if not nxt:
            break
        body = nxt[0].get("body") or body
    db.record_provenance("stac_search", config.PC_STAC_SEARCH, "200",
                         elapsed_ms=int((time.time() - t0) * 1000),
                         detail=f"{len(items)} items")
    return items


# ---- raster reads ---------------------------------------------------------

def _with_retries(href: str, fn):
    """Open the signed raster and call fn(src); refresh the token and retry on I/O errors."""
    last: Exception | None = None
    for attempt in range(3):
        try:
            url = sign(href, force=attempt > 0)
            with rasterio.Env(**GDAL_OPTS):
                with rasterio.open(url) as src:
                    return fn(src)
        except RasterioIOError as e:
            last = e
            log.warning("raster read failed (attempt %d): %s", attempt + 1,
                        redact(e)[:200])
            time.sleep(2 ** attempt)
    raise RasterReadError(f"could not read {redact(href)}: {redact(last)[:200]}")


def _read_masked(src, window: Window | None = None, out_shape=None) -> np.ma.MaskedArray:
    a = src.read(1, window=window, out_shape=out_shape, resampling=Resampling.nearest)
    return metrics.mask_invalid(a, src.nodata)


def read_country_year(href: str, lit_threshold: float) -> dict:
    """Metrics for one whole country raster."""
    t0 = time.time()

    def work(src):
        h, w = src.height, src.width
        dx, dy = abs(src.transform.a), abs(src.transform.e)
        if h * w <= BIG_RASTER_PIXELS:
            data = _read_masked(src)
            lats = metrics.lats_from_transform(src.transform, h)
            m = metrics.compute_metrics(data, lats, dx, dy, lit_threshold)
            m["background_method"] = "full_median"
            return m, h * w
        # Large raster: background = median of the factor-4 overview (an
        # approximation of the full-resolution median, chosen so memory stays
        # small); then accumulate metrics over 512-row strips at full resolution.
        ov = (-(-h // OVERVIEW_FACTOR), -(-w // OVERVIEW_FACTOR))
        bg = metrics.median_background(_read_masked(src, out_shape=ov))
        if bg is None:
            raise RasterReadError("overview has no valid pixels")
        parts = []
        for r0 in range(0, h, STRIP_ROWS):
            nr = min(STRIP_ROWS, h - r0)
            win = Window(0, r0, w, nr)
            strip = _read_masked(src, window=win)
            lats = metrics.lats_from_transform(src.transform, nr, r0)
            parts.append(metrics.partial_metrics(strip, lats, dx, dy, bg, lit_threshold))
        m = metrics.finalize(parts, bg)
        m["background_method"] = f"overview{OVERVIEW_FACTOR}_median_strips"
        return m, h * w

    (m, px) = _with_retries(href, work)
    db.record_provenance("raster_country", href, "200", pixels=px,
                         elapsed_ms=int((time.time() - t0) * 1000),
                         detail=m["background_method"])
    return m


def read_region_year(href: str, bbox: list[float], lit_threshold: float) -> dict:
    """Metrics for a bbox [w,s,e,n] window at full resolution (background = window median)."""
    t0 = time.time()

    def work(src):
        full = Window(0, 0, src.width, src.height)
        win = from_bounds(*bbox, transform=src.transform).round_offsets().round_lengths()
        try:
            win = win.intersection(full)
        except Exception:
            raise RasterReadError("bbox does not overlap the country raster")
        if win.width < 1 or win.height < 1:
            raise RasterReadError("bbox does not overlap the country raster")
        data = _read_masked(src, window=win)
        lats = metrics.lats_from_transform(src.transform, int(win.height), int(win.row_off))
        m = metrics.compute_metrics(data, lats, abs(src.transform.a), abs(src.transform.e),
                                    lit_threshold)
        m["background_method"] = "region_median"
        return m, int(win.width * win.height)

    (m, px) = _with_retries(href, work)
    db.record_provenance("raster_region", href, "200", pixels=px,
                         elapsed_ms=int((time.time() - t0) * 1000),
                         detail=f"bbox={bbox}")
    return m

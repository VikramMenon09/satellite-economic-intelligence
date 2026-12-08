"""Light metrics from a raster read. Pure numpy; no I/O.

For valid pixels v, background b (median of v for the read) and pixel area A km2:
  mean_light   = mean(v)
  excess_light = sum(max(v - b, 0) * A)        (log units * km2)
  lit_area_km2 = sum(A where v > b + lit_threshold)

Pixel area A = (dx_deg * K) * (dy_deg * K) * cos(latitude of the pixel row), where
K = km per degree on a sphere of radius 6371.0088 km.

Large rasters are read in row strips: compute the background first (from the
factor-4 overview), then call ``partial_metrics`` per strip and ``finalize``.
"""
from __future__ import annotations

import math

import numpy as np

KM_PER_DEG = 6371.0088 * math.pi / 180.0
DEFAULT_PIXEL_DEG = 0.0041666667
NODATA_BELOW = -1.0e30  # HREA nodata is about -3.4e38
_CHUNK_ROWS = 128


def mask_invalid(a, nodata=None) -> np.ma.MaskedArray:
    """Mask NaN/inf, declared nodata and the huge negative fill value."""
    a = np.ma.asarray(a)
    bad = ~np.isfinite(np.ma.getdata(a).astype("float64", copy=False)) | (np.ma.getdata(a) < NODATA_BELOW)
    if nodata is not None and np.isfinite(nodata):
        bad |= np.ma.getdata(a) == nodata
    return np.ma.masked_array(np.ma.getdata(a), mask=np.ma.getmaskarray(a) | bad)


def lats_from_transform(transform, nrows: int, row_offset: int = 0) -> np.ndarray:
    """Latitude of each row centre for an affine transform (north-up or not)."""
    rows = np.arange(row_offset, row_offset + nrows, dtype="float64") + 0.5
    return transform.f + rows * transform.e


def pixel_area_km2_per_row(lats, dx_deg: float, dy_deg: float) -> np.ndarray:
    lats = np.asarray(lats, dtype="float64")
    return (abs(dx_deg) * KM_PER_DEG) * (abs(dy_deg) * KM_PER_DEG) * np.cos(np.radians(lats))


def _resolve_geometry(lats_or_transform, nrows: int, dx_deg, dy_deg):
    if hasattr(lats_or_transform, "e") and hasattr(lats_or_transform, "f"):
        t = lats_or_transform
        return lats_from_transform(t, nrows), abs(t.a), abs(t.e)
    lats = np.asarray(lats_or_transform, dtype="float64")
    if lats.shape != (nrows,):
        raise ValueError(f"lats must have one value per row ({nrows}), got {lats.shape}")
    return lats, (DEFAULT_PIXEL_DEG if dx_deg is None else dx_deg), (
        DEFAULT_PIXEL_DEG if dy_deg is None else dy_deg)


def median_background(data) -> float | None:
    v = np.ma.asarray(data).compressed()
    return float(np.median(v)) if v.size else None


def partial_metrics(data, lats, dx_deg: float, dy_deg: float, background: float,
                    lit_threshold: float = 0.05) -> dict:
    """Additive sums for one strip, given a known background."""
    data = np.ma.asarray(data)
    nrows = data.shape[0]
    areas = pixel_area_km2_per_row(lats, dx_deg, dy_deg)
    out = {"n": 0, "sum_v": 0.0, "excess": 0.0, "lit_area": 0.0}
    for r0 in range(0, nrows, _CHUNK_ROWS):
        r1 = min(nrows, r0 + _CHUNK_ROWS)
        block = data[r0:r1]
        mask = np.ma.getmaskarray(block)
        v = np.ma.getdata(block).astype("float64")
        valid = ~mask
        out["n"] += int(valid.sum())
        out["sum_v"] += float(np.where(valid, v, 0.0).sum())
        exc = np.where(valid, np.maximum(v - background, 0.0), 0.0).sum(axis=1)
        out["excess"] += float((exc * areas[r0:r1]).sum())
        lit = (valid & (v > background + lit_threshold)).sum(axis=1)
        out["lit_area"] += float((lit * areas[r0:r1]).sum())
    return out


def finalize(partials: list[dict], background: float | None) -> dict:
    n = sum(p["n"] for p in partials)
    if n == 0 or background is None:
        return {"mean_light": None, "excess_light": 0.0, "lit_area_km2": 0.0,
                "valid_pixels": 0, "background": background}
    return {
        "mean_light": sum(p["sum_v"] for p in partials) / n,
        "excess_light": sum(p["excess"] for p in partials),
        "lit_area_km2": sum(p["lit_area"] for p in partials),
        "valid_pixels": n,
        "background": background,
    }


def compute_metrics(data, lats_or_transform, dx_deg: float | None = None,
                    dy_deg: float | None = None, lit_threshold: float = 0.05,
                    background: float | None = None) -> dict:
    """Metrics for one 2-D masked array.

    ``lats_or_transform``: an Affine-like transform (has .a .e .f) or a 1-D vector
    of row-centre latitudes (then dx_deg/dy_deg default to 0.0041666667).
    ``background`` defaults to the median of the valid pixels.
    """
    data = mask_invalid(data)
    if data.ndim != 2:
        raise ValueError("data must be 2-D")
    lats, dx, dy = _resolve_geometry(lats_or_transform, data.shape[0], dx_deg, dy_deg)
    b = median_background(data) if background is None else float(background)
    if b is None:
        return finalize([], None)
    return finalize([partial_metrics(data, lats, dx, dy, b, lit_threshold)], b)

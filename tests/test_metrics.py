"""Known-answer tests for backend/metrics.py on small synthetic masked arrays."""
import math

import numpy as np
import pytest
from rasterio import Affine

from backend import metrics

D = 0.0041666667            # pixel size in degrees, as in HREA
R_EARTH = 6371.0088         # km, the radius the module documents


def analytic_area(lat_deg, d=D):
    """Independent derivation: arc length of d degrees = R*radians(d); area = arc^2 * cos(lat)."""
    arc = R_EARTH * math.radians(d)
    return arc * arc * math.cos(math.radians(lat_deg))


A0 = analytic_area(0.0)     # ~0.214659 km2 at the equator


# ------------------------------------------------------------ pixel area ---
def test_pixel_area_at_equator_matches_analytic_value():
    a = metrics.pixel_area_km2_per_row([0.0], D, D)[0]
    # arc = 6371.0088 * 0.0041666667 * pi/180 = 0.463310 km ; area = 0.214659 km2
    assert a == pytest.approx(0.214659, abs=1e-5)
    assert a == pytest.approx(analytic_area(0.0), rel=1e-12)


def test_pixel_area_at_60_degrees_is_half_the_equator_area():
    a60 = metrics.pixel_area_km2_per_row([60.0], D, D)[0]
    a0 = metrics.pixel_area_km2_per_row([0.0], D, D)[0]
    assert a60 == pytest.approx(0.5 * a0, rel=1e-9)         # cos 60 deg = 0.5 exactly
    assert a60 == pytest.approx(0.107330, abs=1e-5)
    assert a60 == pytest.approx(analytic_area(60.0), rel=1e-12)


def test_pixel_area_is_symmetric_north_south_and_uses_abs_of_pixel_size():
    a = metrics.pixel_area_km2_per_row([-60.0, 60.0], -D, -D)
    assert a[0] == pytest.approx(a[1], rel=1e-12)
    assert a[0] > 0


def test_pixel_area_with_rectangular_pixels():
    a = metrics.pixel_area_km2_per_row([0.0], 2 * D, D)[0]
    assert a == pytest.approx(2 * A0, rel=1e-12)


def test_lats_from_transform_gives_row_centres_north_up():
    t = Affine(D, 0.0, 36.0, 0.0, -D, -1.1)      # top edge at -1.1, north-up
    lats = metrics.lats_from_transform(t, 3)
    assert lats == pytest.approx([-1.1 - 0.5 * D, -1.1 - 1.5 * D, -1.1 - 2.5 * D], abs=1e-12)
    off = metrics.lats_from_transform(t, 2, row_offset=10)
    assert off == pytest.approx([-1.1 - 10.5 * D, -1.1 - 11.5 * D], abs=1e-12)


# --------------------------------------------------------------- masking ---
def test_mask_invalid_masks_nan_inf_huge_negative_and_declared_nodata():
    a = np.array([[1.0, np.nan, np.inf], [-3.4028235e38, -9999.0, 2.0]])
    m = metrics.mask_invalid(a, nodata=-9999.0)
    assert m.mask.tolist() == [[False, True, True], [True, True, False]]
    assert m.compressed().tolist() == [1.0, 2.0]


def test_mask_invalid_keeps_an_existing_mask():
    a = np.ma.masked_array([1.0, 2.0, 3.0], mask=[False, True, False])
    m = metrics.mask_invalid(a)
    assert m.compressed().tolist() == [1.0, 3.0]


def test_mask_invalid_without_nodata_does_not_mask_ordinary_values():
    m = metrics.mask_invalid(np.array([0.0, -5.0, 7.0]))
    assert not np.ma.getmaskarray(m).any()


# --------------------------------------------------------------- metrics ---
def test_background_is_the_median_of_valid_pixels_only():
    # valid values 1,1,1,1,2,5 -> median (1+1)/2 = 1 ; masked 100 must be ignored
    a = np.ma.masked_array([[1, 1, 1], [1, 2, 5], [100, 100, 100]], dtype="float64",
                           mask=[[0, 0, 0], [0, 0, 0], [1, 1, 1]])
    assert metrics.median_background(a) == 1.0


def test_median_background_even_count_averages_middle_pair():
    assert metrics.median_background(np.ma.masked_array([1.0, 2.0, 3.0, 10.0])) == 2.5


def test_median_background_all_masked_is_none():
    a = np.ma.masked_array([1.0, 2.0], mask=[True, True])
    assert metrics.median_background(a) is None


def test_compute_metrics_known_answer_at_equator():
    # 2x3, both rows at lat 0 (area A0 each).  valid v: 1,1,1,1,2,5
    #   b = median = 1.0
    #   mean_light   = 11/6
    #   excess_light = (0+0+0+0+1+4) * A0 = 5*A0
    #   lit_area     = pixels with v > 1.05 -> {2,5} -> 2*A0
    data = np.array([[1.0, 1.0, 1.0], [1.0, 2.0, 5.0]])
    m = metrics.compute_metrics(data, [0.0, 0.0], D, D, lit_threshold=0.05)
    assert m["background"] == 1.0
    assert m["valid_pixels"] == 6
    assert m["mean_light"] == pytest.approx(11 / 6, abs=1e-12)
    assert m["excess_light"] == pytest.approx(5 * A0, rel=1e-9)
    assert m["lit_area_km2"] == pytest.approx(2 * A0, rel=1e-9)


def test_compute_metrics_weights_rows_by_cos_latitude():
    # row 0 at lat 0 (area A0): [1,1,5] ; row 1 at lat 60 (area A0/2): [1,1,2]
    # valid sorted 1,1,1,1,2,5 -> b = 1
    # excess = (0+0+4)*A0 + (0+0+1)*A0/2 = 4.5*A0 ; lit = 1*A0 + 1*A0/2 = 1.5*A0
    data = np.array([[1.0, 1.0, 5.0], [1.0, 1.0, 2.0]])
    m = metrics.compute_metrics(data, [0.0, 60.0], D, D, lit_threshold=0.05)
    assert m["excess_light"] == pytest.approx(4.5 * A0, rel=1e-9)
    assert m["lit_area_km2"] == pytest.approx(1.5 * A0, rel=1e-9)
    assert m["mean_light"] == pytest.approx(11 / 6, abs=1e-12)  # mean is NOT area weighted


def test_lit_threshold_is_strict_and_relative_to_background():
    # b = 1.0 (median of 1,1,1,1.5,2.0 -> 1.0). threshold 0.5: lit if v > 1.5
    # v=1.5 is exactly on the boundary -> NOT lit ; v=2.0 -> lit
    data = np.array([[1.0, 1.0, 1.0, 1.5, 2.0]])
    m = metrics.compute_metrics(data, [0.0], D, D, lit_threshold=0.5)
    assert m["lit_area_km2"] == pytest.approx(1 * A0, rel=1e-9)
    # excess still counts the 1.5 pixel: (0.5 + 1.0) * A0
    assert m["excess_light"] == pytest.approx(1.5 * A0, rel=1e-9)


def test_lit_threshold_zero_counts_everything_above_background():
    data = np.array([[1.0, 1.0, 1.0, 1.5, 2.0]])
    m = metrics.compute_metrics(data, [0.0], D, D, lit_threshold=0.0)
    assert m["lit_area_km2"] == pytest.approx(2 * A0, rel=1e-9)


def test_pixels_below_background_contribute_nothing_to_excess():
    # b = 2.0 ; pixels 0.5 are below -> max(v-b,0)=0, not negative
    data = np.array([[0.5, 2.0, 2.0, 2.0, 0.5, 5.0, 2.0]])
    m = metrics.compute_metrics(data, [0.0], D, D, lit_threshold=0.05)
    assert m["background"] == 2.0
    assert m["excess_light"] == pytest.approx(3.0 * A0, rel=1e-9)   # only 5.0 -> 3.0 above b


def test_nodata_pixels_are_excluded_from_mean_background_count_and_excess():
    nd = -3.4028235e38
    # valid: 1,1,3 ; invalid: nodata, NaN, inf
    data = np.array([[1.0, nd, 1.0], [np.nan, 3.0, np.inf]])
    m = metrics.compute_metrics(data, [0.0, 0.0], D, D, lit_threshold=0.05)
    assert m["valid_pixels"] == 3
    assert m["background"] == 1.0                          # median(1,1,3)
    assert m["mean_light"] == pytest.approx(5 / 3, abs=1e-12)
    assert m["excess_light"] == pytest.approx(2.0 * A0, rel=1e-9)
    assert m["lit_area_km2"] == pytest.approx(1 * A0, rel=1e-9)


def test_masked_array_mask_is_honoured_by_compute_metrics():
    a = np.ma.masked_array([[1.0, 1.0, 9.0]], mask=[[False, False, True]])
    m = metrics.compute_metrics(a, [0.0], D, D)
    assert m["valid_pixels"] == 2
    assert m["mean_light"] == pytest.approx(1.0)
    assert m["excess_light"] == 0.0


def test_all_nodata_returns_empty_result_not_a_crash():
    data = np.full((3, 3), -3.4028235e38)
    m = metrics.compute_metrics(data, [0.0, 0.0, 0.0], D, D)
    assert m["mean_light"] is None
    assert m["valid_pixels"] == 0
    assert m["excess_light"] == 0.0 and m["lit_area_km2"] == 0.0
    assert m["background"] is None


def test_explicit_background_overrides_the_median():
    data = np.array([[1.0, 2.0, 3.0]])
    m = metrics.compute_metrics(data, [0.0], D, D, lit_threshold=0.05, background=2.0)
    assert m["background"] == 2.0
    assert m["excess_light"] == pytest.approx(1.0 * A0, rel=1e-9)   # only the 3.0
    assert m["lit_area_km2"] == pytest.approx(1 * A0, rel=1e-9)


def test_uniform_raster_has_zero_excess_and_zero_lit_area():
    m = metrics.compute_metrics(np.full((4, 4), 0.97), [0.0] * 4, D, D)
    assert m["excess_light"] == 0.0 and m["lit_area_km2"] == 0.0
    assert m["mean_light"] == pytest.approx(0.97)


def test_compute_metrics_accepts_an_affine_transform_like_a_lat_vector():
    t = Affine(D, 0.0, 36.0, 0.0, -D, 10.0)
    data = np.array([[1.0, 1.0, 5.0], [1.0, 1.0, 2.0], [1.0, 2.0, 1.0]])
    by_t = metrics.compute_metrics(data, t, lit_threshold=0.05)
    lats = metrics.lats_from_transform(t, 3)
    by_lats = metrics.compute_metrics(data, lats, D, D, lit_threshold=0.05)
    for k in ("mean_light", "excess_light", "lit_area_km2", "valid_pixels", "background"):
        assert by_t[k] == pytest.approx(by_lats[k], rel=1e-12)


def test_wrong_number_of_latitudes_raises():
    with pytest.raises(ValueError):
        metrics.compute_metrics(np.ones((3, 3)), [0.0, 0.0], D, D)


def test_non_2d_input_raises():
    with pytest.raises(ValueError):
        metrics.compute_metrics(np.ones(5), [0.0] * 5, D, D)


# ------------------------------------------------------- strip-wise path ---
def _big_raster():
    rng = np.random.default_rng(2024)
    rows, cols = 700, 9      # > 5 internal 128-row chunks
    data = 0.97 + rng.random((rows, cols)) * 0.1
    bright = rng.random((rows, cols)) < 0.1
    data[bright] += rng.random(bright.sum()) * 3.0
    data[rng.random((rows, cols)) < 0.05] = -3.4028235e38
    data[rng.random((rows, cols)) < 0.02] = np.nan
    lats = np.linspace(5.0, -2.0, rows)             # crosses the equator
    return data, lats


def _naive(data, lats, thr):
    """Independent whole-array computation with plain numpy broadcasting."""
    d = np.where(np.isfinite(data) & (data > -1e30), data, np.nan)
    b = np.nanmedian(d)
    area = (R_EARTH * math.radians(D)) ** 2 * np.cos(np.radians(lats))[:, None]
    valid = ~np.isnan(d)
    return {
        "mean": np.nanmean(d), "b": b, "n": int(valid.sum()),
        "excess": np.nansum(np.maximum(d - b, 0.0) * area),
        "lit": float((area * (valid & (d > b + thr))).sum()),
    }


def test_compute_metrics_matches_naive_numpy_on_a_large_array():
    data, lats = _big_raster()
    m = metrics.compute_metrics(data, lats, D, D, lit_threshold=0.05)
    n = _naive(data, lats, 0.05)
    assert m["valid_pixels"] == n["n"]
    assert m["background"] == pytest.approx(n["b"], rel=1e-12)
    assert m["mean_light"] == pytest.approx(n["mean"], rel=1e-9)
    assert m["excess_light"] == pytest.approx(n["excess"], rel=1e-9)
    assert m["lit_area_km2"] == pytest.approx(n["lit"], rel=1e-9)


@pytest.mark.parametrize("cuts", [[0, 700], [0, 200, 257, 700], [0, 1, 129, 130, 515, 700]])
def test_strip_wise_path_equals_one_shot_path(cuts):
    data, lats = _big_raster()
    masked = metrics.mask_invalid(data)
    b = metrics.median_background(masked)
    parts = [metrics.partial_metrics(masked[r0:r1], lats[r0:r1], D, D, b, 0.05)
             for r0, r1 in zip(cuts[:-1], cuts[1:])]
    strips = metrics.finalize(parts, b)
    whole = metrics.compute_metrics(data, lats, D, D, lit_threshold=0.05)
    assert strips["valid_pixels"] == whole["valid_pixels"]
    assert strips["background"] == whole["background"]
    for k in ("mean_light", "excess_light", "lit_area_km2"):
        assert strips[k] == pytest.approx(whole[k], rel=1e-9), k


def test_finalize_with_no_valid_pixels_or_no_background_is_empty_result():
    out = metrics.finalize([{"n": 0, "sum_v": 0.0, "excess": 0.0, "lit_area": 0.0}], 1.0)
    assert out["mean_light"] is None and out["valid_pixels"] == 0
    out = metrics.finalize([], None)
    assert out["mean_light"] is None and out["background"] is None


def test_partial_metrics_sums_for_one_strip_hand_computation():
    # one strip, lat 0, b = 1.0 : values 1, 3 -> n=2, sum_v=4, excess = 2*A0, lit = 1*A0
    s = metrics.partial_metrics(np.ma.masked_array([[1.0, 3.0]]), [0.0], D, D, 1.0, 0.05)
    assert s["n"] == 2 and s["sum_v"] == pytest.approx(4.0)
    assert s["excess"] == pytest.approx(2 * A0, rel=1e-9)
    assert s["lit_area"] == pytest.approx(1 * A0, rel=1e-9)

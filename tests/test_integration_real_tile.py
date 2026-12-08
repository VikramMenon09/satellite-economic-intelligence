"""One real HREA window (Kenya 2019, Nairobi area) read through the project's own code.

Network test: talks to Microsoft Planetary Computer. The STAC item lookup uses the
project's httpx client (system Python has no CA bundle); the raster is read with the
project's token signing, retry and masking helpers. Nothing is written to disk.
"""
import numpy as np
import pytest
from rasterio.windows import Window, from_bounds

from backend import config, hrea
from backend.http import client

pytestmark = pytest.mark.network

BBOX = [36.6, -1.5, 37.1, -1.1]    # west, south, east, north  (0.5 x 0.4 degrees)
ITEM_ID = "HREA_Kenya_2019_v1"
MEASURED_MEAN = 1.798              # measured 2026-12-07 by the project owner
EXPECTED_SHAPE = (96, 120)         # 0.4/0.0041667 rows x 0.5/0.0041667 cols


@pytest.fixture(scope="module")
def href():
    r = client().get(f"{config.PC_STAC_COLLECTION}/items/{ITEM_ID}")
    r.raise_for_status()
    return r.json()["assets"]["light-composite"]["href"]


@pytest.fixture(scope="module")
def window_array(href):
    def read(src):
        full = Window(0, 0, src.width, src.height)
        win = from_bounds(*BBOX, transform=src.transform).round_offsets().round_lengths()
        win = win.intersection(full)
        return hrea._read_masked(src, window=win), src.nodata
    return hrea._with_retries(href, read)


def test_window_is_a_2d_float_array_of_about_96_by_120(window_array):
    arr, _ = window_array
    assert arr.ndim == 2
    assert np.issubdtype(arr.dtype, np.floating)
    assert abs(arr.shape[0] - EXPECTED_SHAPE[0]) <= 2
    assert abs(arr.shape[1] - EXPECTED_SHAPE[1]) <= 2


def test_window_values_are_in_the_sane_range_and_mostly_valid(window_array):
    arr, nodata = window_array
    v = arr.compressed()
    assert v.size >= 0.95 * arr.size                 # almost nothing masked inside Kenya
    assert np.isfinite(v).all()
    assert v.min() >= 0.5 and v.max() <= 10.0
    assert nodata is None or nodata < -1e30          # HREA nodata is about -3.4e38


def test_window_mean_matches_the_value_measured_on_2026_12_07(window_array):
    arr, _ = window_array
    assert float(arr.mean()) == pytest.approx(MEASURED_MEAN, abs=0.1)


def test_project_region_reader_gives_consistent_metrics(href, window_array):
    arr, _ = window_array
    m = hrea.read_region_year(href, BBOX, 0.05)      # the production code path
    assert m["background_method"] == "region_median"
    assert m["valid_pixels"] == arr.count()
    assert m["mean_light"] == pytest.approx(float(arr.mean()), rel=1e-6)
    assert m["mean_light"] == pytest.approx(MEASURED_MEAN, abs=0.1)
    assert 0.5 < m["background"] <= m["mean_light"]  # right-skewed: median below mean
    assert m["excess_light"] > 0 and m["lit_area_km2"] > 0
    # lit area cannot exceed the window area: 0.5 x 0.4 deg at ~1.3 deg S is ~2,450 km2
    assert m["lit_area_km2"] < 2600

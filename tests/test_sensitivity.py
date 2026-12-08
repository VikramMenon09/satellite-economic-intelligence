"""Leave-one-out sensitivity and the measured background-confound check (known answers)."""
import math

import pytest

from backend import analysis


def _pts(xs, ys):
    return [{"iso3": chr(65 + i) * 3, "x": x, "y": y} for i, (x, y) in enumerate(zip(xs, ys))]


def test_leave_one_out_finds_the_outlier_that_carries_the_correlation():
    # Four points with r = -1/sqrt(5); a fifth far-away point makes the full r strongly positive.
    loo = analysis._leave_one_out(_pts([0, 1, 2, 3, 10], [1, 0, 1, 0, 10]))
    assert loo["most_influential_iso3"] == "EEE"
    assert loo["r_without"] == pytest.approx(-1 / math.sqrt(5))
    assert loo["r_min"] == pytest.approx(-1 / math.sqrt(5))
    assert loo["r_max"] > 0.9
    assert loo["verdict_changes"] is True
    assert loo["verdict_without"] == "not supported"


def test_leave_one_out_is_stable_on_a_clean_line():
    xs = [1, 2, 3, 4, 5, 6, 7, 8]
    loo = analysis._leave_one_out(_pts(xs, [2 * x + 1 for x in xs]))
    assert loo["r_min"] == pytest.approx(1.0) and loo["r_max"] == pytest.approx(1.0)
    assert loo["verdict_changes"] is False


def test_leave_one_out_needs_five_points():
    assert analysis._leave_one_out(_pts([1, 2, 3, 4], [1, 2, 3, 5])) is None


def test_a_verdict_flip_is_reported_even_when_another_removal_moves_r_more():
    # Found by search: removing GGG moves r the most but keeps "not supported";
    # removing BBB moves r less and changes the verdict. The flip must be the one shown.
    pts = _pts([10, 11, 10, 9, 6, 8, 4, 10], [2, 7, 7, 4, 12, 2, 11, 1])
    out = analysis._leave_one_out(pts)
    assert out["verdict_changes"] is True
    assert out["verdict_changing_iso3"] == ["BBB"]
    assert out["most_influential_iso3"] == "BBB"
    assert out["verdict_without"] == "weak"

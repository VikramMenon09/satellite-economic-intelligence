"""Known-answer tests for backend/stats.py. Expected values are worked out by hand
(shown in comments) or with plain numpy; no scipy."""
import math

import numpy as np
import pytest

from backend import stats

# Dataset A (classic textbook example)
XA = [1, 2, 3, 4, 5]
YA = [2, 4, 5, 4, 5]
# xm = 3, ym = 4; dx = [-2,-1,0,1,2]; dy = [-2,0,1,0,1]
# Sxy = 4+0+0+0+2 = 6; Sxx = 10; Syy = 4+0+1+0+1 = 6
# r = 6 / sqrt(10*6) = 0.7745966692414834 ; slope = 6/10 = 0.6 ; intercept = 4 - 0.6*3 = 2.2
# r^2 = 0.6


# ---------------------------------------------------------------- Pearson ---
def test_pearson_known_answer():
    assert stats.pearson_r(XA, YA) == pytest.approx(6 / math.sqrt(60), abs=1e-12)


def test_pearson_perfect_negative_is_minus_one():
    assert stats.pearson_r([1, 2, 3, 4], [8, 6, 4, 2]) == pytest.approx(-1.0, abs=1e-12)


def test_pearson_is_symmetric_and_scale_invariant():
    r = stats.pearson_r(XA, YA)
    assert stats.pearson_r(YA, XA) == pytest.approx(r, abs=1e-12)
    assert stats.pearson_r([10 * v + 7 for v in XA], YA) == pytest.approx(r, abs=1e-12)


def test_pearson_constant_input_is_nan():
    assert math.isnan(stats.pearson_r([3, 3, 3, 3], [1, 2, 3, 4]))
    assert math.isnan(stats.pearson_r([1, 2, 3, 4], [5, 5, 5, 5]))


def test_pearson_single_point_is_nan():
    assert math.isnan(stats.pearson_r([1.0], [2.0]))


def test_pearson_length_mismatch_raises():
    with pytest.raises(ValueError):
        stats.pearson_r([1, 2, 3], [1, 2])


def test_pearson_nan_input_must_not_report_perfect_correlation():
    r = stats.pearson_r([1, 2, float("nan"), 4], [1, 2, 3, 4])
    assert math.isnan(r)


# ------------------------------------------------------------- Fisher CI ---
def test_fisher_ci_textbook_value():
    # r=0.5, n=28: z = atanh(0.5) = 0.549306; se = 1/sqrt(25) = 0.2
    # z -/+ 1.959964*0.2 = 0.157313 / 0.941299 ; tanh -> 0.15603 / 0.73582
    lo, hi = stats.fisher_ci(0.5, 28)
    assert lo == pytest.approx(0.15603, abs=1e-4)
    assert hi == pytest.approx(0.73582, abs=1e-4)


def test_fisher_ci_on_dataset_a():
    # r = 0.774597, n = 5: z = 0.5*ln(1.774597/0.225403) = 1.031719 ; se = 1/sqrt(2) = 0.707107
    # bounds in z: 1.031719 -/+ 1.959964*0.707107 = -0.355033 / 2.418471
    # tanh -> -0.34008 / 0.98424
    r = stats.pearson_r(XA, YA)
    lo, hi = stats.fisher_ci(r, 5)
    assert lo == pytest.approx(-0.34008, abs=1e-4)
    assert hi == pytest.approx(0.98424, abs=1e-4)


def test_fisher_ci_contains_point_estimate_and_stays_in_range():
    lo, hi = stats.fisher_ci(0.3, 50)
    assert -1 < lo < 0.3 < hi < 1


def test_fisher_ci_narrows_as_n_grows():
    w_small = np.subtract(*stats.fisher_ci(0.6, 10)[::-1])
    w_big = np.subtract(*stats.fisher_ci(0.6, 100)[::-1])
    assert w_big < w_small


@pytest.mark.parametrize("n", [0, 1, 2, 3])
def test_fisher_ci_undefined_for_n_below_4(n):
    lo, hi = stats.fisher_ci(0.5, n)
    assert math.isnan(lo) and math.isnan(hi)


def test_fisher_ci_nan_r_is_nan():
    lo, hi = stats.fisher_ci(float("nan"), 20)
    assert math.isnan(lo) and math.isnan(hi)


def test_fisher_ci_perfect_r_collapses_to_point():
    assert stats.fisher_ci(1.0, 10) == (1.0, 1.0)
    assert stats.fisher_ci(-1.0, 10) == (-1.0, -1.0)


# ------------------------------------------------------------- Spearman ---
def test_rankdata_average_ranks_for_ties():
    # sorted 10,20,20,30 -> ranks 1, (2+3)/2, (2+3)/2, 4
    assert list(stats.rankdata([10, 20, 20, 30])) == [1.0, 2.5, 2.5, 4.0]
    # input order preserved, three-way tie: ranks 2,3,4 -> 3 each
    assert list(stats.rankdata([5, 1, 5, 5])) == [3.0, 1.0, 3.0, 3.0]


def test_spearman_with_ties_known_answer():
    # x = [1,2,2,3] -> ranks [1, 2.5, 2.5, 4]; y = [1,3,2,4] -> ranks [1,3,2,4]
    # dx = [-1.5,0,0,1.5]; dy = [-1.5,0.5,-0.5,1.5]
    # Sxy = 2.25+0+0+2.25 = 4.5 ; Sxx = 4.5 ; Syy = 2.25+0.25+0.25+2.25 = 5
    # rho = 4.5 / sqrt(4.5*5) = 0.9486832980505138
    assert stats.spearman_rho([1, 2, 2, 3], [1, 3, 2, 4]) == pytest.approx(4.5 / math.sqrt(22.5),
                                                                          abs=1e-12)


def test_spearman_is_one_for_monotonic_nonlinear_while_pearson_is_not():
    x = [1, 2, 3, 4, 5]
    y = [1, 8, 27, 64, 125]  # y = x^3
    assert stats.spearman_rho(x, y) == pytest.approx(1.0, abs=1e-12)
    # Pearson: hand value 0.9431175 (not 1)
    assert stats.pearson_r(x, y) == pytest.approx(0.9431175, abs=1e-6)


def test_spearman_all_tied_is_nan():
    assert math.isnan(stats.spearman_rho([2, 2, 2, 2], [1, 2, 3, 4]))


def test_spearman_nan_input_must_be_nan():
    assert math.isnan(stats.spearman_rho([1, 2, float("nan"), 4], [1, 2, 3, 4]))


# -------------------------------------------------------------- Bootstrap ---
def _noisy_line(n=20, seed=3):
    rng = np.random.default_rng(seed)
    x = np.arange(n, dtype=float)
    y = 2.0 * x + 1.0 + rng.normal(0, 3.0, n)
    return x, y


def test_bootstrap_is_deterministic_for_a_fixed_seed():
    x, y = _noisy_line()
    a = stats.bootstrap_ci(x, y, "pearson", n_boot=500, seed=7)
    b = stats.bootstrap_ci(x, y, "pearson", n_boot=500, seed=7)
    assert a == b


def test_bootstrap_different_seed_gives_different_interval():
    x, y = _noisy_line()
    a = stats.bootstrap_ci(x, y, "pearson", n_boot=500, seed=7)
    b = stats.bootstrap_ci(x, y, "pearson", n_boot=500, seed=8)
    assert a != b


def test_bootstrap_default_seed_is_the_documented_constant():
    x, y = _noisy_line()
    assert stats.bootstrap_ci(x, y, n_boot=300) == stats.bootstrap_ci(
        x, y, n_boot=300, seed=stats.BOOT_SEED)


@pytest.mark.parametrize("stat", ["pearson", "spearman"])
def test_bootstrap_interval_contains_point_estimate_for_clean_linear_set(stat):
    x, y = _noisy_line()
    point = stats.pearson_r(x, y) if stat == "pearson" else stats.spearman_rho(x, y)
    lo, hi = stats.bootstrap_ci(x, y, stat, n_boot=1000, seed=11)
    assert lo <= point <= hi
    assert -1.0 <= lo < hi <= 1.0
    assert lo > 0.5  # clean linear data: the whole interval is strongly positive


def test_bootstrap_resamples_whole_pairs_not_x_and_y_independently():
    # y = 2x+1 EXACTLY. If (x, y) pairs (= countries) are resampled together every
    # resample has r = 1, so the percentile CI collapses to [1, 1]. If x and y were
    # resampled independently, resample correlations would scatter widely around 0.
    x = np.arange(1.0, 13.0)
    y = 2.0 * x + 1.0
    lo, hi = stats.bootstrap_ci(x, y, "pearson", n_boot=600, seed=5)
    assert lo == pytest.approx(1.0, abs=1e-9) and hi == pytest.approx(1.0, abs=1e-9)
    slo, shi = stats.bootstrap_ci(x, y, "spearman", n_boot=200, seed=5)
    assert slo == pytest.approx(1.0, abs=1e-9) and shi == pytest.approx(1.0, abs=1e-9)


def test_bootstrap_unit_is_the_row_so_duplicated_units_are_resampled_individually():
    # 6 distinct units where unit 0 is an outlier that drives the correlation.
    # Resampling units sometimes leaves it out -> the lower bound must fall well below
    # the point estimate (a "resample nothing" implementation would return lo == hi == r).
    x = [0.0, 1, 2, 3, 4, 5]
    y = [10.0, 0, 1, 0, 1, 0]
    r = stats.pearson_r(x, y)
    lo, hi = stats.bootstrap_ci(x, y, n_boot=1000, seed=1)
    assert hi - lo > 0.3
    assert lo < r - 0.3  # dropping the outlier collapses r, so the lower bound is far below


@pytest.mark.parametrize("n", [0, 1, 2, 3])
def test_bootstrap_needs_at_least_four_units(n):
    lo, hi = stats.bootstrap_ci(list(range(n)), list(range(n)))
    assert math.isnan(lo) and math.isnan(hi)


def test_bootstrap_constant_x_gives_nan():
    lo, hi = stats.bootstrap_ci([2, 2, 2, 2, 2], [1, 2, 3, 4, 5], n_boot=100)
    assert math.isnan(lo) and math.isnan(hi)


def test_bootstrap_unknown_stat_raises():
    with pytest.raises(ValueError):
        stats.bootstrap_ci([1, 2, 3, 4, 5], [1, 2, 3, 4, 5], stat="kendall")


def test_correlation_report_uses_documented_defaults_and_fields():
    # Spec: bootstrap 2000 resamples, fixed seed
    rep = stats.correlation_report(XA, YA)
    assert rep["n_boot"] == 2000
    assert rep["bootstrap_seed"] == stats.BOOT_SEED
    assert rep["n"] == 5
    assert rep["r"] == pytest.approx(6 / math.sqrt(60), abs=1e-12)
    assert rep["slope"] == pytest.approx(0.6) and rep["intercept"] == pytest.approx(2.2)
    assert rep["r2"] == pytest.approx(0.6)
    assert rep["r_ci_fisher"] == pytest.approx([-0.34008, 0.98424], abs=1e-4)
    assert rep["verdict"] == "not supported"  # Fisher CI includes 0
    for k in ("r_ci_bootstrap", "rho", "rho_ci_bootstrap"):
        assert k in rep


# ------------------------------------------------------------------- OLS ---
def test_ols_slope_intercept_r2_known_answer():
    fit = stats.ols(XA, YA)
    assert fit["slope"] == pytest.approx(0.6, abs=1e-12)
    assert fit["intercept"] == pytest.approx(2.2, abs=1e-12)
    assert fit["r2"] == pytest.approx(0.6, abs=1e-12)  # = r^2 = 6/10


def test_ols_recovers_exact_line():
    x = [0.0, 1.0, 2.0, 3.0]
    y = [-1.0 + 3.0 * v for v in x]
    fit = stats.ols(x, y)
    assert fit["slope"] == pytest.approx(3.0) and fit["intercept"] == pytest.approx(-1.0)
    assert fit["r2"] == pytest.approx(1.0)


def test_ols_matches_numpy_polyfit_on_noisy_data():
    x, y = _noisy_line(30, seed=9)
    slope, intercept = np.polyfit(x, y, 1)
    fit = stats.ols(x, y)
    assert fit["slope"] == pytest.approx(slope, rel=1e-9)
    assert fit["intercept"] == pytest.approx(intercept, rel=1e-9)


def test_ols_constant_x_is_nan():
    fit = stats.ols([2, 2, 2], [1, 2, 3])
    assert math.isnan(fit["slope"]) and math.isnan(fit["intercept"]) and math.isnan(fit["r2"])


def test_ols_constant_y_has_zero_slope_and_undefined_r2():
    fit = stats.ols([1, 2, 3], [4, 4, 4])
    assert fit["slope"] == pytest.approx(0.0) and fit["intercept"] == pytest.approx(4.0)
    assert math.isnan(fit["r2"])


def test_ols_nan_input_gives_nan_fit():
    fit = stats.ols([1, 2, float("nan"), 4], [1, 2, 3, 4])
    assert math.isnan(fit["slope"])


def test_ols_single_point_is_nan():
    assert math.isnan(stats.ols([1.0], [1.0])["slope"])


# --------------------------------------------------------------- Verdict ---
@pytest.mark.parametrize("lo,hi,n,expected", [
    (0.5, 0.9, 10, "strong"),            # boundary: >= 0.5 is strong
    (0.4999, 0.9, 10, "moderate"),
    (0.3, 0.6, 10, "moderate"),          # boundary: >= 0.3 is moderate
    (0.2999, 0.9, 10, "weak"),
    (0.01, 0.9, 10, "weak"),
    (-0.2, 0.7, 10, "not supported"),    # CI includes 0
    (0.0, 0.7, 10, "not supported"),     # touching 0 counts as including it
    (-0.7, 0.0, 10, "not supported"),
    (-0.9, -0.5, 10, "strong"),          # negative: uses the bound nearer to 0
    (-0.8, -0.3, 10, "moderate"),
    (-0.95, -0.1, 10, "weak"),
    (0.6, 0.9, 3, "insufficient data"),  # n < 4
    (float("nan"), float("nan"), 20, "insufficient data"),
    (0.6, float("nan"), 20, "insufficient data"),
])
def test_verdict_thresholds(lo, hi, n, expected):
    assert stats.verdict(lo, hi, n) == expected


def test_correlation_report_verdict_strong_on_clean_data():
    x = np.arange(30.0)
    rng = np.random.default_rng(0)
    y = x + rng.normal(0, 2.0, 30)
    rep = stats.correlation_report(x, y, n_boot=200)
    assert rep["r_ci_fisher"][0] >= 0.5
    assert rep["verdict"] == "strong"


def test_correlation_report_small_n_is_insufficient():
    rep = stats.correlation_report([1, 2, 3], [1, 2, 4], n_boot=50)
    assert rep["verdict"] == "insufficient data"
    assert math.isnan(rep["r_ci_fisher"][0])


def test_correlation_report_constant_input_is_insufficient_not_a_crash():
    rep = stats.correlation_report([1, 1, 1, 1, 1], [1, 2, 3, 4, 5], n_boot=50)
    assert math.isnan(rep["r"])
    assert rep["verdict"] == "insufficient data"


# ------------------------------------------------------------ log_growth ---
def test_log_growth_known_values_and_non_positive_become_nan():
    out = stats.log_growth([1.0, 0.0, -1.0, 2.0, 4.0], [math.e, 1.0, 1.0, -3.0, 1.0])
    assert out[0] == pytest.approx(1.0)               # ln(e/1)
    assert np.isnan(out[1])                           # v0 = 0
    assert np.isnan(out[2])                           # v0 < 0
    assert np.isnan(out[3])                           # v1 < 0
    assert out[4] == pytest.approx(-math.log(4.0))    # ln(1/4)


# --------------------------------------------------------------- Holdout ---
# Tiny example, n = 10, seed 42 -> numpy default_rng(42).permutation(10) puts rows
# [1, 8, 9] in the test set (n_train = round(0.7*10) = 7, n_test = 3).
HX = np.arange(10.0) / 10.0
HY = np.array([0.0, 0.35, 0.3, 0.7, 0.9, 0.8, 1.3, 1.2, 1.7, 1.5])
#
# Hand computation. Train rows = [0,2,3,4,5,6,7]:
#   x = [0,.2,.3,.4,.5,.6,.7]  sum 2.7, mean 0.385714
#   y = [0,.3,.7,.9,.8,1.3,1.2] sum 5.2, mean 0.742857 (= training-mean baseline)
#   Sxx = 1.39 - 2.7^2/7 = 0.348571 ; Sxy = 2.65 - 2.7*5.2/7 = 0.644286
#   slope = 1.848361 ; intercept = 0.742857 - 1.848361*0.385714 = 0.029918
# Test rows [1,8,9]: x = [.1,.8,.9], y = [.35,1.7,1.5]
#   pred = [0.214754, 1.508607, 1.693443]
#   err  = pred - y = [-0.135246, -0.191393, 0.193443]
#   SSE_model    = 0.018292 + 0.036631 + 0.037420 = 0.092343
#   SSE_baseline = (.35-.742857)^2 + (1.7-.742857)^2 + (1.5-.742857)^2
#                = 0.154327 + 0.916163 + 0.573265 = 1.643755
#   SST (around test mean 1.183333) = 0.694444 + 0.266944 + 0.100278 = 1.061667
#   r2             = 1 - 0.092343/1.061667 = 0.913021
#   r2_vs_baseline = 1 - 0.092343/1.643755 = 0.943826
# MAPE in LEVELS with log_base=None (levels are the raw numbers):
#   model:    |err|/y = [0.386417, 0.112584, 0.128962] -> median 0.128962 -> 12.896 %
#   baseline: |.742857-y|/y = [1.122449, 0.563025, 0.504762] -> median 0.563025 -> 56.303 %
# MAPE with log_base=10 (y, pred are log10 levels): ape = |10^(pred-y) - 1|
#   = [0.2676, 0.3565, 0.5612] -> median 0.3565 -> 35.65 %
def test_holdout_split_is_pinned_for_seed_42():
    ho = stats.holdout_eval(HX, HY, seed=42, log_base=None)
    assert (ho["n"], ho["n_train"], ho["n_test"]) == (10, 7, 3)
    assert ho["test_idx"] == [1, 8, 9]


def test_holdout_r2_and_r2_vs_baseline_match_hand_computation():
    ho = stats.holdout_eval(HX, HY, seed=42, log_base=None)
    assert ho["ok"] is True
    assert ho["train_slope"] == pytest.approx(1.848361, abs=1e-5)
    assert ho["train_intercept"] == pytest.approx(0.029918, abs=1e-5)
    assert ho["r2"] == pytest.approx(0.913021, abs=1e-4)
    assert ho["r2_vs_baseline"] == pytest.approx(0.943826, abs=1e-4)
    assert ho["beats_baseline"] is True
    assert ho["test_pred"] == pytest.approx([0.214754, 1.508607, 1.693443], abs=1e-5)


def test_holdout_mape_in_levels_matches_hand_computation_raw_levels():
    ho = stats.holdout_eval(HX, HY, seed=42, log_base=None)
    assert ho["mape_model"] == pytest.approx(12.896, abs=1e-2)
    assert ho["mape_baseline"] == pytest.approx(56.303, abs=1e-2)


def test_holdout_mape_back_transforms_log10_to_levels():
    ho = stats.holdout_eval(HX, HY, seed=42, log_base=10.0)
    assert ho["mape_model"] == pytest.approx(35.65, abs=1e-1)
    # baseline in levels: |10^(0.742857-y) - 1| = [1.4767, 0.1127.. ]: hand check below
    # y=.35: 10^0.392857=2.4709 -> 1.4709 ; y=1.7: 10^-0.957143=0.1104 -> 0.8896 ;
    # y=1.5: 10^-0.757143=0.1749 -> 0.8251 ; median = 0.8896 -> 88.96 %
    assert ho["mape_baseline"] == pytest.approx(88.96, abs=1e-1)
    # R^2 values are in the (log) space given, so they do not depend on log_base
    assert ho["r2"] == pytest.approx(0.913021, abs=1e-4)


def test_holdout_matches_independent_numpy_recomputation_on_random_data():
    rng = np.random.default_rng(123)
    x = rng.normal(0, 1, 40)
    y = 0.8 * x + rng.normal(0, 0.5, 40)
    ho = stats.holdout_eval(x, y, seed=5, log_base=None)
    te = np.array(ho["test_idx"])
    tr = np.setdiff1d(np.arange(40), te)
    slope, intercept = np.polyfit(x[tr], y[tr], 1)   # plain numpy, independent of stats.ols
    pred = intercept + slope * x[te]
    sse = ((y[te] - pred) ** 2).sum()
    assert ho["r2"] == pytest.approx(1 - sse / ((y[te] - y[te].mean()) ** 2).sum(), abs=1e-9)
    assert ho["r2_vs_baseline"] == pytest.approx(1 - sse / ((y[te] - y[tr].mean()) ** 2).sum(),
                                                 abs=1e-9)


def test_holdout_split_sizes_follow_70_30():
    ho = stats.holdout_eval(np.arange(20.0), np.arange(20.0) * 2 + 1, seed=1, log_base=None)
    assert (ho["n_train"], ho["n_test"]) == (14, 6)
    assert len(ho["test_idx"]) == 6


def test_holdout_is_reproducible_for_a_seed_and_varies_across_seeds():
    x = np.arange(30.0)
    y = x * 0.5 + (x % 3)
    a = stats.holdout_eval(x, y, seed=99, log_base=None)
    b = stats.holdout_eval(x, y, seed=99, log_base=None)
    assert a == b
    splits = {tuple(stats.holdout_eval(x, y, seed=s, log_base=None)["test_idx"])
              for s in range(8)}
    assert len(splits) > 1


def test_holdout_train_and_test_are_disjoint_and_cover_all_rows():
    x = np.arange(25.0)
    y = x ** 1.5
    ho = stats.holdout_eval(x, y, seed=3, log_base=None)
    te = ho["test_idx"]
    assert len(te) == len(set(te)) == ho["n_test"]
    assert all(0 <= i < 25 for i in te)
    tr = [i for i in range(25) if i not in set(te)]
    assert len(tr) == ho["n_train"]
    # the reported training fit is exactly the OLS on the complement of the test rows,
    # i.e. no test row leaked into training and no non-test row was dropped
    fit = stats.ols(x[tr], y[tr])
    assert ho["train_slope"] == pytest.approx(fit["slope"], rel=1e-12)
    assert ho["train_intercept"] == pytest.approx(fit["intercept"], rel=1e-12)


def test_holdout_baseline_is_the_training_mean_not_the_overall_or_test_mean():
    # Training mean differs strongly from the overall mean and from the test mean.
    x = np.arange(10.0)
    y = 1.0 + np.array([0, 0, 0, 0, 0, 0, 0, 10, 10, 10], dtype=float)
    ho = stats.holdout_eval(x, y, seed=2, log_base=None)
    te = np.array(ho["test_idx"])
    tr = np.setdiff1d(np.arange(10), te)
    base_pred = y[tr].mean()
    assert base_pred != pytest.approx(y.mean()) and base_pred != pytest.approx(y[te].mean())
    sse_b = ((y[te] - base_pred) ** 2).sum()
    slope, intercept = np.polyfit(x[tr], y[tr], 1)
    sse_m = ((y[te] - (intercept + slope * x[te])) ** 2).sum()
    assert ho["r2_vs_baseline"] == pytest.approx(1 - sse_m / sse_b, abs=1e-9)
    assert ho["mape_baseline"] == pytest.approx(
        np.median(np.abs(base_pred - y[te]) / y[te]) * 100.0, abs=1e-9)


def test_holdout_perfect_linear_data_gives_r2_one_and_zero_model_error():
    x = np.log10(np.array([1.0, 2, 4, 8, 16, 32, 64, 128, 256, 512]))
    y = 1.0 + 2.0 * x
    ho = stats.holdout_eval(x, y, seed=42, log_base=10.0)
    assert ho["r2"] == pytest.approx(1.0, abs=1e-9)
    assert ho["r2_vs_baseline"] == pytest.approx(1.0, abs=1e-9)
    assert ho["mape_model"] == pytest.approx(0.0, abs=1e-6)
    assert ho["mape_baseline"] > 10.0
    assert ho["beats_baseline"] is True


@pytest.mark.parametrize("n", [0, 1, 2, 3, 4, 5])
def test_holdout_refuses_too_few_rows(n):
    # n_train = round(0.7n), need n_train >= 3 and n_test >= 2 -> first valid n is 6
    ho = stats.holdout_eval(list(range(n)), [float(i) for i in range(n)], seed=1)
    assert ho["ok"] is False
    assert ho["r2"] is None and ho["mape_model"] is None
    assert "too few" in ho["reason"]


def test_holdout_minimum_workable_size_is_six():
    ho = stats.holdout_eval(list(range(6)), [i * 2.0 + 1 for i in range(6)], seed=1,
                            log_base=None)
    assert ho["ok"] is True
    assert (ho["n_train"], ho["n_test"]) == (4, 2)


def test_holdout_constant_x_reports_not_ok():
    ho = stats.holdout_eval([1.0] * 10, list(range(10)), seed=1)
    assert ho["ok"] is False
    assert "no variance" in ho["reason"]

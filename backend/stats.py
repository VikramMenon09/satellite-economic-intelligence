"""Statistics with numpy only (no scipy). Pure functions on plain lists/arrays.

Verdict rule (applied to the Fisher-z 95% CI of Pearson r):
  n < 4 or CI undefined      -> "insufficient data"
  CI includes 0              -> "not supported"
  min(|lo|, |hi|) >= 0.5     -> "strong"
  min(|lo|, |hi|) >= 0.3     -> "moderate"
  otherwise                  -> "weak"
"""
from __future__ import annotations

import math

import numpy as np

Z95 = 1.959963984540054
BOOT_SEED = 20260101


def _xy(x, y) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(x, dtype="float64")
    y = np.asarray(y, dtype="float64")
    if x.shape != y.shape or x.ndim != 1:
        raise ValueError("x and y must be 1-D and the same length")
    return x, y


def _all_finite(x, y) -> bool:
    return bool(np.isfinite(x).all() and np.isfinite(y).all())


def pearson_r(x, y) -> float:
    x, y = _xy(x, y)
    # A NaN must never turn into a number: min(1.0, nan) is 1.0 in Python.
    if x.size < 2 or not _all_finite(x, y):
        return math.nan
    xc, yc = x - x.mean(), y - y.mean()
    den = math.sqrt(float((xc ** 2).sum()) * float((yc ** 2).sum()))
    if den == 0.0:
        return math.nan
    return float(max(-1.0, min(1.0, (xc * yc).sum() / den)))


def fisher_ci(r: float, n: int, z: float = Z95) -> tuple[float, float]:
    """95% CI for Pearson r via Fisher z, se = 1/sqrt(n-3)."""
    if n < 4 or not math.isfinite(r):
        return (math.nan, math.nan)
    if abs(r) >= 1.0:
        return (r, r)
    zr = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3)
    return (math.tanh(zr - z * se), math.tanh(zr + z * se))


def rankdata(a) -> np.ndarray:
    """Average ranks (1-based), ties share the mean rank."""
    a = np.asarray(a, dtype="float64")
    order = np.argsort(a, kind="mergesort")
    ranks = np.empty(a.size, dtype="float64")
    sa = a[order]
    i = 0
    n = a.size
    while i < n:
        j = i
        while j + 1 < n and sa[j + 1] == sa[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return ranks


def spearman_rho(x, y) -> float:
    x, y = _xy(x, y)
    if x.size < 2 or not _all_finite(x, y):
        return math.nan
    return pearson_r(rankdata(x), rankdata(y))


def bootstrap_ci(x, y, stat: str = "pearson", n_boot: int = 2000, seed: int = BOOT_SEED,
                 conf: float = 0.95) -> tuple[float, float]:
    """Percentile bootstrap CI, resampling whole (x, y) pairs (= countries)."""
    x, y = _xy(x, y)
    n = x.size
    if n < 4:
        return (math.nan, math.nan)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    if stat == "pearson":
        xs, ys = x[idx], y[idx]
        xc = xs - xs.mean(axis=1, keepdims=True)
        yc = ys - ys.mean(axis=1, keepdims=True)
        den = np.sqrt((xc ** 2).sum(axis=1) * (yc ** 2).sum(axis=1))
        with np.errstate(invalid="ignore", divide="ignore"):
            vals = np.where(den > 0, (xc * yc).sum(axis=1) / den, np.nan)
    elif stat == "spearman":
        vals = np.array([spearman_rho(x[i], y[i]) for i in idx])
    else:
        raise ValueError("stat must be 'pearson' or 'spearman'")
    vals = vals[np.isfinite(vals)]
    if vals.size < n_boot * 0.5:
        return (math.nan, math.nan)
    a = (1.0 - conf) / 2.0
    lo, hi = np.quantile(vals, [a, 1.0 - a])
    return (float(lo), float(hi))


def ols(x, y) -> dict:
    """Simple least squares y = intercept + slope * x."""
    x, y = _xy(x, y)
    if x.size < 2 or float(((x - x.mean()) ** 2).sum()) == 0.0:
        return {"slope": math.nan, "intercept": math.nan, "r2": math.nan}
    xm, ym = x.mean(), y.mean()
    slope = float(((x - xm) * (y - ym)).sum() / ((x - xm) ** 2).sum())
    intercept = float(ym - slope * xm)
    sst = float(((y - ym) ** 2).sum())
    sse = float(((y - (intercept + slope * x)) ** 2).sum())
    r2 = 1.0 - sse / sst if sst > 0 else math.nan
    return {"slope": slope, "intercept": intercept, "r2": r2}


def verdict(lo: float, hi: float, n: int) -> str:
    if n < 4 or not (math.isfinite(lo) and math.isfinite(hi)):
        return "insufficient data"
    if lo <= 0.0 <= hi:
        return "not supported"
    m = min(abs(lo), abs(hi))
    if m >= 0.5:
        return "strong"
    if m >= 0.3:
        return "moderate"
    return "weak"


def correlation_report(x, y, n_boot: int = 2000, seed: int = BOOT_SEED) -> dict:
    """Pearson r (Fisher CI + bootstrap CI), Spearman rho (+ bootstrap CI), OLS, verdict."""
    x, y = _xy(x, y)
    n = int(x.size)
    r = pearson_r(x, y)
    flo, fhi = fisher_ci(r, n)
    blo, bhi = bootstrap_ci(x, y, "pearson", n_boot, seed)
    rho = spearman_rho(x, y)
    slo, shi = bootstrap_ci(x, y, "spearman", n_boot, seed)
    fit = ols(x, y)
    return {
        "n": n,
        "r": r,
        "r_ci_fisher": [flo, fhi],
        "r_ci_bootstrap": [blo, bhi],
        "rho": rho,
        "rho_ci_bootstrap": [slo, shi],
        "slope": fit["slope"],
        "intercept": fit["intercept"],
        "r2": fit["r2"],
        "n_boot": n_boot,
        "bootstrap_seed": seed,
        "verdict": verdict(flo, fhi, n),
    }


def log_growth(v0, v1) -> np.ndarray:
    """ln(v1/v0) element-wise; NaN where either value is not > 0."""
    v0 = np.asarray(v0, dtype="float64")
    v1 = np.asarray(v1, dtype="float64")
    ok = (v0 > 0) & (v1 > 0)
    out = np.full(v0.shape, np.nan)
    out[ok] = np.log(v1[ok] / v0[ok])
    return out


def holdout_eval(x, y, seed: int = 42, train_frac: float = 0.7, log_base: float | None = 10.0
                 ) -> dict:
    """Fit y ~ x by OLS on a seeded train_frac of the rows (countries), score on the rest.

    x and y are already logged (log_base says which log; None = they are raw levels).
    Reports on the held-out rows:
      r2                : 1 - SSE/SST around the held-out mean (in the x/y space given)
      r2_vs_baseline    : 1 - SSE_model/SSE_baseline, baseline = training-mean prediction
      mape_model/baseline: median absolute percentage error in LEVELS (back-transformed)
    """
    x, y = _xy(x, y)
    n = int(x.size)
    n_train = int(round(train_frac * n))
    n_test = n - n_train
    base = {"n": n, "n_train": n_train, "n_test": n_test, "seed": seed, "train_frac": train_frac}
    if n_train < 3 or n_test < 2:
        return {**base, "ok": False, "reason": "too few countries for a 70/30 split",
                "r2": None, "r2_vs_baseline": None, "mape_model": None, "mape_baseline": None,
                "beats_baseline": None, "test_idx": [], "test_pred": []}
    perm = np.random.default_rng(seed).permutation(n)
    tr, te = np.sort(perm[:n_train]), np.sort(perm[n_train:])
    fit = ols(x[tr], y[tr])
    if not math.isfinite(fit["slope"]):
        return {**base, "ok": False, "reason": "training x has no variance",
                "r2": None, "r2_vs_baseline": None, "mape_model": None, "mape_baseline": None,
                "beats_baseline": None, "test_idx": [], "test_pred": []}
    pred = fit["intercept"] + fit["slope"] * x[te]
    ybase = float(y[tr].mean())
    sse_m = float(((y[te] - pred) ** 2).sum())
    sse_b = float(((y[te] - ybase) ** 2).sum())
    sst = float(((y[te] - y[te].mean()) ** 2).sum())
    inv = (lambda a: np.power(log_base, a)) if log_base else (lambda a: np.asarray(a))
    true_l, pred_l, base_l = inv(y[te]), inv(pred), inv(np.full(te.size, ybase))
    with np.errstate(divide="ignore", invalid="ignore"):
        mape_m = float(np.median(np.abs(pred_l - true_l) / np.abs(true_l)) * 100.0)
        mape_b = float(np.median(np.abs(base_l - true_l) / np.abs(true_l)) * 100.0)
    return {
        **base, "ok": True, "reason": None,
        "train_slope": fit["slope"], "train_intercept": fit["intercept"],
        "r2": (1.0 - sse_m / sst) if sst > 0 else math.nan,
        "r2_vs_baseline": (1.0 - sse_m / sse_b) if sse_b > 0 else math.nan,
        "mape_model": mape_m, "mape_baseline": mape_b,
        "beats_baseline": bool(sse_m < sse_b),
        "test_idx": [int(i) for i in te],
        "test_pred": [float(p) for p in pred],
    }

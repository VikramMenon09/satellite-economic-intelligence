"""Assemble the /api/analysis payload from SQLite using backend.stats."""
from __future__ import annotations

import math

import numpy as np

from . import config, db, stats

GROWTH_START, GROWTH_END = 2013, 2019


def clean(o):
    """Make a structure JSON-safe: NaN/inf -> None, numpy -> python."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def _load(indicator: str, metric: str):
    with db.session() as c:
        names = {r["iso3"]: r["name"] for r in c.execute("SELECT iso3,name FROM wb_countries")}
        light: dict[tuple[str, int], float | None] = {}
        bg: dict[tuple[str, int], float | None] = {}
        stale = 0
        retrieved = []
        for r in c.execute(f"SELECT iso3,year,{metric} v,background,stale,retrieved_at "
                           "FROM light_stats WHERE region_key=''"):
            light[(r["iso3"], r["year"])] = r["v"]
            bg[(r["iso3"], r["year"])] = r["background"]
            stale += r["stale"]
            retrieved.append(r["retrieved_at"])
        ind = {(r["iso3"], r["year"]): r["value"] for r in c.execute(
            "SELECT iso3,year,value FROM indicator_values WHERE indicator_id=?", (indicator,))}
        ind_retrieved = c.execute("SELECT MAX(retrieved_at) FROM indicator_values "
                                  "WHERE indicator_id=?", (indicator,)).fetchone()[0]
    return names, light, ind, stale, (max(retrieved) if retrieved else None), ind_retrieved, bg


def _leave_one_out(points: list[dict]) -> dict | None:
    """Pearson r recomputed with each country removed: how much one point drives the result."""
    n = len(points)
    if n < 5:
        return None
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    full = stats.pearson_r(xs, ys)
    rs = []
    for i in range(n):
        r = stats.pearson_r(xs[:i] + xs[i + 1:], ys[:i] + ys[i + 1:])
        if math.isfinite(r):
            rs.append((r, points[i]["iso3"]))
    if not rs or not math.isfinite(full):
        return None
    v_full = stats.verdict(*stats.fisher_ci(full, n), n)
    # Verdict for every single removal, not only the one that moves r the most: a removal
    # that moves r less can still push the CI across a verdict boundary.
    flips = []
    for r, iso3 in rs:
        lo_i, hi_i = stats.fisher_ci(r, n - 1)
        v_i = stats.verdict(lo_i, hi_i, n - 1)
        if v_i != v_full:
            flips.append((r, iso3, v_i))
    # Report the worst case: the removal that changes the verdict (largest move in r among
    # those), or, when none does, the removal that moves r the most.
    pool = [(r, iso3) for r, iso3, _ in flips] or rs
    r_wo, iso = max(pool, key=lambda t: abs(t[0] - full))
    lo, hi = stats.fisher_ci(r_wo, n - 1)
    v_wo = stats.verdict(lo, hi, n - 1)
    return {"r_min": min(r for r, _ in rs), "r_max": max(r for r, _ in rs),
            "most_influential_iso3": iso, "r_without": r_wo, "r_ci_fisher_without": [lo, hi],
            "verdict_without": v_wo, "verdict_changes": bool(flips),
            "verdict_changing_iso3": sorted(i for _, i, _ in flips)}


def build(indicator: str, metric: str, year: int, seed: int | None = None) -> dict:
    settings = db.get_settings()
    seed = settings["holdout_seed"] if seed is None else seed
    names, light, ind, n_stale, light_ret, ind_ret, bg = _load(indicator, metric)
    ingested = sorted({k[0] for k in light})

    # ---- cross-section --------------------------------------------------
    pts, excluded = [], []
    for iso3 in ingested:
        mv, iv = light.get((iso3, year)), ind.get((iso3, year))
        if mv is None:
            excluded.append({"iso3": iso3, "name": names.get(iso3, iso3),
                             "reason": f"no light data ingested for {year}"})
        elif iv is None:
            excluded.append({"iso3": iso3, "name": names.get(iso3, iso3),
                             "reason": f"missing indicator value for {year}"})
        elif mv <= 0 or iv <= 0:
            excluded.append({"iso3": iso3, "name": names.get(iso3, iso3),
                             "reason": "metric or indicator is zero or negative (cannot take log)"})
        else:
            pts.append({"iso3": iso3, "name": names.get(iso3, iso3),
                        "x": math.log10(mv), "y": math.log10(iv), "year": year,
                        "metric_value": mv, "indicator_value": iv})
    xs = [p["x"] for p in pts]
    ys = [p["y"] for p in pts]
    cross = {"n": len(pts), "years_used": [year], "indicator": indicator, "metric": metric,
             "transform": "log10 of metric vs log10 of indicator, across countries"}
    if len(pts) >= 2:
        cross |= stats.correlation_report(xs, ys, seed=stats.BOOT_SEED)
    else:
        cross |= {"verdict": "insufficient data"}
    cross["leave_one_out"] = _leave_one_out(pts)

    # ---- within-country growth -----------------------------------------
    gpts = []
    for iso3 in ingested:
        m0, m1 = light.get((iso3, GROWTH_START)), light.get((iso3, GROWTH_END))
        i0, i1 = ind.get((iso3, GROWTH_START)), ind.get((iso3, GROWTH_END))
        if None in (m0, m1, i0, i1) or min(m0, m1, i0, i1) <= 0:
            if iso3 not in {e["iso3"] for e in excluded}:
                excluded.append({"iso3": iso3, "name": names.get(iso3, iso3),
                                 "reason": f"growth {GROWTH_START}-{GROWTH_END}: missing or "
                                           "non-positive metric/indicator value"})
            continue
        b0, b1 = bg.get((iso3, GROWTH_START)), bg.get((iso3, GROWTH_END))
        gpts.append({"iso3": iso3, "name": names.get(iso3, iso3),
                     "x": math.log(m1 / m0), "y": math.log(i1 / i0),
                     "year_start": GROWTH_START, "year_end": GROWTH_END,
                     "background_start": b0, "background_end": b1,
                     "background_shift": None if None in (b0, b1) else b1 - b0})
    within = {"n": len(gpts), "years_used": [GROWTH_START, GROWTH_END], "indicator": indicator,
              "metric": metric,
              "transform": f"ln(value {GROWTH_END} / value {GROWTH_START}) for metric and "
                           "indicator, one point per country"}
    if len(gpts) >= 2:
        within |= stats.correlation_report([p["x"] for p in gpts], [p["y"] for p in gpts],
                                           seed=stats.BOOT_SEED)
    else:
        within |= {"verdict": "insufficient data"}

    within["leave_one_out"] = _leave_one_out(gpts)

    # Background level shifts between years. mean_light moves one for one with it, and
    # lit_area_km2 moves when the shift is comparable to the lit threshold. Rather than
    # assume, measure it: correlate each country's background shift with its metric growth
    # (and with its indicator growth). A clear correlation means the growth test is partly
    # measuring the background, whatever the metric.
    sp = [p for p in gpts if p["background_shift"] is not None]
    shifts = [abs(p["background_shift"]) for p in sp]
    med_shift = float(np.median(shifts)) if shifts else None
    shift_r = shift_ci = shift_r_ind = None
    if len(sp) >= 4:
        sv = [p["background_shift"] for p in sp]
        r_s = stats.pearson_r(sv, [p["x"] for p in sp])
        if math.isfinite(r_s):
            shift_r = r_s
            shift_ci = list(stats.fisher_ci(r_s, len(sp)))
        r_i = stats.pearson_r(sv, [p["y"] for p in sp])
        shift_r_ind = r_i if math.isfinite(r_i) else None
    by_threshold = bool(metric in ("mean_light", "lit_area_km2") and med_shift is not None
                        and med_shift > settings["lit_threshold"])
    by_measure = bool(shift_ci and all(math.isfinite(v) for v in shift_ci)
                      and not (shift_ci[0] <= 0.0 <= shift_ci[1]))
    confounded = by_threshold or by_measure
    within["median_abs_background_shift"] = med_shift
    within["background_shift_r"] = shift_r
    within["background_shift_r_ci_fisher"] = shift_ci
    within["background_shift_r_indicator"] = shift_r_ind
    within["background_confounded"] = confounded
    reasons = []
    if by_measure:
        reasons.append(f"across {len(sp)} countries the background shift correlates with "
                       f"growth in {metric} (r = {shift_r:.2f}, 95% CI [{shift_ci[0]:.2f}, "
                       f"{shift_ci[1]:.2f}])")
    if by_threshold:
        reasons.append(f"the median absolute shift {med_shift:.3f} is larger than the lit "
                       f"threshold {settings['lit_threshold']}")
    within["caveat"] = (
        f"The growth result for {metric} is confounded by year-to-year background shifts: "
        + "; ".join(reasons) + ". Part of this result measures the image background, not "
        "the lights." + ("" if metric == "excess_light" else
                         " excess_light is the more robust metric.")
        if confounded else None)

    # ---- held-out ---------------------------------------------------------
    if len(pts) >= 2:
        ho = stats.holdout_eval(xs, ys, seed=seed, log_base=10.0)
        test_iso = [pts[i]["iso3"] for i in ho.pop("test_idx")]
        ho["test_iso3"] = test_iso
        ho["test_pred_log10"] = ho.pop("test_pred")
    else:
        ho = {"ok": False, "reason": "fewer than 2 countries", "n": len(pts)}
    ho |= {"years_used": [year], "indicator": indicator, "metric": metric,
           "model": "OLS log10(indicator) ~ log10(metric); baseline = training-mean log10(indicator)"}

    notes = [
        "Nighttime-light values come from the HREA light composite (Planetary Computer). Its "
        "exact radiometric transform is not documented in the catalog; values are on a "
        "log-like scale, so metrics are relative measures, not radiance.",
        "Background b is the median of valid pixels in each raster read. For very large "
        "countries read in strips it is the median of the factor-4 overview "
        "(see background_method on each stored row).",
        "excess_light = sum of max(v - b, 0) times pixel area (cos-latitude corrected); "
        f"lit_area_km2 counts pixels above b + {settings['lit_threshold']}.",
        "Correlation is not causation. Cross-country correlation mixes country size and "
        "income level; the within-country growth test is the stricter check.",
        f"Growth uses {GROWTH_START} to {GROWTH_END} because 2012 is a partial year of "
        "VIIRS coverage (inference, not checked against HREA documentation).",
        "Verdict rule on the Fisher 95% CI of Pearson r: CI includes 0 = not supported; "
        "lower bound of |r| >= 0.5 strong, >= 0.3 moderate, otherwise weak; n < 4 = "
        "insufficient data. Bootstrap CIs resample countries (2000 resamples, fixed seed).",
        f"Held-out split is a seeded ({seed}) 70/30 split of countries; with few countries "
        "the test set is tiny and the score is noisy.",
    ]
    if confounded and metric == "excess_light":
        notes.append("excess_light subtracts the per-year background, but here it still "
                     "tracks the background shift (see the warning below). It also includes "
                     "above-median noise that grows in proportion to area, so large "
                     "countries get more excess_light from noise alone.")
    else:
        notes.append("excess_light is designed to be the least affected by background "
                     "shifts, but it still includes above-median noise that grows in "
                     "proportion to area, so large countries get more excess_light from "
                     "noise alone.")
    if confounded:
        notes.append("Warning: " + within["caveat"])
    for name, blk in (("cross-section", cross), ("within-country growth", within)):
        loo = blk.get("leave_one_out")
        if not loo:
            continue
        head = (f"Leave-one-out, {name}: removing one country at a time moves r between "
                f"{loo['r_min']:.2f} and {loo['r_max']:.2f}; ")
        if loo["verdict_changes"]:
            others = [i for i in loo["verdict_changing_iso3"]
                      if i != loo["most_influential_iso3"]]
            notes.append(head + f"removing {loo['most_influential_iso3']} alone changes the "
                         f"verdict to {loo['verdict_without']} (r = {loo['r_without']:.2f})"
                         + (f"; so does removing any one of {', '.join(others)}" if others
                            else "") + ".")
        else:
            notes.append(head + f"the most influential is {loo['most_influential_iso3']} "
                         f"(r = {loo['r_without']:.2f} without it); no single removal "
                         "changes the verdict.")
    if len(pts) < 20:
        notes.append(f"Only {len(pts)} countries in the cross-section: ingest more countries "
                     "for a stronger test.")
    if n_stale:
        notes.append(f"{n_stale} stored light rows are stale (lit_threshold changed since they "
                     "were computed); re-ingest to refresh lit_area_km2.")
    with db.session() as c:
        not_ingested = c.execute("SELECT COUNT(DISTINCT iso3) FROM hrea_items").fetchone()[0] \
            - len(ingested)
    notes.append(f"{not_ingested} HREA countries have no ingested light data and are not "
                 "listed as excluded.")

    return clean({
        "cross_section": cross, "within": within, "holdout": ho,
        "points": pts, "growth_points": gpts, "excluded": excluded,
        "method_notes": notes,
        "params": {"indicator": indicator, "metric": metric, "year": year,
                   "holdout_seed": seed},
        "label": "cached", "underlying_label": "historical",
        "source": "HREA nighttime lights via Microsoft Planetary Computer "
                  "(CC-BY-4.0); World Bank WDI",
        "retrieved_at": {"light": light_ret, "indicator": ind_ret},
    })

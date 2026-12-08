// Reads the /api/analysis blocks (real field names) and turns them into plain-language statements.
// Failures are stated, not softened.
import { num, ci as fmtCi, METRICS } from './util.js';

const fin = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined);
const pair = (v) => (Array.isArray(v) && v.length === 2 && v.every((x) => typeof x === 'number') ? v : undefined);

// cross_section / within: n, years_used, r, r_ci_fisher, r_ci_bootstrap, rho, rho_ci_bootstrap, slope, intercept, r2, n_boot, bootstrap_seed, verdict
export function readBlock(b) {
  if (!b) return null;
  return {
    n: b.n, years: b.years_used, transform: b.transform,
    r: fin(b.r), ci: pair(b.r_ci_fisher), boot: pair(b.r_ci_bootstrap),
    rho: fin(b.rho), rhoBoot: pair(b.rho_ci_bootstrap),
    slope: fin(b.slope), intercept: fin(b.intercept), r2: fin(b.r2),
    nBoot: b.n_boot, bootSeed: b.bootstrap_seed, verdict: b.verdict,
    medShift: fin(b.median_abs_background_shift), confounded: b.background_confounded === true, caveat: b.caveat || null,
    shiftR: fin(b.background_shift_r), shiftRCi: pair(b.background_shift_r_ci_fisher), shiftRInd: fin(b.background_shift_r_indicator),
    loo: b.leave_one_out ? { rMin: fin(b.leave_one_out.r_min), rMax: fin(b.leave_one_out.r_max), iso: b.leave_one_out.most_influential_iso3, rWithout: fin(b.leave_one_out.r_without), ciWithout: pair(b.leave_one_out.r_ci_fisher_without), verdictWithout: b.leave_one_out.verdict_without, changes: b.leave_one_out.verdict_changes === true } : null,
  };
}
// holdout: ok, reason, n, n_train, n_test, seed, r2, r2_vs_baseline, mape_model, mape_baseline, beats_baseline, test_iso3, test_pred_log10, model
export function readHoldout(b) {
  if (!b) return null;
  return {
    ok: b.ok === true, reason: b.reason, n: b.n, nTrain: b.n_train, nTest: b.n_test, seed: b.seed, frac: b.train_frac,
    r2: fin(b.r2), vsBaseline: fin(b.r2_vs_baseline), mape: fin(b.mape_model), mapeBase: fin(b.mape_baseline),
    beats: b.beats_baseline, testIso: b.test_iso3 || [], testPred: b.test_pred_log10 || [], model: b.model,
  };
}
export const hasCorr = (r) => !!r && r.r !== undefined;
export const holdoutOk = (r) => !!r && r.ok && r.vsBaseline !== undefined && r.mape !== undefined;

const WORD = { strong: 'strongly', moderate: 'moderately', weak: 'only weakly', 'not supported': 'not demonstrably' };
export function crossSentence(cs, metric, indName, year) {
  const m = METRICS[metric]?.name.toLowerCase() || metric;
  if (!hasCorr(cs)) return cs?.verdict === 'insufficient data' ? `Too few countries have both ${m} and ${indName} in ${year} to test a correlation.` : 'The cross-section test returned no correlation.';
  const base = `Across ${cs.n} countries in ${year}, ${m} and ${indName} are ${WORD[cs.verdict] || cs.verdict} correlated (r = ${num(cs.r)}, 95% CI ${fmtCi(cs.ci)}).`;
  return cs.verdict === 'not supported' ? `${base} The interval includes 0, so a relationship is not supported.` : base;
}
export function withinSentence(w, metric, indName) {
  const m = METRICS[metric]?.name.toLowerCase() || metric;
  if (!hasCorr(w)) return `The within-country growth test returned no correlation (${w?.verdict || 'no verdict'}).`;
  const yrs = Array.isArray(w.years) && w.years.length === 2 ? `${w.years[0]} to ${w.years[1]}` : '2013 to 2019';
  const head = `Within countries, growth in ${m} from ${yrs} against growth in ${indName} (n = ${w.n}): r = ${num(w.r)}, 95% CI ${fmtCi(w.ci)}.`;
  if (w.verdict === 'not supported') return `${head} This fails: countries that got brighter did not reliably grow faster.`;
  if (w.verdict === 'weak') return `${head} This is weak: the cross-country pattern does not carry over to change over time.`;
  return `${head} This holds up (${w.verdict}).`;
}
export function holdoutSentence(ho) {
  if (!ho) return 'No held-out result was returned.';
  if (!ho.ok) return `The held-out test did not run${ho.reason ? `: ${ho.reason}` : ''}.`;
  const err = `Median error is ${num(ho.mape, 0)}% for the line against ${num(ho.mapeBase, 0)}% for the baseline.`;
  return ho.beats
    ? `On ${ho.nTest} held-out countries the fitted line beats guessing the training mean (error reduced by ${num(ho.vsBaseline * 100, 0)}% of the baseline's squared error). ${err}`
    : `Failure: on ${ho.nTest} held-out countries the fitted line does not beat guessing the training mean. ${err}`;
}
export function tagClass(v) { return v === 'strong' ? '' : v === 'moderate' ? 'mid' : v === 'not supported' ? 'bad' : 'warn'; }

// Leave-one-out helpers. loo is null when the API had fewer than 5 countries: show nothing.
export function looLine(b, nameOf = (x) => x) {
  const l = b?.loo;
  if (!l || l.rMin === undefined) return null;
  return `Leave-one-out: r ranges ${num(l.rMin)} to ${num(l.rMax)}; most influential country ${nameOf(l.iso)} (r = ${num(l.rWithout)} without it).`;
}
export function fragileText(b, nameOf = (x) => x) {
  const l = b?.loo;
  if (!l || !l.changes) return null;
  return `Fragile: the verdict becomes ${l.verdictWithout} if ${nameOf(l.iso)} is removed.`;
}

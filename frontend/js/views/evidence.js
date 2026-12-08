import { api } from '../api.js';
import { h, load, dataChip, term, num, big, int, when, download, ci as fmtCi, field, select, METRICS, emptyState } from '../util.js';
import { scatter, allPositive } from '../charts.js';
import { readBlock, readHoldout, crossSentence, withinSentence, holdoutSentence, holdoutOk, hasCorr, tagClass, looLine, fragileText } from '../stats.js';

const YEARS = [2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019];

export async function mount(root) {
  let alive = true;
  const charts = [];
  const result = h('div', { id: 'ev-result' });
  const ctl = h('div', { class: 'row' });
  root.append(h('div', { class: 'page' },
    h('header', {},
      h('h1', { text: 'Evidence' }),
      h('p', { class: 'lede' }, 'Three tests, in increasing order of difficulty: do brighter countries have bigger economies, does a country that brightens also grow, and can a line fitted on some countries predict others. The verdict below says plainly where each one fails.')),
    ctl, result));

  const state = { indicator: null, metric: null, year: 2019, inds: [] };

  async function run() {
    charts.splice(0).forEach((c) => c.destroy());
    const q = { indicator: state.indicator, metric: state.metric, year: state.year };
    await load(result, () => api.analysis(q), (a, el) => renderResult(a, el, q), { what: 'Running the analysis (bootstrap of 2000 resamples)', empty: (a) => !a || !a.points?.length, emptyBody: ['No analysis yet', 'The analysis needs ingested light rows and indicator values for several countries. Ingest more countries on the Data page.', h('a', { href: '#/data', text: 'Go to Data' })] });
  }

  function renderResult(a, el, q) {
    const ind = state.inds.find((i) => i.id === q.indicator);
    const indName = ind?.name || q.indicator;
    const m = METRICS[q.metric];
    const cs = readBlock(a.cross_section), w = readBlock(a.within), ho = readHoldout(a.holdout);
    const lab = () => dataChip(a);
    const names = new Map([...(a.points || []), ...(a.growth_points || [])].map((p) => [p.iso3, p.name]));
    const nameOf = (iso) => (names.get(iso) ? `${names.get(iso)} (${iso})` : iso);
    const heldSet = new Set(holdoutOk(ho) ? ho.testIso : []);

    // Verdict
    el.append(h('section', { class: 'sec', 'aria-labelledby': 'ev-v' },
      h('div', { class: 'sec-head' }, h('h2', { id: 'ev-v', text: 'Verdict, in plain words' }), lab()),
      h('ul', { class: 'verdict-list' },
        h('li', { text: crossSentence(cs, q.metric, indName, q.year) }),
        fragileText(cs, nameOf) ? h('li', { class: 'caution' }, h('strong', { text: 'Cross-section: ' }), fragileText(cs, nameOf)) : null,
        h('li', { text: withinSentence(w, q.metric, indName) }),
        fragileText(w, nameOf) ? h('li', { class: 'caution' }, h('strong', { text: 'Within-country: ' }), fragileText(w, nameOf)) : null,
        w?.caveat ? h('li', { class: 'caution' }, h('strong', { text: 'Caution: ' }), w.caveat) : null,
        h('li', { text: holdoutSentence(ho) })),
      h('p', { class: 'msg' }, 'Light values are on a ', term('log_scale'), '. Correlation is not causation, and countries differ in how much of their economy shows up at night (agriculture and services barely do).')));

    // Cross-section
    const csPts = (a.points || []).map((p) => ({ x: +p.metric_value, y: +p.indicator_value, name: p.name, iso3: p.iso3,
      tip: [`${m.name}: ${big(p.metric_value)} (log10 ${num(p.x, 3)})`, `${indName}: ${big(p.indicator_value)} (log10 ${num(p.y, 3)})`] }));
    el.append(section('ev-cs', [term('cross', 'Cross-section'), ' test'], lab, [
      stats(cs),
      looBlock(cs, nameOf),
      scatterBlock(csPts, {
        xlabel: `${m.name} (${m.unit}), log axis`, ylabel: `${indName}, log axis`, log: true, hold: heldSet,
        line: cs && cs.slope !== undefined ? { slope: cs.slope, intercept: cs.intercept, logSpace: true } : null,
        note: `One point per country, ${q.year}, labelled by ISO3 code. Both axes are logarithmic and the points are raw values; the API fits log10(indicator) = ${num(cs?.slope, 2)} × log10(light) + ${num(cs?.intercept, 2)} (dashed).${heldSet.size ? ' Ringed countries are held out of the prediction test below.' : ''}`,
        slopeNote: cs?.slope !== undefined ? `A 1% brighter country is on average ${num(cs.slope, 2)}% larger on ${indName} (elasticity from the fit; a description of the sample, not a causal effect).` : '' }),
    ]));

    // Within
    const wy = Array.isArray(w?.years) && w.years.length === 2 ? w.years : [2013, 2019];
    const pct = (v) => `${v >= 0 ? '+' : ''}${num((Math.exp(v) - 1) * 100, 1)}%`;
    const gPts = (a.growth_points || []).map((p) => ({ x: +p.x, y: +p.y, name: p.name, iso3: p.iso3,
      shift: p.background_shift,
      tip: [`Light: ln ratio ${num(p.x, 3)} (${pct(p.x)})`, `${indName}: ln ratio ${num(p.y, 3)} (${pct(p.y)})`, `Background shift: ${p.background_shift == null ? 'n/a' : (p.background_shift >= 0 ? '+' : '') + num(p.background_shift, 3)} log units`] }));
    el.append(section('ev-w', [term('within', 'Within-country growth'), ' test'], lab, [
      stats(w),
      w?.caveat ? h('div', { class: 'caveat', role: 'note' }, h('p', { class: 'caveat-title', text: 'Caution: background shift' }), h('p', { text: w.caveat })) : null,
      looBlock(w, nameOf),
      scatterBlock(gPts, {
        xlabel: `ln growth ratio of ${m.name.toLowerCase()}, ${wy[0]} to ${wy[1]}`, ylabel: `ln growth ratio of ${indName}`, log: false, zero: true,
        line: w && w.slope !== undefined ? { slope: w.slope, intercept: w.intercept, logSpace: false } : null, shiftCol: true,
        note: `One point per country. Each axis is ln(${wy[1]} value / ${wy[0]} value), so 0.1 is about +10.5% growth and 0 is no change. Dashed line: the API's least-squares fit (slope ${num(w?.slope, 2)}). This is the hard test; a weak result here means brightening does not reliably signal growing.` }),
    ]));

    // Held-out
    el.append(section('ev-h', [term('held_out', 'Held-out'), ' prediction'], lab, [
      holdoutOk(ho) ? heldBlock(ho, a, indName) : h('div', {}, emptyState('The held-out test did not run', ho?.reason || 'The API returned no held-out result for these settings.')),
    ]));

    // Excluded
    const ex = a.excluded || [];
    el.append(section('ev-x', ['Excluded countries'], lab, [
      ex.length ? h('ul', { class: 'list' }, ex.map((e) => h('li', {}, h('span', { class: 'k', text: `${e.name || e.iso3} (${e.iso3})` }), h('span', { class: 'msg', text: e.reason || 'excluded' }))))
        : emptyState('No exclusions', 'Every country with data was used.'),
    ], ex.length ? `${ex.length} excluded` : ''));

    // Method notes
    el.append(h('section', { class: 'sec', 'aria-labelledby': 'ev-m' }, h('h2', { id: 'ev-m', text: 'Method' }),
      a.method_notes?.length ? h('ul', { class: 'verdict-list' }, a.method_notes.map((n) => h('li', { text: n }))) : h('p', { class: 'msg', text: 'The API returned no method notes.' }),
      a.source ? h('p', { class: 'msg', text: `Source: ${a.source}. Retrieved: lights ${when(a.retrieved_at?.light)}, indicator ${when(a.retrieved_at?.indicator)}.` }) : null,
      h('div', { class: 'row' }, h('button', { type: 'button', class: 'btn ghost', text: 'Download this analysis (JSON)', onclick: async (e) => {
        const b = e.currentTarget; b.disabled = true;
        try { const { blob, filename } = await api.exportFile('analysis', q); download(blob, filename); }
        catch (err) { b.after(h('span', { class: 'msg bad', role: 'alert', text: ' ' + err.message })); }
        b.disabled = false;
      } }))));
  }

  function heldBlock(ho, a, indName) {
    const byIso = new Map((a.points || []).map((p) => [p.iso3, p]));
    const rows = ho.testIso.map((iso, i) => {
      const p = byIso.get(iso); const pred = 10 ** ho.testPred[i];
      return { iso, name: p?.name || iso, actual: p?.indicator_value, pred, err: p ? (Math.abs(pred - p.indicator_value) / p.indicator_value) * 100 : undefined };
    });
    return h('div', {},
      h('dl', { class: 'readout' },
        h('div', {}, h('dt', {}, term('vs_baseline')), h('dd', {}, num(ho.vsBaseline), h('small', { text: ho.beats ? 'line beats baseline' : 'line does not beat baseline' }))),
        h('div', {}, h('dt', {}, term('r2')), h('dd', {}, num(ho.r2), h('small', { text: 'log10 units, held-out only' }))),
        h('div', {}, h('dt', { text: 'Train / test' }), h('dd', {}, `${ho.nTrain} / ${ho.nTest}`, h('small', { text: `countries, seed ${ho.seed}` })))),
      h('div', { class: 'tablewrap' }, h('table', {},
        h('caption', { class: 'sr', text: 'Held-out median percentage error: fitted line against baseline' }),
        h('thead', {}, h('tr', {}, h('th', { text: 'Model' }), h('th', { class: 'n' }, term('mape')))),
        h('tbody', {}, h('tr', {}, h('td', { text: 'Fitted line (OLS on log10 values)' }), h('td', { class: 'n', text: `${num(ho.mape, 1)}%` })),
          h('tr', {}, h('td', {}, term('baseline', 'Baseline'), ' (training-set mean)'), h('td', { class: 'n', text: `${num(ho.mapeBase, 1)}%` }))))),
      h('div', { class: 'tablewrap' }, h('table', {},
        h('caption', { class: 'sr', text: `The held-out countries: actual against predicted ${indName}` }),
        h('thead', {}, h('tr', {}, h('th', { text: 'Held-out country' }), h('th', { class: 'n', text: 'Actual' }), h('th', { class: 'n', text: 'Predicted' }), h('th', { class: 'n', text: 'Error' }))),
        h('tbody', {}, rows.map((r) => h('tr', {}, h('td', { text: `${r.name} (${r.iso})` }), h('td', { class: 'n', text: r.actual === undefined ? '—' : big(r.actual) }), h('td', { class: 'n', text: big(r.pred) }), h('td', { class: 'n', text: r.err === undefined ? '—' : `${num(r.err, 0)}%` })))))),
      h('p', { class: 'msg' }, `Actual and predicted are ${indName}. Fitted on ${ho.nTrain} countries (a seeded ${Math.round((ho.frac ?? 0.7) * 100)}% split), scored on ${ho.nTest} others. Percentage errors are on real levels (log10 predictions converted back); R² and the baseline comparison are in log10 units. With ${ho.nTest} held-out countries, treat all of these as rough. Change the seed in Settings.`));
  }

  function looBlock(b, nameOf) {
    const line = looLine(b, nameOf), warn = fragileText(b, nameOf);
    if (!line) return null;
    return h('div', { class: 'loo' }, warn ? h('p', { class: 'fragile', role: 'note' }, h('span', { class: 'tag warn', text: 'Fragile' }), ' ', warn.replace(/^Fragile: /, '')) : null, h('p', { class: 'msg', text: line }));
  }

  function section(id, title, lab, kids, sub) {
    return h('section', { class: 'sec', 'aria-labelledby': id }, h('div', { class: 'sec-head' }, h('h2', { id }, title), lab(), sub ? h('span', { class: 'sub', text: sub }) : null), kids);
  }
  function stats(b) {
    if (!hasCorr(b)) return emptyState(b?.verdict === 'insufficient data' ? 'Insufficient data' : 'No correlation returned', `n = ${b?.n ?? 0} countries. This test needs at least 4 with both values.`);
    return h('dl', { class: 'readout' },
      h('div', {}, h('dt', { text: 'Verdict' }), h('dd', {}, h('span', { class: `tag ${tagClass(b.verdict)}`, text: b.verdict || '—' }))),
      h('div', {}, h('dt', {}, term('pearson')), h('dd', {}, num(b.r))),
      h('div', {}, h('dt', {}, '95% ', term('ci'), ' (Fisher)'), h('dd', {}, fmtCi(b.ci))),
      b.boot && h('div', {}, h('dt', {}, term('bootstrap')), h('dd', {}, fmtCi(b.boot), b.nBoot ? h('small', { text: `${int(b.nBoot)} resamples, seed ${b.bootSeed}` }) : null)),
      b.rho !== undefined && h('div', {}, h('dt', {}, term('spearman')), h('dd', {}, num(b.rho), b.rhoBoot ? h('small', { text: `bootstrap CI ${fmtCi(b.rhoBoot)}` }) : null)),
      b.r2 !== undefined && h('div', {}, h('dt', { text: 'R² of the fit' }), h('dd', {}, num(b.r2), h('small', { text: 'in-sample' }))),
      b.medShift !== undefined && h('div', {}, h('dt', { text: 'Median background shift' }), h('dd', {}, num(b.medShift, 3), h('small', { text: b.confounded ? 'confounded' : 'log units, not confounded' }))),
      b.shiftR !== undefined && h('div', {}, h('dt', { text: 'Background shift vs light growth' }), h('dd', {}, `r = ${num(b.shiftR)}`, h('small', { text: `95% CI ${fmtCi(b.shiftRCi)}. A clear correlation means part of this growth result is the image background, not the lights.` }))),
      h('div', {}, h('dt', { text: 'Countries (n)' }), h('dd', {}, int(b.n), Array.isArray(b.years) && h('small', { text: b.years.length > 1 ? b.years.join(' to ') : String(b.years[0]) }))));
  }
  function scatterBlock(pts, { xlabel, ylabel, log, zero, note, slopeNote, line, hold, shiftCol }) {
    pts = pts.filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y));
    if (pts.length < 3) return emptyState('Too few points to plot', `Only ${pts.length} countries have both values. Ingest more countries or pick another indicator or year.`);
    const useLog = log && allPositive(pts);
    const holder = h('div', { class: 'chart' });
    queueMicrotask(() => { if (alive) charts.push(scatter(holder, { points: pts, logX: useLog, logY: useLog, xlabel, ylabel, line: line && { ...line, logSpace: line.logSpace && useLog }, zeroLines: zero, hold })); });
    return h('div', {}, h('p', { class: 'msg', text: note }), slopeNote ? h('p', { class: 'msg', text: slopeNote }) : null, holder,
      h('details', {}, h('summary', { text: `Show all ${pts.length} points as a table` }),
        h('div', { class: 'tablewrap' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', { text: 'Country' }), h('th', { class: 'n', text: 'Light' }), h('th', { class: 'n', text: 'Indicator' }), shiftCol ? h('th', { class: 'n' }, 'Background shift ', h('span', { class: 'msg', text: '(log units)' })) : null)),
          h('tbody', {}, [...pts].sort((a, b) => (a.name || '').localeCompare(b.name || '')).map((p) => h('tr', {}, h('td', { text: `${p.name || p.iso3} (${p.iso3})` }), h('td', { class: 'n', text: useLog ? big(p.x) : num(p.x, 3) }), h('td', { class: 'n', text: useLog ? big(p.y) : num(p.y, 3) }), shiftCol ? h('td', { class: 'n', text: p.shift == null ? '—' : `${p.shift >= 0 ? '+' : ''}${num(p.shift, 3)}` }) : null)))))));
  }

  // Controls
  await load(ctl, async () => {
    const [s, inds] = await Promise.all([api.settings(), api.indicators()]);
    return { s, inds };
  }, ({ s, inds }, el) => {
    state.inds = inds; state.indicator = s.default_indicator || inds[0]?.id; state.metric = METRICS[s.default_metric] ? s.default_metric : 'excess_light';
    const mk = (key, v) => { state[key] = key === 'year' ? +v : v; run(); };
    el.className = 'row';
    el.append(
      field('Indicator', select(inds.map((i) => [i.id, i.name]), state.indicator, { onchange: (e) => mk('indicator', e.target.value) })),
      field('Light metric', select(Object.entries(METRICS).map(([k, v]) => [k, v.name]), state.metric, { onchange: (e) => mk('metric', e.target.value) })),
      field('Year (cross-section)', select(YEARS.map((y) => [y, y]), state.year, { onchange: (e) => mk('year', e.target.value) })));
    run();
  }, { what: 'Loading controls', empty: (d) => !d.inds.length, emptyBody: ['No indicators loaded', 'The indicator list is empty; the backend loads it on first start.'] });

  return { unmount() { alive = false; charts.splice(0).forEach((c) => c.destroy()); } };
}

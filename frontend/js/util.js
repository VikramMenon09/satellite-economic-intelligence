// DOM helpers, formatting, data-label chips, glossary tooltips, loading/empty/error states.
import { ApiError, API_BASE, resetDown, MOCK } from './api.js';

export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else if (k === 'value') el.value = v;
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  const add = (c) => {
    if (c === null || c === undefined || c === false) return;
    if (Array.isArray(c)) c.forEach(add);
    else el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  };
  kids.forEach(add);
  return el;
}

// ---------- formatting ----------
export function num(v, d = 2) {
  if (v === null || v === undefined || Number.isNaN(+v)) return '—';
  return (+v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
}
export function big(v, d = 2) {
  if (v === null || v === undefined || Number.isNaN(+v)) return '—';
  const a = Math.abs(v);
  for (const [s, p] of [['T', 1e12], ['B', 1e9], ['M', 1e6], ['K', 1e4]]) if (a >= p) return (v / p).toFixed(d) + s;
  return a >= 100 ? Math.round(v).toLocaleString('en-US') : num(v, d);
}
export function int(v) { return v === null || v === undefined ? '—' : Math.round(+v).toLocaleString('en-US'); }
export function ci(arr, d = 2) { return Array.isArray(arr) && arr.length === 2 ? `[${num(arr[0], d)}, ${num(arr[1], d)}]` : '—'; }
export function when(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(+d) ? String(iso) : d.toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
}
export function pick(o, keys) {
  if (!o) return undefined;
  for (const k of keys) {
    const v = k.split('.').reduce((a, p) => (a === undefined || a === null ? undefined : a[p]), o);
    if (v !== undefined && v !== null) return v;
  }
  return undefined;
}
export const METRICS = {
  excess_light: { name: 'Excess light', unit: 'log units × km²', term: 'excess_light' },
  lit_area_km2: { name: 'Lit area', unit: 'km²', term: 'lit_area' },
  mean_light: { name: 'Mean light', unit: 'log units', term: 'mean_light' },
};

// ---------- data labels ----------
const LABEL_HELP = {
  historical: 'Historical: a fixed past record (annual data, 2012 to 2019) fetched from the source.',
  cached: 'Cached: served from this app\'s local database; the retrieval time is recorded.',
  synthetic: 'Synthetic: generated test data from mock mode. It is not measured and means nothing.',
  estimated: 'Estimated: derived or modelled, not directly observed.',
  live: 'Live: fetched just now from the source.',
  delayed: 'Delayed: a lagged feed.',
  unavailable: 'Unavailable: the source could not provide this.',
};
// One label chip. When the payload also names the underlying record ("historical"), show "cached · historical".
export function chip(label, underlying) {
  let l = label || 'unavailable';
  if (MOCK && l !== 'unavailable') l = 'synthetic';
  const u = underlying && underlying !== l ? underlying : '';
  const help = LABEL_HELP[l] || l;
  return h('span', { class: `lbl lbl-${l}`, title: u ? `${help} Underlying record: ${LABEL_HELP[u] || u}` : help, text: u ? `${l} · ${u}` : l });
}
// Chip for an API payload ({label, underlying_label}); mock mode is always synthetic.
export function dataChip(payload, fallback = 'cached') {
  const p = payload && !Array.isArray(payload) ? payload : {};
  return chip(p.label || fallback, p.underlying_label);
}

// ---------- glossary tooltips ----------
export const GLOSSARY = {
  excess_light: ['excess light', 'Background-subtracted light: the sum over pixels of (pixel value minus background, floored at zero) times pixel area. Units: log-scale light units times km².'],
  lit_area: ['lit area', 'Area in km² of pixels brighter than the background plus the lit threshold (default 0.05 log units, set in Settings).'],
  mean_light: ['mean light', 'Average pixel value over the region. It includes the dark background, so it moves little.'],
  background: ['background', 'The median pixel value of the raster read, treated as "unlit" (about 0.97 for Kenya 2019).'],
  held_out: ['held-out', 'Countries not used to fit the line. The line is fitted on a seeded 70% of countries and scored on the other 30%, so the score is not flattered by the fit.'],
  ci: ['CI', '95% confidence interval: the range the true value plausibly lies in. If it includes 0, the data cannot distinguish the correlation from no relationship. The headline interval uses the Fisher z transform; the bootstrap interval is a second opinion.'],
  pearson: ['Pearson r', 'Linear correlation, from -1 to 1. Cross-section: of log10(light) against log10(indicator). Within-country: of the two ln growth ratios.'],
  spearman: ['Spearman rho', 'Rank correlation: do countries with more light also rank higher on the indicator? Less sensitive to outliers than Pearson.'],
  bootstrap: ['bootstrap CI', 'Interval from 2000 resamples of whole countries (not rows) with a fixed seed.'],
  r2: ['held-out R²', 'Computed on the held-out countries only, in log10 units: 1 minus the line\'s squared error divided by the spread of the held-out values around their own mean. 1 is perfect; 0 or below means no better than knowing that mean. With 4 or so countries it is very noisy.'],
  vs_baseline: ['vs baseline', '1 minus (the line\'s squared error divided by the baseline\'s squared error), in log10 units on the held-out countries. Above 0 the line beats the baseline; 1 would be a perfect fit; below 0 it is worse than the baseline.'],
  mape: ['median % error', 'Median across held-out countries of |predicted - actual| / actual, computed on the real levels (the log10 predictions are converted back). Lower is better.'],
  baseline: ['baseline', 'A model that always predicts the mean of log10(indicator) over the training countries, ignoring light. The fitted line has to beat it to count as useful.'],
  log_scale: ['log-like scale', 'HREA light values are on a log-like scale, but the source does not document the exact transform. Differences between values are not directly proportional to radiance.'],
  indexed: ['indexed to 100', 'Each series is divided by its first available year and multiplied by 100, so growth of light and of the indicator can be compared on one chart.'],
  within: ['within-country growth', 'For each country, ln(2019 value / 2013 value) of the light metric against the same for the indicator (0.1 is about 10.5% growth). It tests whether a country that brightens also grows, which is harder than comparing countries.'],
  cross: ['cross-section', 'One year, one point per country: log10 of the light metric against log10 of the indicator.'],
  hrea: ['HREA', 'High Resolution Electricity Access: annual nighttime light composites, 2012 to 2019, from the Planetary Computer.'],
  threshold: ['lit threshold', 'How far above the background a pixel must be to count as lit.'],
};
export function term(key, text) {
  const g = GLOSSARY[key];
  if (!g) return document.createTextNode(text || key);
  return h('button', { type: 'button', class: 'term', 'data-term': key }, text || g[0]);
}
let tipEl, tipFor;
export function initTips() {
  tipEl = h('div', { id: 'tip', role: 'tooltip', hidden: true });
  document.body.append(tipEl);
  const show = (t) => {
    const g = GLOSSARY[t.dataset.term];
    if (!g) return;
    tipEl.textContent = g[1];
    tipEl.hidden = false;
    tipFor = t;
    t.setAttribute('aria-describedby', 'tip');
    const r = t.getBoundingClientRect();
    const w = tipEl.offsetWidth, hh = tipEl.offsetHeight;
    let left = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), innerWidth - w - 8);
    let top = r.top - hh - 8;
    if (top < 8) top = r.bottom + 8;
    tipEl.style.left = left + 'px';
    tipEl.style.top = top + 'px';
  };
  const hide = () => { tipEl.hidden = true; if (tipFor) tipFor.removeAttribute('aria-describedby'); tipFor = null; };
  const target = (e) => e.target.closest?.('.term');
  document.addEventListener('mouseover', (e) => { const t = target(e); if (t) show(t); });
  document.addEventListener('mouseout', (e) => { if (target(e)) hide(); });
  document.addEventListener('focusin', (e) => { const t = target(e); if (t) show(t); });
  document.addEventListener('focusout', (e) => { if (target(e)) hide(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') hide(); });
  document.addEventListener('click', (e) => { const t = target(e); if (t) show(t); });
}

// ---------- panel states ----------
export function loadingState(msg = 'Loading') {
  return h('div', { class: 'state state-loading', role: 'status' }, h('span', { class: 'bar', 'aria-hidden': 'true' }), h('p', { text: msg + '…' }));
}
export function emptyState(title, body, action) {
  return h('div', { class: 'state state-empty' }, h('p', { class: 'state-title', text: title }), body && h('p', { class: 'state-body', text: body }), action);
}
export function errorState(err, retry) {
  let title = 'Something went wrong';
  let body = err?.message || String(err);
  if (err instanceof ApiError) {
    if (err.kind === 'network') { title = 'The API is not answering'; body = `Nothing replied at ${API_BASE}. Start the backend with ./run.sh, then retry. ${err.message}`; }
    else if (err.status >= 500 || /source|upstream|planetary|world_bank/i.test(err.code)) { title = 'A data source failed'; body = `${err.message}${err.code ? ` (${err.code})` : ''}. The source may be down or rate limiting; retry in a moment.`; }
    else if (err.status === 404) { title = 'Not found'; }
    else if (err.status === 429) { title = 'Slow down'; body = `${err.message} The API rate-limits this action.`; }
    else if (err.status === 422 || err.status === 400) { title = 'The API rejected that input'; body = `${err.message}${err.code ? ` (${err.code})` : ''}`; }
    else title = err.kind === 'parse' ? 'Unreadable response' : 'Request failed';
  }
  return h('div', { class: 'state state-error', role: 'alert' },
    h('p', { class: 'state-title', text: title }), h('p', { class: 'state-body', text: body }),
    retry && h('button', { type: 'button', class: 'btn', onclick: () => { resetDown(); retry(); } }, 'Retry'));
}
// Fill `el` with loading, then the rendered data, an empty state, or an error. Ignores stale responses.
export async function load(el, fn, render, { empty, what = 'Loading', emptyBody } = {}) {
  const token = (el._tok = (el._tok || 0) + 1);
  el.replaceChildren(loadingState(what));
  el.setAttribute('aria-busy', 'true');
  try {
    const data = await fn();
    if (el._tok !== token) return undefined;
    el.removeAttribute('aria-busy');
    if (empty && empty(data)) { const [t, b, a] = Array.isArray(emptyBody) ? emptyBody : [emptyBody || 'No data yet', '', null]; el.replaceChildren(emptyState(t, b, a)); return data; }
    el.replaceChildren();
    await render(data, el);
    return data;
  } catch (e) {
    if (el._tok !== token) return undefined;
    el.removeAttribute('aria-busy');
    if (!(e instanceof ApiError)) console.error(e);
    el.replaceChildren(errorState(e, () => load(el, fn, render, { empty, what, emptyBody })));
    return undefined;
  }
}

export function download(blob, filename) {
  const a = h('a', { href: URL.createObjectURL(blob), download: filename });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

// Plain OLS on arrays of numbers.
export function ols(xs, ys) {
  const n = xs.length;
  if (n < 2) return null;
  const mx = xs.reduce((a, b) => a + b, 0) / n, my = ys.reduce((a, b) => a + b, 0) / n;
  let sxx = 0, sxy = 0;
  for (let i = 0; i < n; i++) { sxx += (xs[i] - mx) ** 2; sxy += (xs[i] - mx) * (ys[i] - my); }
  if (sxx === 0) return null;
  const slope = sxy / sxx;
  return { slope, intercept: my - slope * mx };
}

export function field(label, control, help) {
  const id = control.id || (control.id = 'f' + Math.random().toString(36).slice(2, 8));
  return h('div', { class: 'field' }, h('label', { for: id }, label), control, help && h('p', { class: 'help', text: help }));
}
export function select(options, value, attrs = {}) {
  const s = h('select', attrs, options.map(([v, t]) => h('option', { value: v, selected: String(v) === String(value) }, t)));
  if (value !== undefined) s.value = value;
  return s;
}

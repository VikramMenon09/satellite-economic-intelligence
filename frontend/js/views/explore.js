import { api, labelOf, ApiError } from '../api.js';
import { h, load, chip, dataChip, term, num, big, int, field, select, METRICS, errorState, emptyState, loadingState } from '../util.js';
import { dualAxis, theme } from '../charts.js';
import { jobBar } from './jobbar.js';

const YEARS = [2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019];
const MAX_SPAN = 5;

export async function mount(root) {
  const T = theme();
  const RAMP = ['#8fc9bb', T.seq[3], T.seq[4], T.seq[5], T.seq[6]]; // lit places: mid green to #054a3d
  const S = { countries: [], iso3: null, year: 2019, series: null, region: null, indicators: [], settings: {}, metric: 'excess_light', indicator: null, opacity: 0.85, chart: null, tileLayer: null, rect: null, drawing: false };
  let alive = true, tileTimer = null, pollTimer = null;

  // ----- skeleton -----
  const listBox = h('div', { id: 'ex-list' });
  const searchIn = h('input', { type: 'search', id: 'ex-search', placeholder: 'Filter 89 countries', autocomplete: 'off', 'aria-controls': 'ex-select' });
  const yearOut = h('output', { for: 'ex-year', id: 'ex-year-out', text: String(S.year) });
  const yearIn = h('input', { type: 'range', id: 'ex-year', min: 2012, max: 2019, step: 1, value: S.year, 'aria-valuetext': String(S.year) });
  const opIn = h('input', { type: 'range', id: 'ex-op', min: 0.2, max: 1, step: 0.05, value: S.opacity });
  const placeIn = h('input', { type: 'search', id: 'ex-place', placeholder: 'e.g. Nairobi', autocomplete: 'off' });
  const placeRes = h('div', { 'aria-live': 'polite' });
  const bb = Object.fromEntries(['w', 's', 'e', 'n'].map((k) => [k, h('input', { type: 'number', step: 'any', id: 'bb-' + k, inputmode: 'decimal' })]));
  const regionMsg = h('p', { class: 'msg', role: 'status' });
  const regionBtn = h('button', { type: 'button', class: 'btn', text: 'Read this box' });
  const drawBtn = h('button', { type: 'button', class: 'btn ghost', 'aria-pressed': 'false', text: 'Draw on map' });
  const clearBtn = h('button', { type: 'button', class: 'btn ghost', text: 'Back to whole country', hidden: true });
  const mapEl = h('div', { id: 'map', role: 'application', 'aria-label': 'Nighttime lights map. Use arrow keys to pan and plus or minus to zoom.' });
  const mapTop = h('p', { class: 'map-top', role: 'status' });
  // Edge labels are filled from the rescale in the tile URL once the API answers (see lightsUrl); nothing is hard-coded.
  const legendLo = h('span'), legendHi = h('span');
  const hud = h('div', { class: 'map-hud' },
    h('div', {}, term('log_scale'), ' (HREA)'),
    h('div', { class: 'legend', 'aria-hidden': 'true' }, [h('i', { class: 'none' }), ...RAMP.map((c) => h('i', { style: `background:${c}` }))]),
    h('div', { class: 'legend-labels' }, legendLo, legendHi),
    h('p', { class: 'legend-note', text: 'Lights are small at country scale. Zoom in on cities.' }));
  const legendNote = hud.querySelector('.legend-note');
  const chartHead = h('div', { class: 'ex-chart-head' });
  const chartBox = h('div', { id: 'ex-chart' });

  root.append(h('div', { class: 'explore' },
    h('aside', { class: 'ex-side', 'aria-label': 'Explore controls' },
      h('h2', { text: 'Explore' }),
      h('div', { class: 'yearbox' }, h('label', { class: 'lab', for: 'ex-year' }, 'Year'), yearOut, yearIn,
        h('div', { class: 'ticks', 'aria-hidden': 'true' }, YEARS.map((y) => h('span', { text: String(y).slice(2) })))),
      field('Country', searchIn), listBox,
      h('details', {}, h('summary', { text: 'Lights layer opacity' }), field('Opacity', opIn)),
      h('details', { id: 'ex-region' }, h('summary', { text: 'Sub-region box' }),
        h('form', { id: 'ex-place-form', onsubmit: (e) => { e.preventDefault(); searchPlace(); } },
          field('Place search', placeIn, 'Searches OpenStreetMap Nominatim (rate limited to 1 request a second) and proposes a box.'),
          h('button', { class: 'btn ghost', type: 'submit', text: 'Search place' })),
        placeRes,
        h('p', { class: 'help', text: `Box in degrees, at most ${MAX_SPAN}° × ${MAX_SPAN}°. Reads the full-resolution raster for every year.` }),
        h('div', { class: 'bbox-grid' }, field('West', bb.w), field('East', bb.e), field('South', bb.s), field('North', bb.n)),
        h('div', { class: 'row', style: 'margin-top:10px' }, regionBtn, drawBtn), regionMsg, clearBtn)),
    h('div', { class: 'ex-main' },
      h('div', { class: 'ex-map-wrap' }, mapEl, mapTop, hud),
      h('section', { class: 'ex-chart', 'aria-labelledby': 'ex-chart-h' }, chartHead, chartBox))));

  // ----- map -----
  const map = L.map(mapEl, { zoomControl: true, worldCopyJump: true, minZoom: 2 }).setView([2, 20], 3);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>', className: 'base-light' }).addTo(map);
  const mro = new ResizeObserver(() => map.invalidateSize());
  mro.observe(mapEl);

  // The API names a dark-canvas colormap; swap in the theme's light-to-dark sequential ramp (8-bit steps after the API's rescale).
  const hex = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  // Bin 0 is fully transparent (dark background shows the grey basemap); the rest run mid green to deep green.
  // Bins must tile 0..255 with no gaps: rio-tiler rescales to floats, and a value such as 84.5 that falls between
  // integer bins ([43,84] then [85,127]) matched no interval and was drawn transparent, leaving white 1-pixel holes
  // in city cores. Shared float edges close the gaps.
  const rescaleOf = (u) => { const m = /rescale=([-\d.]+),([-\d.]+)/.exec(u); return m ? [+m[1], +m[2]] : null; };
  const lightsUrl = (u) => {
    const n = RAMP.length + 1, edge = (k) => (k * 255) / n;
    const cm = [[[0, edge(1)], [0, 0, 0, 0]], ...RAMP.map((c, i) => [[edge(i + 1), edge(i + 2)], [...hex(c), 255]])];
    return u.replace('colormap_name=magma', 'colormap=' + encodeURIComponent(JSON.stringify(cm)));
  };
  // Upper edge of the transparent bin in light units, from the rescale actually in the URL.
  const noneEdge = (u) => { const r = rescaleOf(u); return r ? r[0] + (r[1] - r[0]) / (RAMP.length + 1) : null; };
  function setLegend(u) {
    const r = rescaleOf(u), e = noneEdge(u);
    legendLo.textContent = e === null ? '' : `Below ${e.toFixed(2)}: not drawn`;
    legendHi.textContent = r ? `${r[1].toFixed(1)}+` : '';
  }
  const cur = () => S.countries.find((c) => c.iso3 === S.iso3);

  // hold: keep "Loading lights layer…" up because centreOnLights still has to settle; it writes the final line.
  let showStatus = () => {};
  async function updateTiles({ hold = false } = {}) {
    if (!S.iso3) return;
    const c = cur();
    mapTop.replaceChildren('Loading lights layer…');
    try {
      const t = await api.tiles(S.iso3, S.year);
      if (!alive) return;
      if (S.tileLayer) map.removeLayer(S.tileLayer);
      // crossOrigin: the tiler sends Access-Control-Allow-Origin only to requests with an Origin header and caches for an
      // hour without Vary: Origin. A plain <img> fetch of a tile litCentre later reads with crossOrigin left a cached copy
      // without the header, so the canvas read failed CORS (seen at 1440px, where the fit zoom equals litCentre's z6).
      const opts = { opacity: S.opacity, maxNativeZoom: 10, maxZoom: 16, crossOrigin: 'anonymous', attribution: t.attribution || 'HREA nighttime lights via Microsoft Planetary Computer', className: 'lights-layer' };
      if (c?.bbox) opts.bounds = L.latLngBounds([c.bbox[1], c.bbox[0]], [c.bbox[3], c.bbox[2]]);
      let failed = 0;
      S.tileLayer = L.tileLayer(lightsUrl(t.url_template), opts).addTo(map);
      setLegend(t.url_template);
      S.tileLayer.on('tileerror', () => { failed++; mapTop.replaceChildren(`${c?.name || S.iso3} · ${S.year} · `, h('span', { class: 'msg bad', text: `${failed} tile${failed > 1 ? 's' : ''} failed to load` })); });
      showStatus = () => { if (!failed) mapTop.replaceChildren(`${c?.name || S.iso3} · ${S.year} · ${t.item_id || ''} `, dataChip(t, 'historical')); };
      if (!hold) showStatus();
      return t;
    } catch (e) {
      mapTop.replaceChildren(h('span', { class: 'msg bad', text: e instanceof ApiError && e.kind === 'network' ? 'Lights layer unavailable: API offline' : `Lights layer unavailable: ${e.message}` }));
    }
  }
  // The app's own moves run unanimated, inside own(). An animated fitBounds defers its zoom to the next animation frame,
  // so a centring setView that landed first (lights tiles already in the browser cache on a return visit) was overwritten
  // by the fit when the deferred zoom ran. Unanimated moves fire every move/zoom event synchronously, which also lets the
  // movestart listener below tell the app's moves from the user's.
  let ownMove = 0;
  const own = (fn) => { ownMove++; try { fn(); } finally { ownMove--; } };
  function fitCountry() {
    const c = cur();
    if (c?.bbox) own(() => map.fitBounds([[c.bbox[1], c.bbox[0]], [c.bbox[3], c.bbox[2]]], { padding: [20, 20], animate: false }));
  }

  // At country scale a lit pixel is smaller than a screen pixel, so a fitted view looks empty. The API serves no city
  // list or lit centroid, so find the brightest block in the lights tiles themselves (CORS-open PNGs at z5-6,
  // already the layer the user sees) and start there at zoom 8. If the tiles cannot be read or show no lit pixel, keep the
  // country fit: the bbox centre at zoom 8 is usually empty land.
  const START_ZOOM = 8;
  async function litCentre(tpl, [w, s, e, n]) {
    const url = lightsUrl(tpl), rad = Math.PI / 180;
    const fx = (lon, z) => ((lon + 180) / 360) * 2 ** z;
    const fy = (lat, z) => ((1 - Math.asinh(Math.tan(lat * rad)) / Math.PI) / 2) * 2 ** z;
    const lon = (x, z) => (x / 2 ** z) * 360 - 180;
    const lat = (y, z) => Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / 2 ** z))) / rad;
    let z = 6;
    const span = () => [Math.floor(fx(w, z)), Math.floor(fx(e, z)), Math.floor(fy(n, z)), Math.floor(fy(s, z))];
    let [x0, x1, y0, y1] = span();
    if ((x1 - x0 + 1) * (y1 - y0 + 1) > 24) { z = 5; [x0, x1, y0, y1] = span(); }
    const BLK = 12, cells = new Map();
    const read = (tx, ty) => new Promise((ok) => {
      const im = new Image(); im.crossOrigin = 'anonymous';
      const done = (v) => { clearTimeout(tm); ok(v); }, tm = setTimeout(() => ok(null), 10000);
      im.onerror = () => done(null);
      im.onload = () => {
        try {
          const c = document.createElement('canvas'); c.width = c.height = 256;
          const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(im, 0, 0);
          done(g.getImageData(0, 0, 256, 256).data);
        } catch { done(null); }
      };
      im.src = url.replace('{z}', z).replace('{x}', tx).replace('{y}', ty);
    });
    const jobs = [];
    for (let ty = y0; ty <= y1; ty++) for (let tx = x0; tx <= x1; tx++) jobs.push(read(tx, ty).then((d) => ({ tx, ty, d })));
    let ok = 0;
    for (const { tx, ty, d } of await Promise.all(jobs)) {
      if (!d) continue;
      ok++;
      for (let py = 0; py < 256; py++) for (let px = 0; px < 256; px++) {
        const i = (py * 256 + px) * 4;
        if (d[i + 3] === 0) continue;
        const gx = tx + (px + 0.5) / 256, gy = ty + (py + 0.5) / 256, lo = lon(gx, z), la = lat(gy, z);
        if (lo < w || lo > e || la < s || la > n) continue;
        const wgt = ((255 - d[i]) / 255) ** 2; // darker green = brighter light
        const k = `${tx * 256 + px - ((tx * 256 + px) % BLK)},${ty * 256 + py - ((ty * 256 + py) % BLK)}`;
        const c = cells.get(k) || [0, 0, 0]; c[0] += wgt; c[1] += wgt * gx; c[2] += wgt * gy; cells.set(k, c);
      }
    }
    if (!ok || !cells.size) return null;
    let best = null;
    for (const c of cells.values()) if (!best || c[0] > best[0]) best = c;
    return [lat(best[2] / best[0], z), lon(best[1] / best[0], z)];
  }
  // Outcome on #map[data-lit-from]: lights (centred on the brightest block), fit (kept the country fit: it is already
  // zoom 8+, or the tiles could not be read or were dark), user (the user moved the map first). Absent while settling.
  const settle = (how) => { S.litFrom = how; mapEl.dataset.litFrom = how; showStatus(); };
  async function centreOnLights(t, iso) {
    const c = cur();
    if (!alive || iso !== S.iso3) return;
    if (!t || !c?.bbox) { mapEl.dataset.litFrom = S.litFrom = 'fit'; return; } // tiles API failed: its error stays in the status line
    if (S.touched) return settle('user');
    if (map.getZoom() >= START_ZOOM) return settle('fit'); // a small country already fits at a readable zoom
    let ll = null;
    try { ll = await litCentre(t.url_template, c.bbox); } catch { ll = null; }
    if (!alive || iso !== S.iso3) return; // left the view, or picked another country
    if (S.touched) return settle('user'); // a deliberate pan or zoom wins
    if (!ll) return settle('fit');
    own(() => map.setView(ll, START_ZOOM, { animate: false }));
    settle('lights');
  }
  // Only real map movement counts: Leaflet fires movestart/zoomstart for drags, wheel, pinch, double-click, the zoom
  // buttons and keyboard pans. A pointerdown that only starts a page scroll on a phone moves nothing and does not count.
  map.on('movestart zoomstart', () => {
    if (ownMove) return;
    S.touched = true;
    if (mapEl.dataset.litFrom === undefined && S.iso3) settle('user');
  });
  const syncNote = () => { legendNote.hidden = map.getZoom() >= START_ZOOM; };
  map.on('zoomend', syncNote);
  syncNote();

  // ----- country list -----
  function renderList() {
    const q = searchIn.value.trim().toLowerCase();
    const items = S.countries.filter((c) => !q || c.name.toLowerCase().includes(q) || c.iso3.toLowerCase().includes(q) || (c.iso3 === S.iso3));
    const sel = select(items.map((c) => [c.iso3, `${c.name} · ${c.years_ingested.length ? `${c.years_ingested.length} of ${c.years_available.length} yrs` : 'not ingested'}`]), S.iso3, { id: 'ex-select', size: 6, 'aria-label': 'Countries' });
    sel.addEventListener('change', () => setCountry(sel.value));
    listBox.replaceChildren(sel);
  }
  searchIn.addEventListener('input', renderList);

  async function setCountry(iso3, { fit = true } = {}) {
    S.iso3 = iso3; S.region = null; clearBtn.hidden = true; clearRect();
    const sel = listBox.querySelector('select'); if (sel && sel.value !== iso3) sel.value = iso3;
    S.touched = false; S.litFrom = null; delete mapEl.dataset.litFrom;
    if (fit) fitCountry();
    updateTiles({ hold: fit }).then((t) => { if (fit) centreOnLights(t, iso3); });
    loadSeries();
  }

  // ----- chart -----
  function indexed(vals) {
    const base = vals.find((v) => v !== null && v !== undefined && v !== 0);
    return vals.map((v) => (v === null || v === undefined || !base ? null : (v / base) * 100));
  }
  function drawChart() {
    S.chart?.destroy(); S.chart = null;
    chartBox.replaceChildren();
    const data = S.region || S.series;
    if (!data) return;
    const c = cur();
    const lights = data.lights || [];
    const where = S.region ? `Sub-region: ${S.region.region?.name || 'selected box'}` : c?.name || S.iso3;
    const indMeta = S.indicators.find((i) => i.id === S.indicator);
    const indSeries = (S.series?.indicators?.[S.indicator]) || [];
    const metricName = METRICS[S.metric].name;
    chartHead.replaceChildren(
      h('h3', { id: 'ex-chart-h' }, `${where}: ${metricName.toLowerCase()} against ${indMeta?.name || S.indicator || 'indicator'}`),
      dataChip(data),
      select(Object.entries(METRICS).map(([k, m]) => [k, m.name]), S.metric, { 'aria-label': 'Light metric', onchange: (e) => { S.metric = e.target.value; drawChart(); } }),
      select(S.indicators.map((i) => [i.id, i.name]), S.indicator, { 'aria-label': 'Indicator', onchange: (e) => { S.indicator = e.target.value; drawChart(); } }));
    if (!lights.length) {
      chartBox.append(noLights());
      return;
    }
    const years = YEARS.filter((y) => lights.some((l) => l.year === y) || indSeries.some((p) => p.year === y));
    const lv = years.map((y) => lights.find((l) => l.year === y)?.[S.metric] ?? null);
    const iv = years.map((y) => indSeries.find((p) => p.year === y)?.value ?? null);
    const hasInd = iv.some((v) => v !== null);
    const series = [{ name: metricName + ' (index)', values: indexed(lv), color: T.series[0], scale: 'a' }];
    if (hasInd) series.push({ name: (indMeta?.name || S.indicator) + ' (index)', values: indexed(iv), color: T.series[1], dash: [6, 4], scale: 'b' });
    const holder = h('div', { class: 'chart' });
    chartBox.append(...[
      partialNote(),
      h('p', { class: 'msg' }, 'Both lines ', term('indexed', 'indexed to first year = 100'), ', each on its own axis. ', S.region ? `The indicator is for the whole country; it does not exist at box level. ${S.region.note || ''} ` : '', 'Dashed vertical line: selected year.'),
      holder,
      !hasInd ? h('p', { class: 'msg' }, `No ${indMeta?.name || 'indicator'} values for ${c?.name || S.iso3} in these years; the World Bank has gaps for some indicators. Showing light only. `, chip('unavailable')) : null,
      h('details', {}, h('summary', { text: 'Show the values as a table' }),
        h('div', { class: 'tablewrap' }, h('table', {},
          h('caption', { class: 'sr', text: 'Raw values behind the chart' }),
          h('thead', {}, h('tr', {}, h('th', { text: 'Year' }), h('th', { class: 'n' }, term(METRICS[S.metric].term, metricName)), h('th', { class: 'n', text: indMeta?.name || 'Indicator' }), h('th', { text: 'Label' }))),
          h('tbody', {}, years.map((y, i) => h('tr', {}, h('td', { text: String(y) }), h('td', { class: 'n', text: lv[i] === null ? '—' : num(lv[i], S.metric === 'mean_light' ? 4 : 1) }), h('td', { class: 'n', text: iv[i] === null ? '—' : big(iv[i]) }), h('td', {}, dataChip(data))))))))].filter(Boolean));
    S.chart = dualAxis(holder, { years, series, selectedYear: S.year, labelA: `${metricName} index`, labelB: hasInd ? 'Indicator index' : '' });
  }
  // Region reads can come back partial (complete:false). Say so plainly and keep the failed years visible as gaps, never zeros.
  function partialNote() {
    const r = S.region;
    if (!r || r.complete !== false) return null;
    const miss = (r.missing_years || []).join(', ') || 'some years';
    return h('div', { class: 'caveat', role: 'alert' },
      h('p', { class: 'caveat-title', text: 'Partial series' }),
      h('p', { text: `No data could be read for ${miss}, so this sub-region series is incomplete. Those years are left as gaps in the chart and table, not drawn as zero.` }),
      r.errors?.length ? h('details', {}, h('summary', { text: `${r.errors.length} read error${r.errors.length > 1 ? 's' : ''}` }), h('ul', { class: 'list' }, r.errors.map((e) => h('li', {}, h('span', { class: 'msg bad mono', text: String(e) }))))) : null);
  }
  function noLights() {
    const c = cur();
    const box = h('div');
    const btn = h('button', { type: 'button', class: 'btn', text: `Ingest ${c?.name || S.iso3} now` });
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      const out = h('div', { 'aria-live': 'polite' });
      box.append(out);
      try {
        const { job_id } = await api.ingest({ iso3: [S.iso3] });
        const poll = async () => {
          if (!alive) return;
          const j = await api.job(job_id);
          out.replaceChildren(jobBar(j, labelOf(j, 'cached')));
          if (j.status === 'running' || j.status === 'queued') pollTimer = setTimeout(() => poll().catch(showErr), 1500);
          else { api.invalidateCountries(); S.countries = await api.countries(true); renderList(); loadSeries(); }
        };
        const showErr = (e) => { out.replaceChildren(errorState(e, () => btn.click())); btn.disabled = false; };
        await poll().catch(showErr);
      } catch (e) { out.replaceChildren(errorState(e, () => btn.click())); btn.disabled = false; }
    });
    box.append(emptyState(`No light data for ${c?.name || S.iso3} yet`, 'The map layer still works; the chart needs the country-year summaries ingested first. Ingest reads the satellite rasters and takes a minute or more per country.', btn));
    return box;
  }
  async function loadSeries() {
    const iso = S.iso3;
    chartHead.replaceChildren(h('h3', { id: 'ex-chart-h', text: 'Light against indicator' }));
    S.chart?.destroy(); S.chart = null;
    await load(chartBox, () => api.series(iso), (d) => { if (iso !== S.iso3) return; S.series = d; drawChart(); }, { what: 'Loading series' });
  }

  // ----- year + opacity -----
  yearIn.addEventListener('input', () => {
    S.year = +yearIn.value; yearOut.textContent = String(S.year); yearIn.setAttribute('aria-valuetext', String(S.year));
    S.chart?.setYear(S.year);
    clearTimeout(tileTimer); tileTimer = setTimeout(updateTiles, 200);
  });
  opIn.addEventListener('input', () => { S.opacity = +opIn.value; S.tileLayer?.setOpacity(S.opacity); });

  // ----- sub-region -----
  function bboxVals() { return ['w', 's', 'e', 'n'].map((k) => parseFloat(bb[k].value)); }
  function setBbox([w, s, e, n]) { [w, s, e, n].forEach((v, i) => { bb['wsen'[i]].value = Number(v).toFixed(4); }); drawRect(); }
  function drawRect() {
    const [w, s, e, n] = bboxVals();
    clearRect();
    if ([w, s, e, n].some(Number.isNaN)) return;
    S.rect = L.rectangle([[s, w], [n, e]], { color: T.accent, weight: 2, dashArray: '6 4', fillOpacity: 0.08 }).addTo(map);
  }
  function clearRect() { if (S.rect) { map.removeLayer(S.rect); S.rect = null; } }
  Object.values(bb).forEach((i) => i.addEventListener('change', drawRect));
  function clampBox([w, s, e, n]) {
    const cx = (w + e) / 2, cy = (s + n) / 2;
    if (e - w > MAX_SPAN) { w = cx - MAX_SPAN / 2; e = cx + MAX_SPAN / 2; }
    if (n - s > MAX_SPAN) { s = cy - MAX_SPAN / 2; n = cy + MAX_SPAN / 2; }
    return [w, s, e, n];
  }
  async function searchPlace() {
    const q = placeIn.value.trim();
    if (q.length < 2) { placeRes.replaceChildren(h('p', { class: 'msg bad', text: 'Type at least two letters.' })); return; }
    placeRes.replaceChildren(loadingState('Searching Nominatim'));
    try {
      const seen = new Set();
      const res = (await api.places(q)).filter((p) => { const k = `${p.name}|${(p.bbox || []).join()}`; if (seen.has(k)) return false; seen.add(k); return true; });
      if (!alive) return;
      if (!res.length) { placeRes.replaceChildren(emptyState('No places found', 'Try a larger place name or enter the box by hand.')); return; }
      placeRes.replaceChildren(h('ul', { class: 'places' }, res.map((p) => h('li', {}, h('button', { type: 'button', onclick: () => pickPlace(p) },
        h('b', { text: p.name.split(',').slice(0, 2).join(',') }), h('br'), h('span', { class: 'msg', text: `${p.iso3_guess || 'country unknown'} · ${num(p.lat, 2)}, ${num(p.lon, 2)}` }))))));
    } catch (e) { placeRes.replaceChildren(errorState(e, searchPlace)); }
  }
  async function pickPlace(p) {
    const iso = S.countries.find((c) => c.iso3 === p.iso3_guess) ? p.iso3_guess : S.iso3;
    if (iso !== S.iso3) await setCountry(iso, { fit: false });
    S.pendingName = p.name.split(',')[0];
    const box = clampBox(p.bbox || [p.lon - 0.1, p.lat - 0.1, p.lon + 0.1, p.lat + 0.1]);
    setBbox(box);
    map.fitBounds([[box[1], box[0]], [box[3], box[2]]], { padding: [30, 30] });
    placeRes.replaceChildren(h('p', { class: 'msg', text: `Box set around ${S.pendingName}. Adjust it, then read it.` }));
  }
  regionBtn.addEventListener('click', async () => {
    const [w, s, e, n] = bboxVals();
    const bad = [w, s, e, n].some(Number.isNaN) ? 'Fill in all four edges, or pick a place or draw a box.'
      : (w < -180 || e > 180 || s < -90 || n > 90) ? 'Longitude must be within ±180 and latitude within ±90.'
      : (w >= e || s >= n) ? 'West must be less than east and south less than north.'
      : (e - w > MAX_SPAN || n - s > MAX_SPAN) ? `The box is larger than ${MAX_SPAN}° on a side.` : '';
    regionMsg.className = 'msg' + (bad ? ' bad' : '');
    if (bad) { regionMsg.textContent = bad; return; }
    if (!S.iso3) { regionMsg.className = 'msg bad'; regionMsg.textContent = 'Choose a country first.'; return; }
    regionBtn.disabled = true;
    regionMsg.textContent = 'Reading full-resolution imagery for every year. This can take up to a minute…';
    chartBox.replaceChildren(loadingState('Reading the box'));
    try {
      const r = await api.regionSeries({ iso3: S.iso3, bbox: [w, s, e, n], name: S.pendingName || 'Custom box' });
      if (!alive) return;
      S.region = r; clearBtn.hidden = false;
      regionMsg.textContent = r.complete === false ? `Partial: ${r.lights?.length || 0} of 8 years read.` : `Done. ${r.lights?.length || 0} years read.`;
      drawChart();
    } catch (err) {
      regionMsg.className = 'msg bad'; regionMsg.textContent = err.message;
      if (alive) { chartBox.replaceChildren(errorState(err, () => regionBtn.click())); }
    } finally { regionBtn.disabled = false; }
  });
  clearBtn.addEventListener('click', () => { S.region = null; clearBtn.hidden = true; regionMsg.textContent = ''; drawChart(); });

  // Draw by dragging. Keyboard users use the number fields.
  drawBtn.addEventListener('click', () => {
    S.drawing = !S.drawing;
    drawBtn.setAttribute('aria-pressed', String(S.drawing));
    drawBtn.textContent = S.drawing ? 'Drag on the map…' : 'Draw on map';
    mapEl.style.cursor = S.drawing ? 'crosshair' : '';
    if (S.drawing) map.dragging.disable(); else map.dragging.enable();
  });
  let start = null;
  map.on('mousedown', (e) => { if (S.drawing) start = e.latlng; });
  map.on('mousemove', (e) => {
    if (!S.drawing || !start) return;
    const box = clampBox([Math.min(start.lng, e.latlng.lng), Math.min(start.lat, e.latlng.lat), Math.max(start.lng, e.latlng.lng), Math.max(start.lat, e.latlng.lat)]);
    clearRect(); S.rect = L.rectangle([[box[1], box[0]], [box[3], box[2]]], { color: T.accent, weight: 2, dashArray: '6 4', fillOpacity: 0.08 }).addTo(map);
  });
  map.on('mouseup', (e) => {
    if (!S.drawing || !start) return;
    const box = clampBox([Math.min(start.lng, e.latlng.lng), Math.min(start.lat, e.latlng.lat), Math.max(start.lng, e.latlng.lng), Math.max(start.lat, e.latlng.lat)]);
    start = null; S.pendingName = ''; setBbox(box);
    drawBtn.click();
    document.getElementById('ex-region').open = true;
    regionMsg.className = 'msg'; regionMsg.textContent = 'Box drawn. Read it when ready.';
  });

  // ----- boot -----
  await load(listBox, async () => {
    const [countries, indicators, settings] = await Promise.all([api.countries(), api.indicators().catch(() => []), api.settings().catch(() => ({}))]);
    return { countries, indicators, settings };
  }, (d) => {
    S.countries = d.countries; S.indicators = d.indicators; S.settings = d.settings;
    S.metric = METRICS[d.settings.default_metric] ? d.settings.default_metric : 'excess_light';
    S.indicator = d.settings.default_indicator || d.indicators[0]?.id;
    renderList();
    const first = d.countries.find((c) => c.iso3 === 'KEN' && c.years_ingested.length) || d.countries.find((c) => c.years_ingested.length) || d.countries[0];
    if (first) setCountry(first.iso3);
  }, { what: 'Loading countries', empty: (d) => !d.countries.length, emptyBody: ['No countries yet', 'The country list is empty. Start the backend with ./run.sh so it can load the catalogue.'] });
  if (!S.countries.length) {
    chartBox.replaceChildren(emptyState('Nothing to chart yet', 'The chart appears once the country list has loaded and a country is chosen.'));
  }

  return { unmount() { alive = false; clearTimeout(tileTimer); clearTimeout(pollTimer); S.chart?.destroy(); mro.disconnect(); map.remove(); } };
}

// API client. Real API by default; `?mock=1` switches to fixtures in ./mock (labelled synthetic).
// The API port defaults to 8112. `?api=PORT` (printed by run.sh when the port is overridden)
// picks another local port for this tab; the host is always localhost.
const qs = new URLSearchParams(location.search);
function apiPort() {
  let raw = qs.get('api');
  try { raw ??= sessionStorage.getItem('sei.apiPort'); } catch { /* storage blocked */ }
  const n = Number(raw);
  if (raw && Number.isInteger(n) && n >= 1024 && n <= 65535) {
    try { sessionStorage.setItem('sei.apiPort', String(n)); } catch { /* storage blocked */ }
    return n;
  }
  return 8112;
}
export const API_BASE = `http://localhost:${apiPort()}`;
export const MOCK = qs.has('mock') && qs.get('mock') !== '0';

export class ApiError extends Error {
  constructor(kind, message, { status = 0, code = '' } = {}) {
    super(message);
    this.kind = kind; // 'network' | 'http' | 'parse'
    this.status = status;
    this.code = code;
  }
}

let downAt = 0;
let downErr = null;
let up = false;
let gate = null;
export function resetDown() { downAt = 0; downErr = null; }
const netErr = (msg) => new ApiError('network', msg || `Cannot reach the API at ${API_BASE}.`);

// One probe request gates every other call, so a dead backend produces one failed request, not one per panel.
async function ensureUp() {
  if (up) return;
  if (downAt && Date.now() - downAt < 5000) throw downErr;
  gate ||= fetch(`${API_BASE}/api/health`)
    .then(() => { up = true; downAt = 0; })
    .catch(() => { downAt = Date.now(); downErr = netErr(); throw downErr; })
    .finally(() => { gate = null; });
  await gate;
}

async function http(method, path, { query, body, timeout = 30000, raw = false } = {}) {
  await ensureUp();
  const url = new URL(API_BASE + path);
  if (query) for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, v);
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeout);
  let res;
  try {
    res = await fetch(url, {
      method, signal: ctl.signal,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    const timedOut = e.name === 'AbortError';
    if (!timedOut) { up = false; downAt = Date.now(); downErr = netErr(); throw downErr; }
    throw netErr(`The API did not answer within ${Math.round(timeout / 1000)} s.`);
  } finally { clearTimeout(timer); }
  if (!res.ok) {
    let code = '', message = `The API answered ${res.status}.`;
    try { const j = await res.json(); if (j.error) { code = j.error.code || ''; message = j.error.message || message; } else if (j.detail) { message = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } } catch { /* body not JSON */ }
    throw new ApiError('http', message, { status: res.status, code });
  }
  if (raw) return res;
  try { return await res.json(); } catch { throw new ApiError('parse', 'The API returned something that is not JSON.', { status: res.status }); }
}

// ---------- mock mode ----------
async function fx(name) {
  const r = await fetch(`mock/${name}`);
  if (!r.ok) throw new ApiError('http', `Missing mock fixture ${name}`, { status: r.status });
  return r.json();
}
function synth(o) { // force every label in a mock payload to synthetic
  if (Array.isArray(o)) o.forEach(synth);
  else if (o && typeof o === 'object') { if ('label' in o) o.label = 'synthetic';
    if ('underlying_label' in o) o.underlying_label = 'synthetic'; Object.values(o).forEach(synth); }
  return o;
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const mockJobs = new Map();
let mockSettings = null;
async function mockCall(method, path, { query, body } = {}) {
  await wait(120);
  if (path === '/api/health') return synth(await fx('health.json'));
  if (path === '/api/countries') return await fx('countries.json');
  if (path === '/api/indicators') return await fx('indicators.json');
  if (path === '/api/settings') {
    mockSettings ||= await fx('settings.json');
    if (method === 'PUT') mockSettings = { ...mockSettings, ...body };
    return { ...mockSettings, label: 'synthetic' };
  }
  if (path === '/api/analysis') {
    const a = synth(await fx('analysis.json'));
    if (query) { a.indicator = query.indicator || a.indicator; a.metric = query.metric || a.metric; a.year = +query.year || a.year; }
    return a;
  }
  let m = path.match(/^\/api\/countries\/([A-Za-z]{3})\/series$/);
  if (m) {
    const iso = m[1].toUpperCase();
    const list = await fx('countries.json');
    const c = list.find((x) => x.iso3 === iso);
    if (!c) throw new ApiError('http', `Unknown country ${iso}`, { status: 404, code: 'not_found' });
    if (!c.years_ingested.length) return { country: { iso3: iso, name: c.name, hrea_name: c.hrea_name, bbox: c.bbox }, lights: [], indicators: {}, label: 'synthetic', underlying_label: 'synthetic', source: 'synthetic fixture (mock mode)', retrieved_at: null };
    return synth(await fx(`series_${iso}.json`));
  }
  if (path === '/api/regions/series') {
    if (!body || !Array.isArray(body.bbox)) throw new ApiError('http', 'bbox required', { status: 422, code: 'validation_error' });
    const r = synth(await fx('region_series.json'));
    r.region = { iso3: body.iso3, name: body.name || 'Selected region', bbox: body.bbox, region_key: body.bbox.join(',') };
    await wait(900);
    return r;
  }
  if (path === '/api/tiles') {
    const list = await fx('countries.json');
    const c = list.find((x) => x.iso3 === String(query.iso3).toUpperCase());
    if (!c) throw new ApiError('http', 'Unknown country', { status: 404, code: 'not_found' });
    const item = `HREA_${c.hrea_name}_${query.year}_v1`;
    // Real keyless imagery even in mock mode; only the numbers are synthetic.
    return { url_template: `https://planetarycomputer.microsoft.com/api/data/v1/collections/hrea/items/${item}/tiles/WebMercatorQuad/{z}/{x}/{y}@1x?assets=light-composite&colormap_name=magma&rescale=0.9,4`, attribution: 'Nighttime lights: HREA via Microsoft Planetary Computer (CC-BY-4.0)', rescale: [0.9, 4], item_id: item, label: 'historical', source: 'HREA nighttime lights (light-composite), Microsoft Planetary Computer, CC-BY-4.0' };
  }
  if (path === '/api/places') {
    const all = await fx('places.json');
    const q = String(query.q || '').toLowerCase();
    return all.filter((p) => p.name.toLowerCase().includes(q));
  }
  if (path === '/api/ingest') {
    const id = 'mock' + (mockJobs.size + 1);
    const n = Array.isArray(body.iso3) ? body.iso3.length : 16;
    mockJobs.set(id, { id, total: n * 8, t0: Date.now(), failedAt: n > 3 ? 5 : -1, started_at: new Date().toISOString(), params: { iso3: Array.isArray(body.iso3) ? body.iso3 : [], years: [2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019] } });
    return { job_id: id };
  }
  m = path.match(/^\/api\/jobs\/(.+)$/);
  if (m) return mockJob(mockJobs.get(m[1]));
  if (path === '/api/jobs') return [...mockJobs.values()].reverse().map(mockJob);
  throw new ApiError('http', `No mock for ${method} ${path}`, { status: 404, code: 'no_mock' });
}
function mockJob(j) {
  if (!j) throw new ApiError('http', 'Unknown job', { status: 404, code: 'not_found' });
  const done = Math.min(j.total, Math.floor((Date.now() - j.t0) / 400));
  const finished = done >= j.total;
  const failed = j.failedAt >= 0 && done > j.failedAt ? 1 : 0;
  return { id: j.id, status: finished ? 'done' : 'running', total: j.total, done, failed, errors: failed ? [{ iso3: 'BFA', year: 2014, message: 'synthetic: simulated source timeout' }] : [], started_at: j.started_at, finished_at: finished ? new Date().toISOString() : null, created_at: j.started_at, params: j.params, label: 'synthetic' };
}

const call = (method, path, opts) => (MOCK ? mockCall(method, path, opts) : http(method, path, opts));

let countriesMemo = null;
export const api = {
  mock: MOCK,
  base: API_BASE,
  health: () => (MOCK ? mockCall('GET', '/api/health') : http('GET', '/api/health', { timeout: 15000 })),
  countries: async (fresh = false) => { if (!countriesMemo || fresh) countriesMemo = await call('GET', '/api/countries'); return countriesMemo; },
  invalidateCountries: () => { countriesMemo = null; },
  indicators: () => call('GET', '/api/indicators'),
  series: (iso3) => call('GET', `/api/countries/${encodeURIComponent(iso3)}/series`),
  analysis: (query) => call('GET', '/api/analysis', { query, timeout: 60000 }),
  places: (q) => call('GET', '/api/places', { query: { q } }),
  regionSeries: (body) => call('POST', '/api/regions/series', { body, timeout: 240000 }),
  tiles: (iso3, year) => call('GET', '/api/tiles', { query: { iso3, year } }),
  settings: () => call('GET', '/api/settings'),
  saveSettings: (body) => call('PUT', '/api/settings', { body }),
  ingest: (body) => call('POST', '/api/ingest', { body }),
  job: (id) => call('GET', `/api/jobs/${encodeURIComponent(id)}`),
  jobs: () => call('GET', '/api/jobs'),
  // Downloads: returns {blob, filename}. Real mode fetches the API export; mock mode builds it from fixtures.
  async exportFile(kind, query = {}) {
    if (MOCK) {
      if (kind === 'analysis') return { blob: new Blob([JSON.stringify(await mockCall('GET', '/api/analysis', { query }), null, 2)], { type: 'application/json' }), filename: 'analysis.synthetic.json' };
      const cs = await mockCall('GET', '/api/countries');
      const rows = ['iso3,year,mean_light,excess_light,lit_area_km2,valid_pixels,background,item_id,retrieved_at,label,underlying_label'];
      for (const c of cs.filter((x) => x.years_ingested.length)) {
        const s = await mockCall('GET', `/api/countries/${c.iso3}/series`);
        for (const l of s.lights) rows.push([c.iso3, l.year, l.mean_light, l.excess_light, l.lit_area_km2, l.valid_pixels, l.background, l.item_id, l.retrieved_at, 'synthetic', 'synthetic'].join(','));
      }
      return { blob: new Blob([rows.join('\n')], { type: 'text/csv' }), filename: 'lights.synthetic.csv' };
    }
    const path = kind === 'analysis' ? '/api/export/analysis.json' : '/api/export/lights.csv';
    const res = await http('GET', path, { query: kind === 'analysis' ? query : undefined, raw: true, timeout: 120000 });
    return { blob: await res.blob(), filename: kind === 'analysis' ? 'analysis.json' : 'lights.csv' };
  },
};

// Label shown for a payload. Mock mode is always synthetic; otherwise trust the payload, else fall back.
export function labelOf(payload, fallback = 'cached') {
  if (MOCK) return 'synthetic';
  return (payload && !Array.isArray(payload) && payload.label) || fallback;
}

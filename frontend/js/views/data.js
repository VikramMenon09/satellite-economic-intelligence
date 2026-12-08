import { api, labelOf } from '../api.js';
import { h, load, chip, dataChip, term, num, int, when, field, select, download, errorState, emptyState, loadingState } from '../util.js';
import { jobBar } from './jobbar.js';

const PAGE = 40;
const COLS = [
  ['name', 'Country', false], ['year', 'Year', true], ['mean_light', 'Mean light', true], ['excess_light', 'Excess light', true], ['lit_area_km2', 'Lit area km²', true],
  ['valid_pixels', 'Valid px', true], ['background', 'Background', true], ['stale', 'Status', false], ['item_id', 'Item', false], ['retrieved_at', 'Retrieved', false],
];

function jobScope(j) {
  const c = j.params?.iso3;
  return Array.isArray(c) ? (c.length > 3 ? `${c.length} countries` : c.join(', ')) : 'all countries';
}

export async function mount(root) {
  let alive = true, pollTimer = null;
  const tableBox = h('div', { id: 'dt-table' });
  const filters = h('div', { class: 'row' });
  const ingestBox = h('div', { id: 'dt-ingest' });
  const jobsBox = h('div', { id: 'dt-jobs', 'aria-live': 'polite' });
  const exportMsg = h('p', { class: 'msg', role: 'status' });
  const provBox = h('div');

  root.append(h('div', { class: 'page' },
    h('header', {}, h('h1', { text: 'Data' }), h('p', { class: 'lede' }, 'Every ingested country-year, where it came from, and how to take it with you. Light values are on a ', term('log_scale'), '; data ends in 2019.')),
    h('section', { class: 'sec', 'aria-labelledby': 'dt-h' }, h('div', { class: 'sec-head' }, h('h2', { id: 'dt-h', text: 'Ingested country-years' })), filters, tableBox,
      h('div', { class: 'row', style: 'margin-top:12px' },
        h('button', { type: 'button', class: 'btn ghost', text: 'Export lights (CSV)', onclick: (e) => exp(e.currentTarget, 'lights') }),
        h('button', { type: 'button', class: 'btn ghost', text: 'Export analysis (JSON)', onclick: (e) => exp(e.currentTarget, 'analysis') })), exportMsg),
    h('section', { class: 'sec', 'aria-labelledby': 'ig-h' }, h('div', { class: 'sec-head' }, h('h2', { id: 'ig-h', text: 'Ingest more countries' })), jobsBox, ingestBox),
    h('section', { class: 'sec', 'aria-labelledby': 'pv-h' }, h('div', { class: 'sec-head' }, h('h2', { id: 'pv-h', text: 'Provenance' })), provBox)));

  async function exp(btn, kind) {
    btn.disabled = true; exportMsg.className = 'msg'; exportMsg.textContent = 'Preparing download…';
    try {
      let q = {};
      if (kind === 'analysis') { const s = await api.settings(); q = { indicator: s.default_indicator, metric: s.default_metric, year: 2019 }; }
      const { blob, filename } = await api.exportFile(kind, q);
      download(blob, filename);
      exportMsg.textContent = `Saved ${filename} (${int(blob.size)} bytes).`;
    } catch (e) { exportMsg.className = 'msg bad'; exportMsg.textContent = `Export failed: ${e.message}`; }
    btn.disabled = false;
  }

  // ----- table -----
  const T = { rows: [], sort: 'name', dir: 1, page: 0, country: '', year: '', q: '', label: 'cached', under: undefined, failed: [] };

  async function fetchRows() {
    const cs = await api.countries(true);
    const have = cs.filter((c) => c.years_ingested.length);
    const rows = [], failed = [];
    let label = 'cached', under, i = 0, doneN = 0;
    const note = h('p', { class: 'msg', role: 'status' });
    tableBox.replaceChildren(loadingState('Reading stored rows'), note);
    const worker = async () => {
      while (i < have.length) {
        const c = have[i++];
        try {
          const s = await api.series(c.iso3);
          label = labelOf(s, label); under = s.underlying_label || under;
          for (const l of s.lights || []) rows.push({ ...l, iso3: c.iso3, name: c.name });
        } catch (e) { failed.push({ c, e }); }
        note.textContent = `${++doneN} of ${have.length} countries`;
      }
    };
    await Promise.all(Array.from({ length: 6 }, worker));
    return { cs, have, rows, failed, label, under };
  }

  async function loadTable() {
    T.page = 0;
    const token = (loadTable.t = (loadTable.t || 0) + 1);
    try {
      const d = await fetchRows();
      if (!alive || token !== loadTable.t) return;
      Object.assign(T, { rows: d.rows, failed: d.failed, label: d.label, under: d.under, countries: d.cs });
      renderFilters(d.have); renderTable();
      renderIngest(d.cs); renderProv();
    } catch (e) {
      if (!alive) return;
      tableBox.replaceChildren(errorState(e, loadTable));
      filters.replaceChildren();
      ingestBox.replaceChildren(errorState(e, loadTable));
    }
  }

  function renderFilters(have) {
    const country = select([['', 'All countries'], ...have.map((c) => [c.iso3, c.name])], T.country, { onchange: (e) => { T.country = e.target.value; T.page = 0; renderTable(); } });
    const year = select([['', 'All years'], ...[2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019].map((y) => [y, y])], T.year, { onchange: (e) => { T.year = e.target.value; T.page = 0; renderTable(); } });
    const q = h('input', { type: 'search', placeholder: 'Item id or text', value: T.q, oninput: (e) => { T.q = e.target.value; T.page = 0; renderTable(); } });
    filters.replaceChildren(field('Country', country), field('Year', year), field('Search', q));
  }

  function renderTable() {
    let rows = T.rows.filter((r) => (!T.country || r.iso3 === T.country) && (!T.year || r.year === +T.year) && (!T.q || `${r.item_id} ${r.name} ${r.iso3}`.toLowerCase().includes(T.q.toLowerCase())));
    rows.sort((a, b) => { const x = a[T.sort], y = b[T.sort]; return (typeof x === 'number' ? x - y : String(x).localeCompare(String(y))) * T.dir || a.year - b.year; });
    const pages = Math.max(1, Math.ceil(rows.length / PAGE));
    T.page = Math.min(T.page, pages - 1);
    const view = rows.slice(T.page * PAGE, (T.page + 1) * PAGE);
    const failed = T.failed.length ? h('p', { class: 'msg bad', role: 'alert' }, `${T.failed.length} countr${T.failed.length > 1 ? 'ies' : 'y'} could not be read (${T.failed.map((f) => f.c.iso3).join(', ')}): ${T.failed[0].e.message} `, h('button', { type: 'button', class: 'btn ghost', onclick: () => { tableBox.replaceChildren(); loadTable(); } }, 'Retry')) : null;
    if (!T.rows.length) {
      tableBox.replaceChildren(...[failed, emptyState('No light rows stored yet', 'Nothing has been ingested. Use the ingest control below; a country takes a minute or more because the satellite rasters are read over the network.')].filter(Boolean));
      return;
    }
    const th = ([k, label, isNum]) => h('th', { class: isNum ? 'n' : '', 'aria-sort': T.sort === k ? (T.dir > 0 ? 'ascending' : 'descending') : 'none' },
      h('button', { type: 'button', onclick: () => { if (T.sort === k) T.dir *= -1; else { T.sort = k; T.dir = 1; } renderTable(); document.querySelector(`#dt-table th[data-k="${k}"] button`)?.focus(); } }, k === 'excess_light' ? term('excess_light', label) : k === 'lit_area_km2' ? term('lit_area', label) : k === 'background' ? term('background', label) : label));
    const heads = COLS.map((c) => { const e = th(c); e.dataset.k = c[0]; return e; });
    tableBox.replaceChildren(...[failed,
      h('p', { class: 'msg' }, `${int(rows.length)} of ${int(T.rows.length)} country-years `, dataChip({ label: T.label, underlying_label: T.under }), ' ', h('span', { text: 'Label applies to every number in the table.' })),
      h('div', { class: 'tablewrap' }, h('table', {},
        h('caption', { class: 'sr', text: 'Ingested country-years of nighttime light' }),
        h('thead', {}, h('tr', {}, heads)),
        rows.length ? h('tbody', {}, view.map((r) => h('tr', {},
          h('td', {}, r.name, ' ', h('span', { class: 'msg mono', text: r.iso3 })), h('td', { class: 'n', text: String(r.year) }), h('td', { class: 'n', text: num(r.mean_light, 4) }),
          h('td', { class: 'n', text: num(r.excess_light, 1) }), h('td', { class: 'n', text: num(r.lit_area_km2, 1) }), h('td', { class: 'n', text: int(r.valid_pixels) }), h('td', { class: 'n', text: num(r.background, 4) }),
          h('td', {}, r.stale ? h('span', { class: 'tag warn', title: 'The lit threshold changed after this row was stored; lit area was made with the old value.', text: 'stale' }) : h('span', { class: 'msg', text: 'current' })), h('td', { class: 'mono', text: r.item_id || '—' }), h('td', { class: 'mono', text: when(r.retrieved_at) })))) : null)),
      !rows.length ? emptyState('No rows match these filters', 'Clear a filter to see rows again.') : null,
      h('div', { class: 'pager' },
        h('button', { type: 'button', class: 'btn ghost', disabled: T.page === 0, onclick: () => { T.page--; renderTable(); }, 'aria-label': 'Previous page' }, '←'),
        h('span', { text: `page ${T.page + 1} of ${pages}` }),
        h('button', { type: 'button', class: 'btn ghost', disabled: T.page >= pages - 1, onclick: () => { T.page++; renderTable(); }, 'aria-label': 'Next page' }, '→'))].filter(Boolean));
  }

  // ----- ingest -----
  function renderIngest(cs) {
    const boxes = [...cs].sort((a, b) => (a.years_ingested.length ? 1 : 0) - (b.years_ingested.length ? 1 : 0) || a.name.localeCompare(b.name));
    const checks = h('div', { class: 'checks', role: 'group', 'aria-label': 'Countries to ingest' }, boxes.map((c) =>
      h('label', {}, h('input', { type: 'checkbox', value: c.iso3 }), h('span', { text: c.name }), h('span', { class: 'msg mono', text: c.years_ingested.length ? `${c.years_ingested.length}/${c.years_available.length} yrs stored` : 'not ingested' }))));
    const msg = h('p', { class: 'msg', role: 'status' });
    const go = h('button', { type: 'button', class: 'btn', text: 'Ingest selected' });
    const all = h('button', { type: 'button', class: 'btn ghost', text: 'Ingest all countries…' });
    const start = async (body, btns) => {
      btns.forEach((b) => (b.disabled = true)); msg.className = 'msg'; msg.textContent = 'Starting job…';
      try { const { job_id } = await api.ingest(body); msg.textContent = `Job ${job_id} started. Rows already stored are skipped.`; pollJobs(); }
      catch (e) { msg.className = 'msg bad'; msg.textContent = e.status === 429 ? `Rate limited: ${e.message}` : e.message; }
      btns.forEach((b) => (b.disabled = false));
    };
    go.addEventListener('click', () => {
      const iso3 = [...checks.querySelectorAll('input:checked')].map((i) => i.value);
      if (!iso3.length) { msg.className = 'msg bad'; msg.textContent = 'Tick at least one country.'; return; }
      start({ iso3 }, [go, all]);
    });
    all.addEventListener('click', () => {
      if (all.dataset.armed !== '1') { all.dataset.armed = '1'; all.textContent = `Confirm: read all ${cs.length} countries (slow, large)`; setTimeout(() => { all.dataset.armed = ''; all.textContent = 'Ingest all countries…'; }, 6000); return; }
      all.dataset.armed = ''; all.textContent = 'Ingest all countries…';
      start({ iso3: 'all' }, [go, all]);
    });
    ingestBox.replaceChildren(
      h('p', { class: 'msg' }, 'Reads the satellite rasters over the network and the World Bank indicators, one country-year at a time, 4 in parallel. Allow a minute or more per country.'),
      checks, h('div', { class: 'row', style: 'margin-top:10px' }, go, all), msg);
    refreshJobs();
  }
  // One poll of /api/jobs drives the whole panel: every active job gets a progress bar, finished ones are listed.
  let seenActive = new Set();
  async function pollJobs() {
    clearTimeout(pollTimer);
    if (!alive) return;
    try {
      const jobs = await api.jobs();
      if (!alive) return;
      const sorted = [...jobs].sort((x, y) => String(y.started_at).localeCompare(String(x.started_at)));
      const active = sorted.filter((j) => j.status === 'running' || j.status === 'queued');
      const finishedNow = [...seenActive].filter((id) => !active.some((j) => j.id === id));
      seenActive = new Set(active.map((j) => j.id));
      const recent = sorted.filter((j) => !active.includes(j)).slice(0, 5);
      jobsBox.replaceChildren(...[
        active.length ? h('h3', { text: active.length > 1 ? `Running jobs (${active.length})` : 'Running job' }) : null,
        ...active.map((j) => jobBar(j, labelOf(j, 'cached'))),
        recent.length ? h('h3', { text: 'Recent jobs' }) : null,
        recent.length ? h('ul', { class: 'list' }, recent.map((j) => h('li', {}, h('span', { class: 'k', text: j.id }), h('span', { class: `tag ${j.status === 'failed' ? 'bad' : 'mid'}`, text: j.status }),
          h('span', { class: 'msg', text: `${j.done}/${j.total} country-years stored${j.failed ? `, ${j.failed} failed` : ''} · ${jobScope(j)} · ${when(j.started_at)}` })))) : null,
        !active.length && !recent.length ? h('p', { class: 'msg', text: 'No ingest jobs yet.' }) : null].filter(Boolean));
      if (finishedNow.length) { api.invalidateCountries(); loadTable(); }
      if (active.length) pollTimer = setTimeout(pollJobs, 2000);
    } catch (e) { jobsBox.replaceChildren(errorState(e, pollJobs)); }
  }
  const refreshJobs = pollJobs;

  // ----- provenance -----
  function renderProv() {
    const times = T.rows.map((r) => r.retrieved_at).filter(Boolean).sort();
    provBox.replaceChildren(h('ul', { class: 'list' },
      h('li', {}, h('span', { class: 'k', text: 'Nighttime lights' }), h('span', {}, 'HREA ', h('span', { class: 'mono', text: 'light-composite' }), ' on the Microsoft Planetary Computer, annual 2012 to 2019, 89 countries, CC-BY-4.0. ', h('a', { href: 'https://planetarycomputer.microsoft.com/dataset/hrea', text: 'Dataset page' }), ' ', chip('historical'))),
      h('li', {}, h('span', { class: 'k', text: 'Economy' }), h('span', {}, 'World Bank Indicators API (GDP, GDP PPP, population, electricity access, kWh per person). ', h('a', { href: 'https://data.worldbank.org', text: 'data.worldbank.org' }), ' ', chip('historical'))),
      h('li', {}, h('span', { class: 'k', text: 'Place search' }), h('span', {}, 'OpenStreetMap Nominatim, cached, 1 request a second. Base map © OpenStreetMap contributors.')),
      h('li', {}, h('span', { class: 'k', text: 'Stored rows' }), h('span', {}, T.rows.length ? `${int(T.rows.length)} country-years, retrieved ${when(times[0])} to ${when(times[times.length - 1])}. ` : 'None yet. ', dataChip({ label: T.label, underlying_label: T.under }))),
      h('li', {}, h('span', { class: 'k', text: 'Scale' }), h('span', {}, 'Light values are on a ', term('log_scale'), ' whose exact transform the source does not document.'))));
  }

  filters.replaceChildren(); renderProv();
  loadTable();
  return { unmount() { alive = false; clearTimeout(pollTimer); } };
}

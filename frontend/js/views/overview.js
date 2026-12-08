import { api } from '../api.js';
import { h, load, chip, dataChip, term, num, int, ci as fmtCi, when, METRICS } from '../util.js';
import { readBlock, readHoldout, crossSentence, withinSentence, holdoutSentence, tagClass, fragileText } from '../stats.js';
import { jobBar } from './jobbar.js';

export async function mount(root) {
  const headline = h('div', { id: 'ov-headline' });
  const fresh = h('div', { id: 'ov-fresh' });
  const ingest = h('div', { id: 'ov-ingest' });
  root.append(h('div', { class: 'page' },
    h('header', {},
      h('h1', { text: 'Do the lights match the economy?' }),
      h('p', { class: 'lede' }, 'This app reads annual nighttime-light images of ', term('hrea', 'about 89 countries'), ' (2012 to 2019) and boils each country-year down to ', term('excess_light'), ' and ', term('lit_area'), '. It then tests those against World Bank GDP, population and electricity data, and reports where the match fails.')),
    h('section', { class: 'sec', 'aria-labelledby': 'h-head' }, h('div', { class: 'sec-head' }, h('h2', { id: 'h-head', text: 'Headline result' })), headline),
    h('div', { class: 'ov-grid' },
      h('section', { class: 'sec', 'aria-labelledby': 'h-fresh' }, h('div', { class: 'sec-head' }, h('h2', { id: 'h-fresh', text: 'Data freshness' })), fresh),
      h('section', { class: 'sec', 'aria-labelledby': 'h-ing' }, h('div', { class: 'sec-head' }, h('h2', { id: 'h-ing', text: 'Ingest' })), ingest))));

  let timer = null, alive = true;

  load(headline, async () => {
    const s = await api.settings();
    const q = { indicator: s.default_indicator, metric: s.default_metric, year: 2019 };
    const [a, inds] = await Promise.all([api.analysis(q), api.indicators().catch(() => [])]);
    return { a, q, indName: inds.find((i) => i.id === q.indicator)?.name || q.indicator };
  }, ({ a, q, indName }, el) => {
    const cs = readBlock(a.cross_section), w = readBlock(a.within), ho = readHoldout(a.holdout);
    const lab = dataChip(a);
    const yrs = (blk) => (Array.isArray(blk?.years) ? (blk.years.length > 1 ? blk.years.join(' to ') : blk.years[0]) : '');
    const row = (name, blk) => h('tr', {},
      h('td', {}, name, h('span', { class: 'msg mono', text: ` ${yrs(blk)}` })),
      h('td', { class: 'n', 'data-l': 'Pearson r', text: blk?.r !== undefined ? num(blk.r) : '—' }),
      h('td', { class: 'n', 'data-l': '95% CI', text: fmtCi(blk?.ci) }),
      h('td', { class: 'n', 'data-l': 'Countries', text: blk?.n ?? '—' }),
      h('td', { 'data-l': 'Verdict' }, h('span', { class: `tag ${tagClass(blk?.verdict)}`, text: blk?.verdict || '—' })));
    const head = el.parentElement.querySelector('.sec-head'); head?.querySelector('.lbl')?.remove(); head?.append(lab);
    el.append(...[
      h('p', { class: 'headline', text: crossSentence(cs, q.metric, indName, q.year) }),
      h('div', { class: 'tablewrap' }, h('table', { class: 'ov-table' },
        h('caption', { class: 'sr', text: 'Correlation of light with the indicator, two tests' }),
        h('thead', {}, h('tr', {}, h('th', { text: 'Test' }), h('th', { class: 'n' }, term('pearson')), h('th', { class: 'n' }, '95% ', term('ci')), h('th', { class: 'n', text: 'Countries' }), h('th', { text: 'Verdict' }))),
        h('tbody', {}, row(term('cross', 'Cross-section'), cs), row(term('within', 'Within-country growth'), w)))),
      h('p', { class: 'ov-note', text: withinSentence(w, q.metric, indName) }),
      w?.caveat ? h('p', { class: 'ov-warn' }, h('span', { class: 'tag warn', text: 'Caution' }), ' ', w.caveat) : null,
      fragileText(w, (i) => (a.growth_points || []).find((p) => p.iso3 === i)?.name || i) ? h('p', { class: 'ov-warn' }, h('span', { class: 'tag warn', text: 'Fragile' }), ' Within-country: ', fragileText(w, (i) => (a.growth_points || []).find((p) => p.iso3 === i)?.name || i).replace(/^Fragile: /, '')) : null,
      fragileText(cs) ? h('p', { class: 'ov-warn' }, h('span', { class: 'tag warn', text: 'Fragile' }), ' Cross-section: ', fragileText(cs, (i) => (a.points || []).find((p) => p.iso3 === i)?.name || i).replace(/^Fragile: /, '')) : null,
      ho && h('p', { class: 'msg' }, holdoutSentence(ho)),
      h('p', {}, h('a', { href: '#/evidence', text: 'Open the full evidence, including every failure' }), '  ', h('span', { class: 'msg' }, `${METRICS[q.metric]?.name || q.metric} vs ${indName}, ${q.year}`))].filter(Boolean));
  }, { what: 'Running analysis' });

  load(fresh, () => api.health(), (hl, el) => {
    const head = el.parentElement.querySelector('.sec-head'); head?.querySelector('.lbl')?.remove(); head?.append(chip('cached'));
    const c = hl.counts || {};
    el.append(
      h('dl', { class: 'readout' },
        h('div', {}, h('dt', { text: 'Countries in catalogue' }), h('dd', {}, int(c.countries))),
        h('div', {}, h('dt', { text: 'Light rows' }), h('dd', {}, int(c.light_rows))),
        h('div', {}, h('dt', { text: 'Indicator rows' }), h('dd', {}, int(c.indicator_rows)))),
      h('ul', { class: 'list' }, Object.entries(hl.sources || {}).map(([k, v]) =>
        h('li', {}, h('span', { class: 'k', text: k === 'planetary_computer' ? 'Planetary Computer' : k === 'world_bank' ? 'World Bank' : k }),
          h('span', { class: `tag ${v.ok ? 'mid' : 'bad'}`, text: v.ok ? 'reachable' : 'failing' }), chip(v.label || 'live'),
          h('span', { class: 'msg', text: `checked ${when(v.checked_at)}${v.detail ? ' · ' + v.detail : ''}` })))),
      h('p', { class: 'msg' }, 'Data ends in 2019. Rows are served from the local database and each row records when it was retrieved. ', chip('cached')));
  }, { what: 'Checking sources' });

  async function loadIngest() {
    await load(ingest, () => api.jobs(), (jobs, el) => {
      const latest = [...jobs].sort((a, b) => String(b.started_at).localeCompare(String(a.started_at)))[0];
      el.append(jobBar(latest, 'cached'),
        h('p', {}, h('a', { href: '#/data', text: 'Ingest more countries' })));
      if (latest.status === 'running' || latest.status === 'queued') timer = setTimeout(() => alive && loadIngest(), 2500);
    }, { empty: (j) => !j || !j.length, emptyBody: ['No ingest has run yet', 'Light rows appear after the first country is ingested. run.sh starts a 12-country set on first launch; you can add more on the Data page.', h('a', { href: '#/data', text: 'Go to Data' })], what: 'Loading jobs' });
  }
  loadIngest();

  return { unmount() { alive = false; clearTimeout(timer); } };
}

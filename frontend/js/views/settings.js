import { api } from '../api.js';
import { h, load, chip, term, field, select, when, METRICS } from '../util.js';
import { reopenIntro } from '../main.js';

export async function mount(root) {
  const form = h('div', { id: 'st-form' });
  const health = h('div', { id: 'st-health' });
  root.append(h('div', { class: 'page' },
    h('header', {}, h('h1', { text: 'Settings' }), h('p', { class: 'lede', text: 'Defaults for the analysis, the one threshold that changes how light is summarised, and whether each data source is answering.' })),
    h('section', { class: 'sec', 'aria-labelledby': 'st-h' }, h('div', { class: 'sec-head' }, h('h2', { id: 'st-h', text: 'Analysis' })), form),
    h('section', { class: 'sec', 'aria-labelledby': 'sh-h' }, h('div', { class: 'sec-head' }, h('h2', { id: 'sh-h', text: 'Source health' }), h('button', { type: 'button', class: 'btn ghost', text: 'Check again', onclick: loadHealth })), health),
    h('section', { class: 'sec', 'aria-labelledby': 'ab-h' }, h('h2', { id: 'ab-h', text: 'This page' }),
      h('p', { class: 'msg' }, 'The intro is shown once per browser and remembered in local storage.'),
      h('button', { type: 'button', class: 'btn ghost', text: 'Show the intro again', onclick: () => { reopenIntro(); } }))));

  async function loadForm() {
    await load(form, async () => { const [s, inds] = await Promise.all([api.settings(), api.indicators().catch(() => [])]); return { s, inds }; }, ({ s, inds }, el) => {
      const thr = h('input', { type: 'number', id: 'st-thr', min: 0, max: 2, step: 0.01, value: s.lit_threshold });
      const ind = select(inds.length ? inds.map((i) => [i.id, i.name]) : [[s.default_indicator, s.default_indicator]], s.default_indicator, { id: 'st-ind' });
      const met = select(Object.entries(METRICS).map(([k, m]) => [k, m.name]), s.default_metric, { id: 'st-met' });
      const seed = h('input', { type: 'number', id: 'st-seed', step: 1, value: s.holdout_seed });
      const msg = h('p', { class: 'msg', role: 'status' });
      const warn = h('p', { class: 'msg bad', hidden: true, text: 'Changing the threshold marks every stored light row stale. The lit-area column is recomputed the next time each country-year is ingested; until then the stored values were made with the old threshold.' });
      thr.addEventListener('input', () => { warn.hidden = +thr.value === +s.lit_threshold; });
      const save = h('button', { type: 'button', class: 'btn', text: 'Save settings' });
      save.addEventListener('click', async () => {
        const body = { lit_threshold: +thr.value, default_indicator: ind.value, default_metric: met.value, holdout_seed: parseInt(seed.value, 10) };
        if (!Number.isFinite(body.lit_threshold) || body.lit_threshold < 0 || body.lit_threshold > 2) { msg.className = 'msg bad'; msg.textContent = 'Threshold must be between 0 and 2 log units.'; return; }
        if (!Number.isInteger(body.holdout_seed)) { msg.className = 'msg bad'; msg.textContent = 'The seed must be a whole number.'; return; }
        save.disabled = true; msg.className = 'msg'; msg.textContent = 'Saving…';
        try { const r = await api.saveSettings(body); s.lit_threshold = r.lit_threshold ?? body.lit_threshold; warn.hidden = true; msg.textContent = `Saved.${typeof r.stale_rows === 'number' ? ` ${r.stale_rows} stored row${r.stale_rows === 1 ? ' is' : 's are'} marked stale.` : ''}`; }
        catch (e) { msg.className = 'msg bad'; msg.textContent = `Not saved: ${e.message}`; }
        save.disabled = false;
      });
      el.append(
        h('p', {}, chip('cached'), ' ', h('span', { class: 'msg', text: 'stored in the local database' })),
        h('div', { class: 'row' }, field(h('span', {}, 'Lit threshold (', term('threshold', 'log units'), ')'), thr, 'A pixel counts as lit when it exceeds the background by more than this. Default 0.05.'),
          field('Held-out seed', seed, 'Fixes which 30% of countries are held out and the bootstrap draws.')),
        warn,
        h('div', { class: 'row' }, field('Default indicator', ind), field('Default light metric', met)),
        h('div', { class: 'row' }, save), msg);
    }, { what: 'Loading settings' });
  }
  async function loadHealth() {
    await load(health, () => api.health(), (hl, el) => {
      el.append(h('p', {}, h('span', { class: `tag ${hl.status === 'ok' ? 'mid' : 'bad'}`, text: `API ${hl.status}` }), ' ', h('span', { class: `tag ${hl.db_ok ? 'mid' : 'bad'}`, text: hl.db_ok ? 'database ok' : 'database failing' }), ' ', chip('cached')),
        h('ul', { class: 'list' }, Object.entries(hl.sources || {}).map(([k, v]) => h('li', {},
          h('span', { class: 'k', text: k === 'planetary_computer' ? 'Planetary Computer' : k === 'world_bank' ? 'World Bank' : k }),
          h('span', { class: `tag ${v.ok ? 'mid' : 'bad'}`, text: v.ok ? 'reachable' : 'failing' }), chip(v.label || 'live'),
          h('span', { class: 'msg', text: `checked ${when(v.checked_at)}${v.detail ? ' · ' + v.detail : ''}` })))));
    }, { what: 'Checking sources' });
  }
  loadForm(); loadHealth();
  return {};
}

import { api, MOCK, API_BASE } from './api.js';
import { h, initTips, term } from './util.js';

const routes = {
  '': ['Overview', () => import('./views/overview.js')],
  explore: ['Explore', () => import('./views/explore.js')],
  evidence: ['Evidence', () => import('./views/evidence.js')],
  data: ['Data', () => import('./views/data.js')],
  settings: ['Settings', () => import('./views/settings.js')],
};
const main = document.getElementById('main');
let current = null; // {unmount}
let navToken = 0;

function routeKey() {
  const m = location.hash.match(/^#\/([a-z]*)/);
  const k = m ? m[1] : '';
  return k in routes ? k : '';
}

async function render() {
  const token = ++navToken;
  const key = routeKey();
  if (current?.unmount) { try { current.unmount(); } catch (e) { console.error(e); } }
  current = null;
  main.replaceChildren();
  document.title = `${routes[key][0]} · Satellite Economic Intelligence`;
  document.querySelectorAll('#nav a').forEach((a) => {
    if (a.dataset.route === key) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  document.body.dataset.view = key || 'overview';
  const mod = await routes[key][1]();
  if (token !== navToken) return;
  current = (await mod.mount(main)) || null;
  checkApi();
}

async function checkApi() {
  const el = document.getElementById('api-status');
  const txt = document.getElementById('api-status-text');
  try {
    const hl = await api.health();
    el.className = 'api-status ok';
    txt.textContent = MOCK ? 'mock fixtures' : `API online · ${hl.status || 'ok'}`;
  } catch {
    el.className = 'api-status down';
    txt.textContent = `API offline (${API_BASE.replace('http://', '')})`;
  }
}

function setupIntro() {
  const box = document.getElementById('intro');
  if (localStorage.getItem('sei.intro') === 'done') return;
  box.hidden = false;
  box.append(h('div', { class: 'intro-inner' },
    h('h2', { id: 'intro-h', text: 'Can lights seen from space stand in for economic activity?' }),
    h('ul', {},
      h('li', {}, 'This app measures how bright countries look at night (annual satellite composites, 2012 to 2019) and tests that against World Bank GDP, population and electricity data. Failures are reported, not hidden.'),
      h('li', {}, 'Light values are on a ', term('log_scale'), ' whose exact transform the source does not document. ', term('excess_light'), ' and ', term('lit_area'), ' are our own summaries.'),
      h('li', {}, 'The data ends in 2019. Every number carries a label: ', h('span', { class: 'mono', text: 'historical' }), ', ', h('span', { class: 'mono', text: 'cached' }), MOCK ? [', or ', h('span', { class: 'mono', text: 'synthetic' }), ' (mock mode)'] : '', '.')),
    h('div', { class: 'actions' },
      h('button', { type: 'button', class: 'btn', onclick: () => { localStorage.setItem('sei.intro', 'done'); box.hidden = true; box.replaceChildren(); document.getElementById('main').focus({ preventScroll: true }); scrollTo(0, 0); } }, 'Got it'),
      h('a', { href: '#/evidence', text: 'Go to the evidence' }))));
}
export function reopenIntro() { localStorage.removeItem('sei.intro'); setupIntro(); scrollTo(0, 0); }

initTips();
document.getElementById('foot-term').replaceWith(term('log_scale'));
if (MOCK) { document.getElementById('mock-banner').hidden = false; document.body.classList.add('mock-on'); }
setupIntro();
window.addEventListener('hashchange', () => { render(); main.focus({ preventScroll: true }); scrollTo(0, 0); });
render();

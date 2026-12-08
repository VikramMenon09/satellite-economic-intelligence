import { h, chip, when, int } from '../util.js';

// Progress readout for one ingest job (/api/jobs shape).
export function jobBar(job, label) {
  const pct = job.total ? Math.round(((job.done + (job.failed || 0)) / job.total) * 100) : 0;
  const state = job.status;
  return h('div', { class: 'job' },
    h('p', {}, h('span', { class: `tag ${state === 'failed' ? 'bad' : state === 'done' ? 'mid' : ''}`, text: state }), ' ', h('span', { class: 'mono', text: `job ${job.id}${Array.isArray(job.params?.iso3) ? ` · ${job.params.iso3.length > 3 ? job.params.iso3.length + ' countries' : job.params.iso3.join(', ')}` : ''}` }), ' ', chip(label)),
    h('progress', { max: job.total || 1, value: (job.done || 0) + (job.failed || 0), 'aria-label': `Ingest job ${job.id} progress` }),
    h('p', { class: 'msg mono', text: `${int(job.done)} of ${int(job.total)} country-years stored${job.failed ? `, ${int(job.failed)} failed` : ''} (${pct}%) · started ${when(job.started_at)}${job.finished_at ? ' · finished ' + when(job.finished_at) : ''}` }),
    job.errors?.length ? h('details', { open: true }, h('summary', { text: `${job.errors.length} error${job.errors.length > 1 ? 's' : ''} (source failures)` }),
      h('ul', { class: 'list' }, job.errors.slice(0, 20).map((e) => h('li', {}, h('span', { class: 'msg bad', text: typeof e === 'string' ? e : [e.iso3, e.year, e.message || e.error].filter(Boolean).join(' · ') }))))) : null);
}

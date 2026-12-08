// uPlot wrappers: dual-axis indexed time chart, and labelled scatter with optional fit line.
import { h, big, num } from './util.js';

const SANS = '"Source Sans 3", system-ui, sans-serif';
const MONO = SANS; // numbers use the sans face (tabular figures); no monospace in charts
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
// Read the theme tokens once per chart.
export function theme() {
  return {
    text: css('--color-text'), mute: css('--chart-axis'), grid: css('--chart-grid'), axis: css('--color-line-strong'),
    accent: css('--color-accent'), surface: css('--color-surface'),
    series: [1, 2, 3, 4, 5, 6].map((i) => css(`--chart-${i}`)),
    seq: [1, 2, 3, 4, 5, 6, 7].map((i) => css(`--seq-${i}`)),
  };
}
function axisBase(t) {
  return { stroke: t.mute, font: `12px ${MONO}`, grid: { stroke: t.grid, width: 1 }, ticks: { stroke: t.axis, width: 1, size: 4 } };
}
function fit(el, u, heightFn) {
  const ro = new ResizeObserver(() => { const w = el.clientWidth; if (w > 0) u.setSize({ width: w, height: heightFn(w) }); });
  ro.observe(el);
  return ro;
}
const fmtAxis = (u, vals) => vals.map((v) => (v === null ? '' : big(v, Math.abs(v) < 10 ? 2 : 1).replace(/\.0+(?=[A-Z]?$)/, '')));

// series: [{name, values (aligned to years, null allowed), color, dash, scale}] ; two scales: 'a' (left) and 'b' (right)
export function dualAxis(el, { years, series, selectedYear, labelA, labelB }) {
  const t = theme();
  const data = [years, ...series.map((s) => s.values)];
  const yearSplits = (u, ai, min, max) => { const o = []; for (let y = Math.ceil(min); y <= max; y++) o.push(y); return o; };
  const opts = {
    width: Math.max(el.clientWidth, 280), height: heightFor(el.clientWidth),
    cursor: { points: { size: 7 }, drag: { x: false, y: false } },
    legend: { show: false },
    scales: { x: { time: false, range: (u, min, max) => [min - 0.25, max + 0.25] }, a: { range: padRange }, b: { range: padRange } },
    axes: [
      { ...axisBase(t), splits: yearSplits, values: (u, v) => v.map((y) => String(y)) },
      { ...axisBase(t), scale: 'a', label: labelA, labelFont: `12px ${SANS}`, labelSize: 16, stroke: series[0].color, size: 52, values: (u, v) => v.map((x) => num(x, 0)) },
      { ...axisBase(t), scale: 'b', side: 1, label: labelB, labelFont: `12px ${SANS}`, labelSize: 16, stroke: series[1]?.color || t.text, grid: { show: false }, size: 52, values: (u, v) => v.map((x) => num(x, 0)) },
    ],
    series: [
      { label: 'Year', value: (u, v) => (v === null ? '—' : String(v)) },
      ...series.map((s) => ({ label: s.name, scale: s.scale, stroke: s.color, width: 2, dash: s.dash, spanGaps: false, points: { show: true, size: 6, fill: t.surface, stroke: s.color, width: 2 }, value: (u, v) => (v === null || v === undefined ? '—' : num(v, 1)) })),
    ],
    hooks: {
      setCursor: [(u) => paintLegend(u.cursor.idx)],
      draw: [(u) => {
        if (selectedYear === undefined || selectedYear === null) return;
        const x = Math.round(u.valToPos(selectedYear, 'x', true));
        const { ctx } = u; ctx.save(); ctx.strokeStyle = t.mute; ctx.setLineDash([2, 4]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(x, u.bbox.top); ctx.lineTo(x, u.bbox.top + u.bbox.height); ctx.stroke(); ctx.restore();
      }],
    },
  };
  // Own legend: shows the hovered year, or the selected year when the cursor is away, never dashes for a year that has data.
  const legend = h('div', { class: 'chart-legend', role: 'status', 'aria-live': 'off' });
  const paintLegend = (idx) => {
    let i = idx;
    if (i === null || i === undefined) i = years.indexOf(selectedYear);
    const yr = i >= 0 ? years[i] : null;
    legend.replaceChildren(
      h('span', { class: 'lg-year' }, h('span', { class: 'lg-k', text: yr !== null && idx == null ? 'Selected year' : 'Year' }), ' ', yr === null ? '—' : String(yr)),
      ...series.map((s) => {
        const v = i >= 0 ? s.values[i] : null;
        return h('span', { class: 'lg-item' }, h('i', { class: 'lg-dot', style: `border-color:${s.color}` }), h('span', { class: 'lg-k', text: s.name }), ' ', h('b', { text: v === null || v === undefined ? 'no data' : num(v, 1) }));
      }));
  };
  const u = new uPlot(opts, data, el); // eslint-disable-line no-undef
  el.append(legend);
  paintLegend(null);
  const ro = fit(el, u, heightFor);
  document.fonts?.ready.then(() => { if (u.root.isConnected) u.redraw(true, true); });
  return { u, destroy() { ro.disconnect(); u.destroy(); legend.remove(); }, setYear(y) { selectedYear = y; u.redraw(false); paintLegend(u.cursor.idx); } };
}
// Log axes: ticks at powers of ten (plus 2 and 5 when the span is short), compact SI labels.
function logSplits(u, ai, min, max) {
  const lo = Math.floor(Math.log10(min)), hi = Math.ceil(Math.log10(max));
  const mult = hi - lo <= 3 ? [1, 2, 5] : [1];
  const out = [];
  for (let e = lo; e <= hi; e++) for (const m of mult) { const v = m * 10 ** e; if (v >= min * 0.999 && v <= max * 1.001) out.push(v); }
  return out;
}
const si = (v) => {
  if (v === null || v === undefined) return '';
  const a = Math.abs(v);
  for (const [sym, p] of [['T', 1e12], ['B', 1e9], ['M', 1e6], ['K', 1e3]]) if (a >= p) return `${+(v / p).toPrecision(3)}${sym}`;
  return String(+v.toPrecision(3));
};
function heightFor(w) { return w < 520 ? 220 : 210; }
function padRange(u, min, max) {
  if (min === null || max === null) return [0, 1];
  const span = max - min || Math.abs(max) * 0.1 || 1;
  return [min - span * 0.08, max + span * 0.08];
}

// points: [{x, y, name, iso3, rows?}] in the plotted units (raw values on a log axis when logX/logY).
// line: {slope, intercept, logSpace} from the API; with logSpace the fit is log10(y) = slope*log10(x)+intercept.
// hold: Set of iso3 drawn as rings (held-out countries). Points are labelled with their ISO3 code, held-out and largest-residual first, trying four positions and dropping any that would touch a mark or another label; under 520px only a few outliers are labelled. The hover tip names the rest.
export function scatter(el, { points, logX, logY, xlabel, ylabel, line, zeroLines, hold, fmtX: fx, fmtY: fy }) {
  const t = theme();
  const pts = points.filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y)).sort((a, b) => a.x - b.x);
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  let fitYs = null;
  if (line && Number.isFinite(line.slope) && Number.isFinite(line.intercept)) {
    fitYs = xs.map((x) => (line.logSpace ? 10 ** (line.slope * Math.log10(x) + line.intercept) : line.slope * x + line.intercept));
  }
  const scale = (log) => (log ? { distr: 3, log: 10, time: false } : { time: false });
  const tip = h('div', { class: 'sc-tip', hidden: true });
  const ring = h('div', { class: 'sc-ring', hidden: true });
  const fmtX = fx || ((v) => (logX ? si(v) : num(v, 2)));
  const fmtY = fy || ((v) => (logY ? si(v) : num(v, 2)));
  const dpr = () => window.devicePixelRatio || 1;
  const opts = {
    width: Math.max(el.clientWidth, 280), height: sH(el.clientWidth),
    cursor: { x: false, y: false, drag: { x: false, y: false }, points: { show: false } },
    legend: { show: false },
    select: { show: false },
    scales: { x: { ...scale(logX), range: logX ? undefined : padRange }, y: { ...scale(logY), range: logY ? undefined : padRange } },
    axes: [
      { ...axisBase(t), label: xlabel, labelFont: `12px ${SANS}`, labelSize: 20, stroke: t.text, ...(logX ? { splits: logSplits } : {}), values: (u, v) => v.map((x) => (logX ? si(x) : num(x, 2))), size: 44 },
      { ...axisBase(t), label: ylabel, labelFont: `12px ${SANS}`, labelSize: 20, stroke: t.text, ...(logY ? { splits: logSplits } : {}), values: (u, v) => v.map((x) => (logY ? si(x) : num(x, 2))), size: 56 },
    ],
    series: [
      {},
      { label: 'Countries', stroke: t.accent, paths: () => null, points: { show: true, size: 9, fill: t.accent, stroke: t.accent, width: 1 } },
      ...(fitYs ? [{ label: 'Fit', stroke: t.text, width: 1.5, dash: [6, 4], points: { show: false } }] : []),
    ],
    hooks: {
      draw: [(u) => {
        const { ctx } = u; const d = dpr();
        ctx.save();
        if (zeroLines) {
          ctx.strokeStyle = t.axis; ctx.lineWidth = 1;
          const x0 = u.valToPos(0, 'x', true), y0 = u.valToPos(0, 'y', true);
          if (x0 >= u.bbox.left && x0 <= u.bbox.left + u.bbox.width) { ctx.beginPath(); ctx.moveTo(x0, u.bbox.top); ctx.lineTo(x0, u.bbox.top + u.bbox.height); ctx.stroke(); }
          if (y0 >= u.bbox.top && y0 <= u.bbox.top + u.bbox.height) { ctx.beginPath(); ctx.moveTo(u.bbox.left, y0); ctx.lineTo(u.bbox.left + u.bbox.width, y0); ctx.stroke(); }
        }
        ctx.font = `600 ${11.5 * d}px ${MONO}`; ctx.textBaseline = 'alphabetic';
        const pos = pts.map((p) => [u.valToPos(p.x, 'x', true), u.valToPos(p.y, 'y', true)]);
        pos.forEach(([px, py], i) => {
          if (hold?.has(pts[i].iso3)) { ctx.strokeStyle = t.text; ctx.lineWidth = 1.5 * d; ctx.beginPath(); ctx.arc(px, py, 8 * d, 0, 2 * Math.PI); ctx.stroke(); }
        });
        // Residual: distance from the fitted line, or from the cloud's centre when there is no fit.
        const cx = pos.reduce((a, q) => a + q[0], 0) / (pos.length || 1), cy = pos.reduce((a, q) => a + q[1], 0) / (pos.length || 1);
        const resid = pos.map(([px, py], i) => (fitYs ? Math.abs(py - u.valToPos(fitYs[i], 'y', true)) : Math.hypot(px - cx, py - cy)));
        // Held-out countries first, then the largest residuals; skip any label whose box overlaps one already placed.
        const order = pts.map((p, i) => i).sort((a, b) => (hold?.has(pts[b].iso3) ? 1 : 0) - (hold?.has(pts[a].iso3) ? 1 : 0) || resid[b] - resid[a]);
        const narrow = el.clientWidth < 520, maxLabels = narrow ? 8 : Infinity;
        // Every dot and held-out ring is an obstacle, so a label never sits on a mark. Try NE, NW, SE, SW; if all four
        // collide, drop the label (the hover tip names it).
        const placed = []; const lh = 12 * d, pad = 2 * d;
        const marks = pos.map(([px, py], i) => [px, py, (hold?.has(pts[i].iso3) ? 9.5 : 5.5) * d]);
        // The fitted line is an obstacle too: sample it every 5px as small marks.
        if (fitYs) for (let k = 1; k < pts.length; k++) {
          const x1 = pos[k - 1][0], y1 = u.valToPos(fitYs[k - 1], 'y', true), x2 = pos[k][0], y2 = u.valToPos(fitYs[k], 'y', true);
          const steps = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / (5 * d)));
          for (let q = 0; q <= steps; q++) marks.push([x1 + ((x2 - x1) * q) / steps, y1 + ((y2 - y1) * q) / steps, 2.5 * d]);
        }
        const hitsMark = (bx) => marks.some(([mx, my, r]) => {
          const nx = Math.max(bx[0], Math.min(mx, bx[2])), ny = Math.max(bx[1], Math.min(my, bx[3]));
          return (nx - mx) ** 2 + (ny - my) ** 2 < r * r;
        });
        const left = u.bbox.left, rightEdge = u.bbox.left + u.bbox.width;
        ctx.fillStyle = t.text;
        for (const i of order) {
          if (placed.length >= maxLabels) break;
          const label = pts[i].iso3 || ''; if (!label) continue;
          const [px, py] = pos[i], w = ctx.measureText(label).width;
          const tries = [[9 * d, -7 * d], [-9 * d - w, -7 * d], [9 * d, 5 * d + lh], [-9 * d - w, 5 * d + lh]]; // NE, NW, SE, SW
          for (const [ox, oy] of tries) {
            const x = px + ox, y = py + oy, box = [x - pad, y - lh, x + w + pad, y + pad];
            if (box[0] < left || box[2] > rightEdge) continue;
            if (hitsMark(box) || placed.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue;
            placed.push(box);
            ctx.textAlign = 'left';
            ctx.fillText(label, x, y);
            break;
          }
        }
        ctx.restore();
      }],
      ready: [(u) => {
        u.over.append(tip, ring);
        const near = (e) => {
          const r = u.over.getBoundingClientRect();
          const mx = e.clientX - r.left, my = e.clientY - r.top;
          let best = -1, bd = 22 * 22;
          for (let i = 0; i < pts.length; i++) {
            const dx = u.valToPos(pts[i].x, 'x') - mx, dy = u.valToPos(pts[i].y, 'y') - my;
            const d = dx * dx + dy * dy;
            if (d < bd) { bd = d; best = i; }
          }
          return best;
        };
        const show = (i) => {
          if (i < 0) { tip.hidden = ring.hidden = true; return; }
          const p = pts[i], px = u.valToPos(p.x, 'x'), py = u.valToPos(p.y, 'y');
          tip.replaceChildren(h('b', { text: p.name || p.iso3 }), ...(p.tip || [`${xlabel}: ${fmtX(p.x)}`, `${ylabel}: ${fmtY(p.y)}`]).flatMap((r) => [h('br'), r]));
          tip.hidden = ring.hidden = false;
          const w = tip.offsetWidth;
          tip.style.left = Math.max(0, Math.min(px + 12, u.over.clientWidth - w)) + 'px';
          tip.style.top = Math.max(py - tip.offsetHeight - 10, 0) + 'px';
          ring.style.left = px + 'px'; ring.style.top = py + 'px';
        };
        u.over.addEventListener('mousemove', (e) => show(near(e)));
        u.over.addEventListener('mouseleave', () => show(-1));
        u.over.addEventListener('click', (e) => show(near(e)));
      }],
    },
  };
  const data = [xs, ys, ...(fitYs ? [fitYs] : [])];
  const u = new uPlot(opts, data, el); // eslint-disable-line no-undef
  const ro = fit(el, u, sH);
  document.fonts?.ready.then(() => { if (u.root.isConnected) u.redraw(true, true); });
  return { u, destroy() { ro.disconnect(); u.destroy(); } };
}
function sH(w) { return w < 520 ? 300 : 380; }

// Heuristic: are raw values suitable for a log axis (all strictly positive)?
export function allPositive(points) { return points.length > 0 && points.every((p) => p.x > 0 && p.y > 0); }

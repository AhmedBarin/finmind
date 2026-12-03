/* Shared helpers, icons, chart, overlays, palette and theme. Exposed on window.FM. */
(function () {
'use strict';
const FM = window.FM = window.FM || {};
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const num = v => (v === null || v === undefined || v === '' || Number.isNaN(+v)) ? null : +v;
const f2 = n => num(n) === null ? '—' : (+n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const f1 = n => num(n) === null ? '—' : (+n).toFixed(1);
const f0 = n => num(n) === null ? '—' : Math.round(+n).toLocaleString('en-US');
const pct = n => num(n) === null ? '—' : (n >= 0 ? '▲ ' : '▼ ') + Math.abs(n).toFixed(2) + '%';
const dcls = n => num(n) === null ? '' : n >= 0 ? 'pos' : 'neg';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/* Dates from the API are ISO strings: "2026-12-03" or full timestamps. */
const toDate = v => { if (!v) return null; if (v instanceof Date) return v; const s = String(v); return new Date(s.length === 10 ? s + 'T00:00:00Z' : s); };
const fd = v => { const d = toDate(v); return d ? String(d.getUTCDate()).padStart(2, '0') + ' ' + MON[d.getUTCMonth()] : '—'; };
const fdy = v => { const d = toDate(v); return d ? fd(d) + ' ' + d.getUTCFullYear() : '—'; };
const fdt = v => { const d = toDate(v); if (!d) return '—'; return `${String(d.getDate()).padStart(2, '0')} ${MON[d.getMonth()]} ${d.getFullYear()}, ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };
const ago = v => { const d = toDate(v); if (!d) return '—'; const s = (Date.now() - d) / 1000; if (s < 90) return 'just now'; if (s < 3600) return Math.round(s / 60) + ' min ago'; if (s < 86400) return Math.round(s / 3600) + ' h ago'; return Math.round(s / 86400) + ' days ago'; };
const titleCase = s => String(s || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
const sentence = s => { s = String(s || '').replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); };
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => { const r = Math.random() * 16 | 0; return (c === 'x' ? r : (r & 3 | 8)).toString(16); }));

/* ---------- icons ---------- */
const IC={
 home:'<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="5" rx="2"/><rect x="13" y="10" width="8" height="11" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/>',
 recs:'<path d="M12 3v4m0 10v4M3 12h4m10 0h4"/><circle cx="12" cy="12" r="4"/>',
 asst:'<path d="M12 3 13.8 9.2 20 11l-6.2 1.8L12 19l-1.8-6.2L4 11l6.2-1.8L12 3Z"/>',
 markets:'<path d="M4 19V5m0 14h16"/><path d="m7 15 3-4 3 2 5-7"/>',
 news:'<path d="M5 4h12a2 2 0 0 1 2 2v14H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z"/><path d="M7 8h8M7 12h10M7 16h6"/>',
 bell:'<path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
 user:'<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.7-3.4 3.1-5 7-5s6.3 1.6 7 5"/>',
 chat:'<path d="M4 5h16v11H9l-5 4V5Z"/><path d="M8 9h8M8 12h5"/>',
 sliders:'<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
 admin:'<path d="M12 3 4 6v6c0 4.5 3.4 8 8 9 4.6-1 8-4.5 8-9V6l-8-3Z"/><path d="m9 12 2 2 4-4"/>',
 pin:'<path d="M9 3h6l-1 7 3 3H7l3-3-1-7ZM12 13v8"/>',
 lock:'<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
 info:'<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/>',
 check:'<path d="m5 12 5 5L20 7"/>',
 arrowL:'<path d="M15 6l-6 6 6 6"/>',
 arrowR:'<path d="M9 6l6 6-6 6"/>',
 refresh:'<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
 star:'<path d="m12 3 2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.4 6.7 19.4l1.2-6L3.4 9.3l6-.7L12 3Z"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 search:'<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 5 5"/>',
 thumbUp:'<path d="M7 11v9H4v-9h3Zm0 0 4-7a2 2 0 0 1 3 2l-1 5h5a2 2 0 0 1 2 2.3l-1.2 6A2 2 0 0 1 16.8 21H7"/>',
 thumbDn:'<path d="M17 13V4h3v9h-3Zm0 0-4 7a2 2 0 0 1-3-2l1-5H6a2 2 0 0 1-2-2.3l1.2-6A2 2 0 0 1 7.2 3H17"/>',
 out:'<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>',
 more:'<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
 db:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
 x:'<path d="M6 6l12 12M18 6 6 18"/>',
 edit:'<path d="M4 20h4L19 9l-4-4L4 16v4Z"/>',
 trash:'<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>'
};
const ic=(k,cls='i')=>`<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${IC[k]}</svg>`;
const LOGO=`<svg viewBox="8 4 84 92" width="24" height="28" aria-hidden="true" style="flex:none"><clipPath id="fmc"><rect y="8" width="100" height="84"/></clipPath><rect x="14" y="8" width="12" height="84" fill="#f3f2ef"/><path clip-path="url(#fmc)" d="M20 20 L50 64 L80 20" fill="none" stroke="#f3f2ef" stroke-width="12" stroke-miterlimit="10"/><rect x="74" y="8" width="12" height="64" fill="#8da4d0"/></svg>`;
const wordmark=(c='#f3f2ef',h=18)=>`<svg class="wm" viewBox="0 0 353 80" height="${h}" aria-label="FinMind"><g style="fill:${c}"><rect x="0" y="0" width="11" height="80"/><rect x="0" y="0" width="46" height="11"/><rect x="0" y="34" width="37" height="11"/><rect x="55" y="24" width="11" height="56"/><rect x="77" y="24" width="11" height="56"/><rect x="133" y="0" width="11" height="80"/><rect x="198" y="0" width="11" height="80"/><rect x="220" y="24" width="11" height="56"/><rect x="242" y="24" width="11" height="56"/><rect x="342" y="0" width="11" height="80"/></g><rect x="55" y="2" width="11" height="11" fill="#8da4d0"/><rect x="220" y="2" width="11" height="11" fill="#8da4d0"/><g fill="none" style="stroke:${c}" stroke-width="11"><path d="M82.5 80 V46.5 A17 17 0 0 1 116.5 46.5 V80"/><path d="M138.5 9 L171 66 L203.5 9" stroke-miterlimit="10"/><path d="M247.5 80 V46.5 A17 17 0 0 1 281.5 46.5 V80"/><circle cx="325" cy="52" r="22.5"/></g></svg>`;
const LOGO_INK=`<svg viewBox="8 4 84 92" width="24" height="28" aria-hidden="true" style="flex:none"><clipPath id="fmc2"><rect y="8" width="100" height="84"/></clipPath><rect x="14" y="8" width="12" height="84" style="fill:var(--ink)"/><path clip-path="url(#fmc2)" d="M20 20 L50 64 L80 20" fill="none" style="stroke:var(--ink)" stroke-width="12" stroke-miterlimit="10"/><rect x="74" y="8" width="12" height="64" fill="#8da4d0"/></svg>`;

/* ---------- small renderers ---------- */
function spark(data, cls, h = 40) {
  data = (data || []).filter(v => num(v) !== null);
  if (data.length < 2) return `<svg class="spark" style="height:${h}px" viewBox="0 0 120 ${h}" aria-hidden="true"></svg>`;
  const w = 120, mn = Math.min(...data), mx = Math.max(...data), sp = mx - mn || 1;
  const p = data.map((v, i) => `${(i / (data.length - 1) * w).toFixed(1)},${(h - 3 - (v - mn) / sp * (h - 6)).toFixed(1)}`);
  const col = cls === 'neg' ? 'var(--neg)' : cls === 'pos' ? 'var(--pos)' : 'var(--muted)';
  return `<svg class="spark" style="height:${h}px" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><path d="M${p.join(' L')}" style="stroke:${col}" vector-effect="non-scaling-stroke"/></svg>`;
}
function ring(v, size = 64, stroke = 6, label = true) {
  v = Math.max(0, Math.min(100, Math.round(num(v) ?? 0)));
  const r = (size - stroke) / 2, c = 2 * Math.PI * r;
  return `<svg class="ring" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="Score ${v} of 100"><circle class="trk" cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke-width="${stroke}"/><circle class="val" cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke-width="${stroke}" stroke-dasharray="${c.toFixed(2)}" stroke-dashoffset="${(c * (1 - v / 100)).toFixed(2)}" transform="rotate(-90 ${size / 2} ${size / 2})"/>${label ? `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" style="font-size:${Math.round(size / 4)}px">${v}</text>` : ''}</svg>`;
}
const notice = (txt, cls = '') => `<div class="notice ${cls}">${ic('info')}<span>${txt}</span></div>`;
const NOT_ADVICE = 'Recommendations come from fixed technical and profile rules. They are information, not personal investment advice. Check the snapshot date before acting.';
function phead({ eyebrow, title, lead, actions = '', back }) { return `<header class="phead" data-anim="head"><div>${back ? `<a class="back" href="#${back[0]}">${ic('arrowL')}${back[1]}</a>` : ''}${eyebrow ? `<div class="eyebrow">${eyebrow}</div>` : ''}<h1 class="h1" id="page-title">${title}</h1>${lead ? `<p class="lead">${lead}</p>` : ''}</div>${actions ? `<div class="actions">${actions}</div>` : ''}</header>`; }
function tabs(base, items, cur) { return `<nav class="tabs" aria-label="Sections">${items.map(([sub, label, count]) => { const h = sub ? base + '-' + sub : base; return `<a class="tab" href="#${h}" ${sub === cur ? 'aria-current="page"' : ''}>${label}${count != null ? `<span class="count">${count}</span>` : ''}</a>`; }).join('')}</nav>`; }
function empty(icon, title, text, action = '') { return `<div class="empty"><div class="ic">${ic(icon)}</div><h3 class="h3">${title}</h3><p class="sub">${text}</p>${action}</div>`; }
function errorBox(err, retryLabel = 'Try again') {
  const status = err && err.status;
  const title = status === 503 ? 'This service isn’t available right now' : status === 0 ? 'Can’t reach the server' : 'Something went wrong';
  return `<div class="card errorbox"><h3 class="h3">${title}</h3><p class="sub">${esc(err && err.message || 'Unknown error')}</p>${status ? `<code>${esc(err.path || '')} · HTTP ${status}</code>` : ''}<button class="btn" data-act="reload">${ic('refresh')}${retryLabel}</button></div>`;
}
const skeleton = (h = 120) => `<div class="skel" style="height:${h}px"></div>`;
const MOTIF = `<svg class="motif" viewBox="8 4 84 92" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.2"><rect x="14" y="8" width="12" height="84"/><path d="M20 20 L50 64 L80 20"/><path d="M26 22 L50 57 L74 22"/><rect x="74" y="8" width="12" height="64" style="stroke:var(--accent)"/></svg>`;

/* ---------- chart: series = {dates:[iso], values:[number]} ---------- */
const RANGES = { '1W': 5, '1M': 22, '3M': 64, '1Y': 250 };
function nice(x) { const p = 10 ** Math.floor(Math.log10(x)), f = x / p; return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p; }
function setChart(host, series, range, label, animate) {
  if (!host) return;
  const n = RANGES[range] || 64;
  const dates = (series.dates || []).slice(-n), values = (series.values || []).slice(-n);
  host._cfg = { data: values, dates, label, full: series }; host._range = range;
  drawChart(host, animate);
  const d = host._cfg.data, ch = d.length > 1 ? (d[d.length - 1] / d[0] - 1) * 100 : null; const el = $('#' + host.id + '-chg');
  if (el) { el.className = 'delta ' + dcls(ch); el.textContent = ch === null ? '' : pct(ch) + ' over ' + range; }
  const seg = $(`.seg[data-chart="${host.id}"]`); if (seg) $$('button', seg).forEach(b => b.setAttribute('aria-pressed', b.dataset.range === range));
}
function drawChart(host, animate) {
  const cfg = host._cfg; if (!cfg) return; const W = host.clientWidth; if (!W) return; host.classList.remove('on'); const H = host.clientHeight || 300;
  const { data, dates } = cfg, n = data.length, pad = { l: 2, r: 64, t: 14, b: 30 };
  if (n < 2) { host.innerHTML = `<div class="empty" style="height:100%;justify-content:center"><p class="sub">Not enough price history to draw a chart.</p></div>`; return; }
  const mn = Math.min(...data), mx = Math.max(...data), sp = (mx - mn) || mx * .01 || 1, lo = mn - sp * .12, hi = mx + sp * .12;
  const step = nice((hi - lo) / 3), ticks = []; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
  const X = i => pad.l + i * (W - pad.l - pad.r) / (n - 1), Y = v => pad.t + (hi - v) / (hi - lo) * (H - pad.t - pad.b);
  const line = 'M' + data.map((v, i) => X(i).toFixed(1) + ' ' + Y(v).toFixed(1)).join(' L');
  const area = line + ` L${X(n - 1).toFixed(1)} ${H - pad.b} L${X(0).toFixed(1)} ${H - pad.b} Z`;
  const gid = 'g-' + host.id, dec = step < 1 ? 2 : 0;
  const xi = [0, Math.round((n - 1) / 3), Math.round(2 * (n - 1) / 3), n - 1];
  let s = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(cfg.label)}"><defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:var(--accent);stop-opacity:.22"/><stop offset="1" style="stop-color:var(--accent);stop-opacity:0"/></linearGradient></defs>`;
  ticks.forEach(v => { const y = Y(v).toFixed(1); s += `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y}" y2="${y}"/><text x="${W - pad.r + 12}" y="${y}" dominant-baseline="central">${v.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec })}</text>`; });
  xi.forEach((i, k) => { s += `<text x="${X(i).toFixed(1)}" y="${H - 6}" text-anchor="${k === 0 ? 'start' : k === 3 ? 'end' : 'middle'}">${fd(dates[i])}</text>`; });
  s += `<path d="${area}" style="fill:url(#${gid})"/><path class="ln${animate && !reduce ? ' draw' : ''}" pathLength="1" d="${line}"/>`;
  const ex = X(n - 1), ey = Y(data[n - 1]), lt = f2(data[n - 1]), tw = lt.length * 7.4 + 14;
  s += `<rect class="halo" x="${ex - 9}" y="${ey - 9}" width="18" height="18" rx="5"/><rect class="end" x="${ex - 4.5}" y="${ey - 4.5}" width="9" height="9" rx="2"/>`;
  s += `<g class="ptag"><rect x="${W - pad.r + 6}" y="${ey - 11}" width="${tw}" height="22" rx="6"/><text x="${W - pad.r + 13}" y="${ey}" dominant-baseline="central">${lt}</text></g>`;
  s += `<g class="hover"><line class="xh" x1="0" x2="0" y1="${pad.t}" y2="${H - pad.b}"/><circle class="xd" r="5.5" cx="0" cy="0"/></g></svg><div class="tip"></div>`;
  host.innerHTML = s;
  const svg = host.querySelector('svg'), g = host.querySelector('.hover'), xh = g.querySelector('line'), xd = g.querySelector('circle'), tip = host.querySelector('.tip');
  const move = e => { const r = host.getBoundingClientRect(); let i = Math.round((e.clientX - r.left - pad.l) / (W - pad.l - pad.r) * (n - 1)); i = Math.max(0, Math.min(n - 1, i));
    const x = X(i), y = Y(data[i]); xh.setAttribute('x1', x); xh.setAttribute('x2', x); xd.setAttribute('cx', x); xd.setAttribute('cy', y);
    tip.innerHTML = `${fdy(dates[i])} · <b>${f2(data[i])}</b>`; const tw2 = tip.offsetWidth; tip.style.left = Math.max(0, Math.min(W - tw2, x - tw2 / 2)) + 'px'; host.classList.add('on'); };
  svg.addEventListener('pointermove', move); svg.addEventListener('pointerdown', move); svg.addEventListener('pointerleave', () => host.classList.remove('on'));
}
const ro = new ResizeObserver(es => es.forEach(e => { const h = e.target; cancelAnimationFrame(h._raf); h._raf = requestAnimationFrame(() => drawChart(h, false)); }));
const rangeSeg = id => `<div class="seg" data-chart="${id}" role="group" aria-label="Chart range">${Object.keys(RANGES).map(r => `<button data-range="${r}" aria-pressed="false">${r}</button>`).join('')}</div>`;
document.addEventListener('click', e => { const b = e.target.closest('.seg[data-chart] button'); if (!b) return; const host = $('#' + b.parentElement.dataset.chart); if (host && host._cfg) setChart(host, host._cfg.full, b.dataset.range, host._cfg.label, true); });
function mountCharts() { $$('.chart').forEach(h => ro.observe(h)); }

/* ---------- overlays ---------- */
let lastFocus = null;
function openDrawer(title, html, after) { lastFocus = document.activeElement; $('#drawer-title').textContent = title; $('#drawer-body').innerHTML = html; $('#drawer').classList.add('open'); $('#scrim').classList.add('open'); $('#drawer-body').scrollTop = 0; setTimeout(() => $('#drawer-close').focus(), 60); after && after(); }
function closeDrawer() { if (!$('#drawer').classList.contains('open')) return; $('#drawer').classList.remove('open'); if (!$('#palette').classList.contains('open') && !$('#modal').classList.contains('open')) $('#scrim').classList.remove('open'); lastFocus && lastFocus.focus && lastFocus.focus(); }
let modalOk = null;
function confirmModal(title, text, okLabel, fn, { danger = true } = {}) { $('#modal-ok').className = danger ? 'btn danger fill' : 'btn primary'; $('#modal-title').textContent = title; $('#modal-text').textContent = text; $('#modal-ok').textContent = okLabel; modalOk = fn; $('#modal').classList.add('open'); $('#scrim').classList.add('open'); setTimeout(() => $('#modal-cancel').focus(), 40); }
function closeModal() { $('#modal').classList.remove('open'); if (!$('#drawer').classList.contains('open')) $('#scrim').classList.remove('open'); }
$('#modal-cancel').addEventListener('click', closeModal);
$('#modal-ok').addEventListener('click', () => { const f = modalOk; closeModal(); f && f(); });
$('#drawer-close').addEventListener('click', closeDrawer);
$('#scrim').addEventListener('click', () => { closeModal(); closeDrawer(); closePal(); });
let tt; function toast(m) { const t = $('#toast'); t.textContent = m; t.classList.add('show'); clearTimeout(tt); tt = setTimeout(() => t.classList.remove('show'), 3600); }
/* Run an async action while a button shows it is busy. */
async function busy(btn, fn) { if (btn) { btn.setAttribute('aria-busy', 'true'); btn.disabled = true; } try { return await fn(); } finally { if (btn && btn.isConnected) { btn.removeAttribute('aria-busy'); btn.disabled = false; } } }

/* ---------- palette ---------- */
let palSel = 0, palItems = [], palSource = () => [];
function renderPal() { const q = $('#pal-input').value.trim().toLowerCase(); palItems = palSource().filter(p => p.label.toLowerCase().includes(q)).slice(0, 60); palSel = Math.min(palSel, Math.max(0, palItems.length - 1));
  let html = '', g = ''; palItems.forEach((p, i) => { if (p.g !== g) { g = p.g; html += `<li class="grp" role="presentation">${g}</li>`; } html += `<li role="option" data-i="${i}" aria-selected="${i === palSel}"><span>${esc(p.label)}</span><span class="meta num">${esc(p.hint || '')}</span></li>`; });
  $('#pal-list').innerHTML = html || '<li class="grp">No matches</li>'; const s = $('#pal-list [aria-selected="true"]'); s && s.scrollIntoView({ block: 'nearest' }); }
function openPal() { if ($('#app').dataset.shell !== 'app') return; $('#pal-input').value = ''; palSel = 0; renderPal(); $('#palette').classList.add('open'); $('#scrim').classList.add('open'); setTimeout(() => $('#pal-input').focus(), 30); }
function closePal() { $('#palette').classList.remove('open'); if (!$('#drawer').classList.contains('open') && !$('#modal').classList.contains('open')) $('#scrim').classList.remove('open'); }
$('#cmd-open').addEventListener('click', openPal);
$('#pal-input').addEventListener('input', () => { palSel = 0; renderPal(); });
$('#pal-input').addEventListener('keydown', e => { if (e.key === 'ArrowDown') { e.preventDefault(); palSel = Math.min(palSel + 1, palItems.length - 1); renderPal(); } else if (e.key === 'ArrowUp') { e.preventDefault(); palSel = Math.max(palSel - 1, 0); renderPal(); } else if (e.key === 'Enter' && palItems[palSel]) { closePal(); palItems[palSel].run(); } });
$('#pal-list').addEventListener('click', e => { const li = e.target.closest('[data-i]'); if (li) { closePal(); palItems[li.dataset.i].run(); } });
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('#palette').classList.contains('open') ? closePal() : openPal(); }
  else if (e.key === 'Escape') { closePal(); closeDrawer(); closeModal(); closeMenus(); } });
if (/Mac|iPhone|iPad/.test(navigator.platform)) $('#kbd').textContent = '⌘K';

/* ---------- menus ---------- */
function closeMenus() { $$('.menu').forEach(m => m.hidden = true); $$('[aria-haspopup]').forEach(b => b.setAttribute('aria-expanded', 'false')); }
function toggleMenu(btn, menu) { const open = menu.hidden; closeMenus(); menu.hidden = !open; btn.setAttribute('aria-expanded', open); }
document.addEventListener('click', e => { if (!e.target.closest('.menu') && !e.target.closest('[aria-haspopup]')) closeMenus(); else if (e.target.closest('.menu a,.menu button')) setTimeout(closeMenus, 0); });

/* ---------- theme ---------- */
const MOON = '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z"/>', SUN = '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>';
let themeMode = 'system';
function isDark() { const t = document.documentElement.getAttribute('data-theme'); return t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches; }
function syncThemeSeg() { $$('#theme-seg button').forEach(b => b.setAttribute('aria-pressed', b.dataset.theme === themeMode)); $('#theme-ic').innerHTML = isDark() ? SUN : MOON; }
function applyTheme(m) { themeMode = m; const r = document.documentElement; if (m === 'system') r.removeAttribute('data-theme'); else r.setAttribute('data-theme', m); try { localStorage.setItem('fm-theme', m); } catch (e) { } syncThemeSeg(); }
$('#theme-btn').addEventListener('click', () => applyTheme(isDark() ? 'light' : 'dark'));
document.addEventListener('click', e => { const b = e.target.closest('#theme-seg [data-theme]'); if (b) applyTheme(b.dataset.theme); });
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', syncThemeSeg);
{ let saved = 'system'; try { saved = localStorage.getItem('fm-theme') || 'system'; } catch (e) { } applyTheme(saved); }

Object.assign(FM, {
  $, $$, reduce, num, f2, f1, f0, pct, dcls, esc, toDate, fd, fdy, fdt, ago, titleCase, sentence, uuid,
  IC, ic, LOGO, LOGO_INK, wordmark, spark, ring, notice, NOT_ADVICE, phead, tabs, empty, errorBox, skeleton, MOTIF,
  RANGES, setChart, drawChart, rangeSeg, mountCharts,
  openDrawer, closeDrawer, confirmModal, closeModal, toast, busy,
  openPal, closePal, setPaletteSource(fn) { palSource = fn; },
  closeMenus, toggleMenu, isDark, syncThemeSeg, applyTheme,
  V: {},
});
})();

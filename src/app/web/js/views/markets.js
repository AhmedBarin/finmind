/* Markets table and the stock page (overview, technicals, snapshots, news, ask). */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, $$, esc, ic, f0, f1, f2, pct, dcls, phead, tabs, empty, notice, toast, spark, rangeSeg, setChart, V, NOT_ADVICE } = FM;

let mkQ = '', mkSec = 'All';
const freshness = s => s.sessions_behind == null ? ['No data', 'warn'] : s.sessions_behind === 0 ? ['Fresh', 'pos'] : s.sessions_behind === 1 ? ['1 session behind', 'warn'] : [`Stale · ${s.sessions_behind} sessions`, 'warn'];

V.markets = async () => {
  const P = FM.S.profile; if (!P) return FM.lockedPage('Markets');
  const [m, evs] = await Promise.all([FM.market(), FM.evaluations().catch(() => null)]);
  const rows = m.stocks.filter(s => (mkSec === 'All' || s.sector === mkSec) && (s.symbol + ' ' + (s.name_en || '')).toLowerCase().includes(mkQ.toLowerCase()));
  const secs = ['All', ...new Set(m.stocks.map(s => s.sector).filter(Boolean))].sort((a, b) => a === 'All' ? -1 : b === 'All' ? 1 : a.localeCompare(b));
  const idx = m.index.values, ich = idx.length > 1 ? (idx[idx.length - 1] / idx[idx.length - 2] - 1) * 100 : null;
  const adv = m.stocks.filter(s => s.change_pct > 0).length, dec = m.stocks.filter(s => s.change_pct < 0).length;
  const fresh = m.stocks.filter(s => s.sessions_behind === 0).length;
  return { crumbs: ['Markets'], html: `${phead({ eyebrow: `EGX30 universe · close ${FM.fdy(m.as_of)}`, title: 'Markets', lead: 'The stocks FinMind tracks, with the freshness of each one’s data and today’s result for your profile.' })}
 <div class="stats">
  <div><div class="row between"><span class="lbl">Universe index</span><span class="delta ${dcls(ich)}">${pct(ich)}</span></div><div class="big" style="margin:12px 0 10px">${f2(idx[idx.length - 1])}</div>${spark(idx.slice(-40), dcls(ich), 44)}</div>
  <div><div class="lbl">Advancers · decliners</div><div class="big" style="margin:12px 0 10px">${adv}<small>up</small> ${dec}<small>down</small></div><div class="meta">On the last session, of ${m.count} tickers</div></div>
  <div><div class="lbl">Data freshness</div><div class="big" style="margin:12px 0 10px">${fresh}<small>of ${m.count} fresh</small></div><div class="meta">${m.stocks.filter(s => s.sessions_behind > 0).map(s => s.symbol).join(', ') || 'Every ticker has the latest close'}</div></div>
 </div>
 <section class="surface-main" style="padding:32px"><div class="row between wrap" style="gap:16px;margin-bottom:20px"><div class="field" style="flex:1;max-width:360px"><label for="mk-q" class="flabel" hidden>Search</label><input class="input" id="mk-q" placeholder="Search ticker or company" value="${esc(mkQ)}"></div>
  <div class="field"><label for="mk-sec" hidden>Sector</label><select class="select" id="mk-sec" style="width:auto">${secs.map(x => `<option ${x === mkSec ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></div></div>
  <div class="tablewrap"><table class="tbl"><thead><tr><th>Stock</th><th class="hide-m">Sector</th><th class="r">Last</th><th class="r">Change</th><th class="hide-m">60 days</th><th>Data</th><th>Your result</th></tr></thead><tbody>${rows.map(s => { const fr = freshness(s), ev = evs && evs[s.symbol]; return `<tr class="clickrow" data-href="stock-${s.symbol}"><td><span class="ticker">${s.symbol}</span><div class="meta">${esc(s.name_en || '')}</div></td><td class="hide-m wrap">${esc(s.sector || '—')}</td><td class="r">${f2(s.last_close)}</td><td class="r"><span class="delta ${s.sessions_behind ? '' : dcls(s.change_pct)}">${s.sessions_behind ? '—' : pct(s.change_pct)}</span></td><td class="hide-m" style="width:140px">${spark(s.closes, s.sessions_behind ? '' : dcls(s.change_pct), 32)}</td><td><span class="row" style="gap:8px"><i class="dot ${fr[1]}"></i>${fr[0]}</span></td><td>${ev ? FM.decPill(ev.result.decision) : '—'}</td></tr>`; }).join('') || `<tr><td colspan="7">${empty('search', 'No stocks match', 'Try another name or sector.')}</td></tr>`}</tbody></table></div></section>`,
  init() { const q = $('#mk-q'); q.addEventListener('input', () => { mkQ = q.value; clearTimeout(q._t); q._t = setTimeout(async () => { await FM.render(); const n = $('#mk-q'); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } }, 250); }); $('#mk-sec').addEventListener('change', e => { mkSec = e.target.value; FM.render(); }); } };
};

/* ---------- stock page ---------- */
let cmpA = null, cmpB = null, snapCache = null;
const daysAgo = n => { const d = new Date(); d.setDate(d.getDate() - n); return d.toISOString().slice(0, 10); };
function dedupeByDate(snaps) { const seen = new Set(); return snaps.filter(x => { if (seen.has(x.date)) return false; seen.add(x.date); return true; }); }

V.stock = async (sym, sub) => {
  const P = FM.S.profile; if (!P) return FM.lockedPage('Stock');
  const m = await FM.market(); sym = FM.symbolOf(sym || (m.stocks[0] || {}).symbol);
  const s = FM.stock(sym); if (!s) return { redirect: 'markets' };
  const t = FM.tickerOf(sym), evs = await FM.evaluations().catch(() => null), ev = evs && evs[sym];
  const watching = FM.watch.has(sym);
  const head = phead({ back: ['markets', 'Markets'], eyebrow: `${esc(s.sector || 'EGX')} · EGX · ${sym}`, title: esc(s.name_en || sym), actions: `<button class="btn ${watching ? 'on' : ''}" id="st-watch" data-k="${sym}">${ic('star')}${watching ? 'Watching' : 'Watch'}</button><a class="btn primary" href="#stock-${sym}-ask">${ic('asst')}Ask about ${sym}</a>` });
  const price = `<div class="row wrap" style="gap:18px;align-items:baseline;margin-top:-8px"><span class="display">${f2(s.last_close)}</span><span class="meta">EGP</span><span class="delta ${s.sessions_behind ? '' : dcls(s.change_pct)}" style="font-size:18px">${s.sessions_behind ? 'No close since ' + FM.fdy(s.last_price_date) : pct(s.change_pct) + ' on ' + FM.fd(s.last_price_date)}</span>${ev ? FM.decPill(ev.result.decision) : ''}</div>`;
  let body = '', after = null, snapCount = null;
  if (!sub) {
    const [pr, snap] = await Promise.all([API.technical.prices(t, { from: daysAgo(400), limit: 500 }), API.technical.latest(t).catch(() => null)]);
    const pts = (pr.prices || []).map(p => [p.date, +(p.adj_close ?? p.raw_close)]).filter(x => !Number.isNaN(x[1])).sort((a, b) => a[0] < b[0] ? -1 : 1);
    const series = { dates: pts.map(x => x[0]), values: pts.map(x => x[1]) };
    const r = ev && ev.result, ind = (snap && snap.indicators) || {};
    body = `<div class="g-stock">
  <section class="surface-main stack" style="gap:16px"><div class="row between wrap"><div><span class="meta">Closing price</span> <span class="delta" id="stc-chg" style="margin-inline-start:8px"></span></div>${rangeSeg('stc')}</div><div class="chart tall" id="stc"></div><div class="meta">End-of-day closes · ${pts.length} sessions stored · ${s.sessions_behind ? 'Stale since ' + FM.fdy(s.last_price_date) : 'Latest close ' + FM.fdy(s.last_price_date)}${snap ? ' · ' + esc(snap.config_version) : ''}</div></section>
  <section class="card stack" style="gap:20px"><div class="row between"><h2 class="h2">Today’s result</h2>${r ? FM.decPill(r.decision) : ''}</div>
   ${r ? (['BUY', 'WATCH', 'AVOID'].includes(r.decision) ? `<div class="row" style="gap:14px;align-items:baseline"><span class="display">${f0(r.setup_score)}</span><span class="meta">setup score<br>${esc(r.confidence)} confidence</span></div><ul class="why">${(r.what_would_change_it.length ? r.what_would_change_it : ['Every gate passed for your profile.']).slice(0, 3).map(w => `<li>${esc(w)}</li>`).join('')}</ul>` : `<p class="sub">${esc(FM.mainReason(ev))}</p>`) : '<p class="sub">No evaluation yet.</p>'}
   <a class="btn block" href="#rec-${sym}">Open the full record ${ic('arrowR')}</a></section></div>
  <div class="stats four">${[['RSI (14)', f1(snap && snap.rsi)], ['ADX (14)', f1(ind.adx14)], ['ATR percentile', ind.atr_pct_percentile_1y != null ? f0(ind.atr_pct_percentile_1y) + 'th' : '—'], ['Liquidity', ind.liquidity_rank_pct != null ? f0(ind.liquidity_rank_pct) + 'th pct' : '—']].map(([a, b]) => `<div><div class="lbl">${a}</div><div class="big">${b}</div></div>`).join('')}</div>
  ${notice(NOT_ADVICE)}`;
    after = () => setChart($('#stc'), series, '3M', `${sym} closing price`, true);
  } else if (sub === 'technicals') {
    let snap = null; try { snap = await API.technical.latest(t); } catch (e) { if (e.status !== 404) throw e; }
    if (!snap) body = `<div class="card">${empty('db', 'No snapshot yet', 'FinMind builds a snapshot after each successful end-of-day price fetch.')}</div>`;
    else {
      const fam = (snap.scores && snap.scores.family_scores) || {}, ind = snap.indicators || {}, valid = snap.data_quality_status === 'valid';
      body = `${valid ? '' : notice(`The newest snapshot (${FM.fdy(snap.date)}) is <b>${esc(snap.data_quality_status)}</b>${snap.quality_flags.length ? ': ' + esc(snap.quality_flags.join(', ')) : ''}. FinMind won’t use it for recommendations or alerts.`, 'warn')}
  <div class="stats four">${FM.FAMILIES.map(([k, n]) => { const sc = fam[k] && fam[k].score; return `<div><div class="lbl">${n}</div><div class="big">${sc != null ? f0(sc) : '—'}<small>/100</small></div><div class="meter" style="margin-top:14px"><i style="width:${sc || 0}%;background:${sc >= 55 ? 'var(--accent)' : 'var(--warn)'}"></i></div><div class="meta" style="margin-top:8px">${esc(FM.sentence((fam[k] && fam[k].state) || ''))}</div></div>`; }).join('')}</div>
  <div class="grid g2" style="align-items:start">
   <section class="plain"><div class="cardhead"><div><h2 class="h2">Indicators</h2><p class="meta">Stored values from the ${FM.fdy(snap.date)} snapshot</p></div></div><dl class="kv"><div><dt>Market regime</dt><dd>${esc(FM.sentence(snap.regime || '—'))}</dd></div><div><dt>Risk label</dt><dd>${esc(FM.sentence(snap.risk_label || '—'))}</dd></div><div><dt>RSI (14)</dt><dd>${f1(snap.rsi)}</dd></div><div><dt>ADX (14)</dt><dd>${f1(ind.adx14)}</dd></div><div><dt>SMA 20 / 50</dt><dd>${f2(snap.sma_20)} / ${f2(snap.sma_50)}</dd></div><div><dt>SMA 200</dt><dd>${f2(ind.sma200)}</dd></div><div><dt>ATR (14) · percentile</dt><dd>${f2(snap.atr)} · ${f0(ind.atr_pct_percentile_1y)}th</dd></div><div><dt>Liquidity percentile</dt><dd>${ind.liquidity_rank_pct != null ? f0(ind.liquidity_rank_pct) + 'th' : 'Not ranked'}</dd></div><div><dt>Support / resistance</dt><dd>${f2(ind.support)} / ${f2(ind.resistance)}</dd></div><div><dt>Setup score</dt><dd>${snap.setup_score != null ? f0(snap.setup_score) + '/100' : '—'}</dd></div></dl></section>
   <section class="plain"><div class="cardhead"><div><h2 class="h2">Provenance</h2><p class="meta">Where these numbers come from</p></div><span class="pill ${valid ? 'pos' : 'warn'}">${esc(FM.sentence(snap.data_quality_status))}</span></div><dl class="kv"><div><dt>Trading date</dt><dd>${FM.fdy(snap.date)}</dd></div><div><dt>Calculated</dt><dd>${FM.fdt(snap.calculated_at)}</dd></div><div><dt>Configuration</dt><dd>${esc(snap.config_version)}</dd></div><div><dt>Sessions used</dt><dd>${esc((snap.input_data && snap.input_data.calculation_window_sessions) || '—')}</dd></div><div><dt>Quality flags</dt><dd>${snap.quality_flags.length ? esc(snap.quality_flags.join(', ')) : 'None'}</dd></div><div><dt>Input hash</dt><dd style="font-family:monospace;font-size:12px">${esc(snap.input_hash.slice(0, 12))}…</dd></div></dl></section>
  </div>`;
    }
  } else if (sub === 'snapshots') {
    const h = await API.technical.history(t, { limit: 120 });
    const snaps = dedupeByDate(h.snapshots).slice(0, 20); snapCache = { t, snaps }; snapCount = snaps.length;
    const valid = snaps.filter(x => x.data_quality_status === 'valid');
    cmpA = valid.find(x => x.date === cmpA) ? cmpA : (valid[valid.length - 1] || {}).date; cmpB = valid.find(x => x.date === cmpB) ? cmpB : (valid[0] || {}).date;
    body = `<div class="grid g-side" style="align-items:start">
  <section class="plain"><div class="cardhead"><div><h2 class="h2">Snapshot history</h2><p class="meta">One row per trading day, newest first. Invalid days are kept and marked.</p></div></div>
   ${snaps.length ? `<div class="tablewrap"><table class="tbl"><thead><tr><th>Date</th><th class="r">Setup</th><th class="r hide-m">RSI</th><th class="hide-m">Regime</th><th>Status</th></tr></thead><tbody>${snaps.map(x => `<tr><td>${FM.fdy(x.date)}<div class="meta">${esc(x.config_version)}</div></td><td class="r">${x.setup_score != null ? f0(x.setup_score) : '—'}</td><td class="r hide-m">${f1(x.rsi)}</td><td class="hide-m">${esc(FM.sentence(x.regime || '—'))}</td><td>${x.data_quality_status === 'valid' ? '<span class="pill pos">Valid</span>' : `<span class="pill warn">${esc(FM.sentence(x.data_quality_status))}</span>`}</td></tr>`).join('')}</tbody></table></div>` : empty('db', 'No snapshots', 'No data for this stock yet.')}</section>
  <section class="card stack" style="gap:20px"><div><h2 class="h2">Compare two dates</h2><p class="meta">See what moved between snapshots.</p></div>
   ${valid.length > 1 ? `<div class="grid g2" style="gap:12px"><div class="field"><label for="cmp-a">From</label><select class="select" id="cmp-a">${valid.map(x => `<option value="${x.date}" ${x.date === cmpA ? 'selected' : ''}>${FM.fdy(x.date)}</option>`).join('')}</select></div><div class="field"><label for="cmp-b">To</label><select class="select" id="cmp-b">${valid.map(x => `<option value="${x.date}" ${x.date === cmpB ? 'selected' : ''}>${FM.fdy(x.date)}</option>`).join('')}</select></div></div><div id="cmp-out">${FM.skeleton(200)}</div>` : '<p class="sub">Needs at least two valid snapshots.</p>'}</section></div>`;
    after = () => { if (valid.length > 1) { loadCompare(t); ['cmp-a', 'cmp-b'].forEach(id => $('#' + id).addEventListener('change', () => { cmpA = $('#cmp-a').value; cmpB = $('#cmp-b').value; loadCompare(t); })); } };
  } else if (sub === 'news') {
    let res = null, err = null; try { res = await API.news.company(sym, { limit: 20 }); } catch (e) { err = e; }
    const arts = res ? res.data.articles : [];
    body = `<section class="plain">${err ? (err.status === 404 ? empty('news', 'No company match', `FinMind has no news company record for ${sym}.`) : FM.errorBox(err)) : arts.length ? `<div class="list">${arts.map(FM.newsRow).join('')}</div>` : empty('news', 'No linked news', `No permitted article is linked to ${sym}. Missing news is reported as missing, never guessed.`)}</section>`;
  } else if (sub === 'ask') {
    body = `<div class="grid g-side" style="align-items:start"><section class="card solid" style="display:flex;flex-direction:column;gap:16px;min-height:480px"><div class="row between"><div><h2 class="h2">Ask about ${sym}</h2><p class="meta">Stock Q&amp;A · answers only from stored data</p></div><span class="pill acc">Data as of ${FM.fd(s.last_price_date)}</span></div><div class="chat" id="sq-chat" style="flex:1"><div class="msg">Ask anything about ${sym}’s stored technical data. Every answer lists the facts it used.</div></div>
   <div class="chips">${[`What is ${sym}'s RSI?`, `What regime is ${sym} in?`, `Should I buy ${sym}?`].map(q => `<button class="chip" data-sq="${esc(q)}">${esc(q)}</button>`).join('')}</div>
   <form class="composer" id="sq-form" data-k="${sym}"><input class="input" id="sq-input" placeholder="Ask a question about ${sym}" aria-label="Question" maxlength="4000"><button class="btn primary">Ask</button></form></section>
   <aside class="stack">${notice('Stock Q&amp;A describes stored data. It doesn’t recommend. A buy or sell question is answered by pointing you to the recommendation result.')}</aside></div>`;
  }
  const newsTab = ['news', 'News'];
  const tb = tabs('stock-' + sym, [['', 'Overview'], ['technicals', 'Technicals'], ['snapshots', 'Snapshots', snapCount], newsTab, ['ask', 'Ask']], sub || '');
  return { crumbs: ['Markets', sym, sub ? sub[0].toUpperCase() + sub.slice(1) : 'Overview'], html: head + price + tb + body, init() { after && after(); } };
};
async function loadCompare(t) {
  const out = $('#cmp-out'); if (!out) return; out.innerHTML = FM.skeleton(200);
  try {
    const c = await API.technical.compare(t, cmpA, cmpB), a = c.first, b = c.second;
    if (!a || !b) { out.innerHTML = '<p class="sub">One of these dates has no snapshot.</p>'; return; }
    const fa = (a.scores && a.scores.family_scores) || {}, fb = (b.scores && b.scores.family_scores) || {};
    const rows = [['Close', a.indicators.close, b.indicators.close, 2], ['Setup score', a.setup_score, b.setup_score, 0], ['Trend', fa.trend && fa.trend.score, fb.trend && fb.trend.score, 0], ['Momentum', fa.momentum && fa.momentum.score, fb.momentum && fb.momentum.score, 0], ['Volume', fa.volume && fa.volume.score, fb.volume && fb.volume.score, 0], ['RSI (14)', a.rsi, b.rsi, 1], ['ADX (14)', a.indicators.adx14, b.indicators.adx14, 1], ['ATR percentile', a.indicators.atr_pct_percentile_1y, b.indicators.atr_pct_percentile_1y, 0]];
    const fx = (v, d) => v == null ? '—' : (+v).toFixed(d);
    out.innerHTML = `<table class="tbl diff"><thead><tr><th>Field</th><th class="r">${FM.fd(a.date)}</th><th class="r">${FM.fd(b.date)}</th><th class="r">Change</th></tr></thead><tbody>${rows.map(([n, x, y, d]) => { const dv = x != null && y != null ? y - x : null; return `<tr><td>${n}</td><td class="r">${fx(x, d)}</td><td class="r">${fx(y, d)}</td><td class="r"><span class="delta ${dv == null || Math.abs(dv) < 1e-9 ? '' : dcls(dv)}">${dv == null ? '—' : (dv > 0 ? '+' : dv < 0 ? '−' : '') + Math.abs(dv).toFixed(d)}</span></td></tr>`; }).join('')}<tr><td>Regime</td><td class="r">${esc(FM.sentence(a.regime || '—'))}</td><td class="r">${esc(FM.sentence(b.regime || '—'))}</td><td class="r">${a.regime === b.regime ? 'Same' : '<span class="pill acc">Changed</span>'}</td></tr></tbody></table>`;
  } catch (err) { out.innerHTML = `<p class="sub">${esc(err.message)}</p>`; }
}
document.addEventListener('click', e => {
  const w = e.target.closest('#st-watch'); if (w) { const added = FM.watch.toggle(w.dataset.k); FM.render(); toast(added ? `${w.dataset.k} added to your watchlist on this device` : `${w.dataset.k} removed from your watchlist`); }
  const q = e.target.closest('[data-sq]'); if (q) stockAsk(q.dataset.sq, $('#sq-form').dataset.k);
});
document.addEventListener('submit', e => { if (e.target.id !== 'sq-form') return; e.preventDefault(); const i = $('#sq-input'); if (i.value.trim()) { stockAsk(i.value.trim(), e.target.dataset.k); i.value = ''; } });
async function stockAsk(q, sym) {
  const box = $('#sq-chat'); box.insertAdjacentHTML('beforeend', `<div class="msg me">${esc(q)}</div><div class="msg" id="sq-typing"><span class="typing"><i></i><i></i><i></i></span></div>`); box.scrollTop = box.scrollHeight;
  let html;
  try {
    const x = await API.explain.question(q, [FM.tickerOf(sym)], /[؀-ۿ]/.test(q) ? 'ar' : 'en');
    html = FM.routedAnswer(x, sym);
  } catch (err) { html = `<div class="msg">${err.status === 503 ? 'Stock Q&amp;A needs the explanation agent (<code>GROQ_API_KEY</code>), which isn’t configured on this server.' : esc(err.message)}</div>`; }
  const t = $('#sq-typing'); t && t.remove(); box.insertAdjacentHTML('beforeend', html); box.scrollTop = box.scrollHeight;
}
/* Render a /explanations/question response (stock Q&A and/or a routed recommendation). */
FM.routedAnswer = (x, sym) => {
  const parts = [];
  if (x.clarification) parts.push(`<div class="msg">${esc(x.clarification)}</div>`);
  if (x.stock_qa) { const a = x.stock_qa; parts.push(`<div class="msg${/[؀-ۿ]/.test(a.answer) ? ' ar' : ''}">${esc(a.answer)}${a.facts && a.facts.length ? `<div class="cites">${a.facts.slice(0, 6).map(f => `<span>${esc(f.label)}: ${esc(f.value)}</span>`).join('')}</div>` : ''}${a.data_date ? `<span class="disc">Data as of ${FM.fdy(a.data_date)}</span>` : ''}</div>`); }
  (x.recommendations || []).forEach(ev => { const k = FM.symbolOf(ev.result.ticker); parts.push(`<div class="msg">The rule-based result for ${k} is ${FM.decPill(ev.result.decision)} (${esc(ev.result.confidence)} confidence). <a class="link" href="#rec-${k}">Open the record</a> to see why.</div>`); });
  if (x.recommendation_question && !(x.recommendations || []).length) parts.push(`<div class="msg">Stock Q&amp;A doesn’t recommend. ${sym ? `See the <a class="link" href="#rec-${sym}">recommendation record for ${sym}</a>.` : 'Open the stock’s recommendation record.'}</div>`);
  return parts.join('') || '<div class="msg">No answer was returned.</div>';
};
})();

/* Recommendations: For you, Evaluate a stock, History, and the per-stock audit page. */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, $$, esc, ic, f0, f1, f2, phead, tabs, empty, notice, toast, ring, spark, V, NOT_ADVICE, MOTIF } = FM;

FM.fbGiven = {};
const locked = name => ({ crumbs: [name], html: `${phead({ eyebrow: 'Locked', title: name, lead: 'This part of FinMind uses your confirmed profile.' })}<div class="card">${empty('lock', 'Confirm your profile first', 'Recommendations, markets and alerts depend on your risk band and exclusions. Finish the interview and confirm your profile to unlock them.', '<a class="btn primary" href="#interview">Continue the interview</a>')}</div>` });
FM.lockedPage = locked;

let recF = 'all', recView = 'cards', evalPick = null, evalShown = null;
const RESULT = ['BUY', 'WATCH', 'AVOID'];

V.recs = async (sub) => {
  const P = FM.S.profile; if (!P) return locked('Recommendations');
  const head = phead({ eyebrow: `Profile v${P.profile_version} · ${FM.RISK[P.risk_profile]}`, title: 'Recommendations', lead: 'Every EGX30 stock, checked against data quality, your exclusions, liquidity and risk band, and then its technical families.', actions: `<button class="btn" id="recs-run">${ic('refresh')}Run evaluation</button>` });
  const [mk, evs] = await Promise.all([FM.market(), FM.evaluations()]);
  const all = Object.values(evs).sort((a, b) => FM.DEC_ORDER[a.result.decision] - FM.DEC_ORDER[b.result.decision] || (b.result.setup_score || 0) - (a.result.setup_score || 0));
  const ok = all.filter(e => RESULT.includes(e.result.decision)), blocked = all.filter(e => !RESULT.includes(e.result.decision));
  const evaluatedAt = all.reduce((m, e) => e.created_at > m ? e.created_at : m, '');
  const t = tabs('recs', [['', 'For you', ok.length], ['evaluate', 'Evaluate a stock'], ['history', 'History']], sub || '');
  let body = '';
  if (!sub) {
    const ks = ok.filter(e => recF === 'all' || e.result.decision === recF);
    const first = FM.firstReveal && ok.find(e => e.result.decision === 'BUY');
    body = `${FM.firstReveal ? `<section class="card lime reveal" style="padding:36px"><div class="row between wrap" style="gap:24px"><div class="stack" style="gap:8px;max-width:640px"><div class="eyebrow" style="color:rgba(31,33,31,.6)">Profile v${P.profile_version} is active</div><h2 class="h1" style="font-size:30px">Your first recommendations are ready</h2><p>FinMind checked ${all.length} EGX30 stocks against your profile. ${ok.length} have a result, ${blocked.filter(e => e.result.decision === 'EXCLUDED').length} are blocked by your filters and ${blocked.filter(e => e.result.decision === 'NO_RECOMMENDATION').length} have no usable data.</p></div>${first ? `<a class="btn primary lg" href="#rec-${FM.symbolOf(first.result.ticker)}">See why ${FM.symbolOf(first.result.ticker)} ranks first ${ic('arrowR')}</a>` : ''}</div></section>` : ''}
  <div class="row between wrap" style="gap:16px"><div class="seg" id="recs-filter" role="group" aria-label="Filter by decision">${[['all', 'All'], ['BUY', 'Buy setup'], ['WATCH', 'Watch'], ['AVOID', 'Avoid']].map(([k, l]) => `<button data-f="${k}" aria-pressed="${recF === k}">${l}</button>`).join('')}</div>
   <div class="row" style="gap:12px"><span class="meta hide-m">Evaluated ${FM.fdt(evaluatedAt)}</span><div class="seg" id="recs-view" role="group" aria-label="Layout"><button data-v="cards" aria-pressed="${recView === 'cards'}">Cards</button><button data-v="table" aria-pressed="${recView === 'table'}">Table</button></div></div></div>
  ${recView === 'cards' ? `<div class="grid g3" id="recs-grid">${ks.map(FM.recCard).join('') || `<div class="card">${empty('search', 'No stocks match this filter', 'Try another decision.')}</div>`}</div>` :
    `<div class="plain"><div class="tablewrap"><table class="tbl"><thead><tr><th>Stock</th><th class="r">Last</th><th class="hide-m">60 days</th><th>Decision</th><th>Confidence</th><th class="r">Setup</th><th class="hide-m">Regime</th><th></th></tr></thead><tbody>${ks.map(e => { const r = e.result, sym = FM.symbolOf(r.ticker), s = FM.stock(sym) || {}; return `<tr class="clickrow" data-href="rec-${sym}"><td><span class="ticker">${sym}</span><div class="meta">${esc(FM.stockName(sym))}</div></td><td class="r">${f2(s.last_close)}</td><td class="hide-m" style="width:130px">${spark(s.closes, FM.dcls(s.change_pct), 32)}</td><td>${FM.decPill(r.decision)}</td><td>${esc(r.confidence)}</td><td class="r">${r.setup_score != null ? f0(r.setup_score) : '—'}</td><td class="hide-m">${esc(FM.sentence(r.regime || '—'))}</td><td class="r"><a class="btn sm" href="#rec-${sym}">Details</a></td></tr>`; }).join('')}</tbody></table></div></div>`}
  <section class="section"><div class="section-head"><div><h2 class="h2">Without a result</h2><p class="lead">These stocks stopped at a gate. FinMind shows why instead of hiding them.</p></div></div>
   <div class="plain"><div class="list">${blocked.map(e => { const sym = FM.symbolOf(e.result.ticker); return `<div class="li"><div class="row" style="gap:20px;min-width:0"><span class="ticker" style="width:52px">${sym}</span><div style="min-width:0"><b>${esc(FM.stockName(sym))}</b><div class="meta">${esc(FM.mainReason(e))}</div></div></div><div class="row" style="flex:none">${FM.decPill(e.result.decision)}<a class="btn sm hide-m" href="#rec-${sym}">Details</a></div></div>`; }).join('') || '<p class="sub">Every stock produced a result.</p>'}</div></div></section>
  ${notice(NOT_ADVICE)}`;
  } else if (sub === 'evaluate') {
    const syms = mk.stocks.map(s => s.symbol); evalPick = evalPick || syms[0];
    body = `<div class="grid g-side" style="align-items:start">
  <section class="card solid stack" style="gap:22px"><div><h2 class="h2">Evaluate one stock</h2><p class="meta">Runs the same gates against profile v${P.profile_version} and the newest snapshot. The result is saved to your history.</p></div>
   <div class="field"><label for="ev-pick">Stock</label><select class="select" id="ev-pick">${mk.stocks.map(s => `<option value="${s.symbol}" ${s.symbol === evalPick ? 'selected' : ''}>${s.symbol} · ${esc(s.name_en || '')}</option>`).join('')}</select></div>
   <button class="btn primary lg" id="ev-go">Evaluate</button></section>
  <section id="ev-out">${evalShown ? evalResult(evalShown) : `<div class="card">${empty('recs', 'Pick a stock and evaluate', 'The result shows every gate, the decision and its audit record.')}</div>`}</section></div>`;
  } else {
    const h = await API.recs.history({ limit: 200 });
    body = `<div class="plain"><div class="cardhead"><div><h2 class="h2">Evaluation history</h2><p class="meta">Every distinct result is logged with its snapshot date and configuration. Identical re-evaluations reuse the existing record.</p></div><span class="pill">${h.count} records</span></div>
  ${h.count ? `<div class="tablewrap"><table class="tbl"><thead><tr><th>Recorded</th><th>Stock</th><th>Decision</th><th>Confidence</th><th>Reason</th><th class="hide-m">Data date</th><th class="hide-m">Config</th><th></th></tr></thead><tbody>${h.recommendations.map(r => { const sym = FM.symbolOf(r.ticker); return `<tr class="clickrow" data-href="rec-${sym}"><td>${FM.fdt(r.created_at)}</td><td><span class="ticker">${sym}</span></td><td>${FM.decPill(r.decision)}</td><td>${esc(r.confidence)}</td><td style="white-space:normal;min-width:220px" class="meta">${esc(r.blockers.length ? r.blockers.map(FM.reasonText).join(' ') : 'Every gate passed.')}</td><td class="hide-m">${FM.fdy(r.trading_date)}</td><td class="hide-m meta">${esc(r.config_version)}</td><td class="r"><a class="btn sm" href="#rec-${sym}">Open</a></td></tr>`; }).join('')}</tbody></table></div>` : empty('db', 'No evaluations yet', 'Open the For you tab to run your first evaluation.')}</div>`;
  }
  return { crumbs: ['Recommendations', sub === 'evaluate' ? 'Evaluate' : sub === 'history' ? 'History' : 'For you'], html: head + t + body, init() { FM.firstReveal = false; } };
};
function evalResult(ev) {
  const r = ev.result, sym = FM.symbolOf(r.ticker), has = RESULT.includes(r.decision);
  const top = has ? `<div class="row wrap" style="gap:28px;align-items:center">${ring(r.setup_score, 96, 8)}<div class="stack" style="gap:8px">${FM.decPill(r.decision, true)}<div class="big">${esc(r.confidence)}<small>confidence</small></div><div class="meta">Setup score ${f0(r.setup_score)}/100 · ${esc(FM.sentence(r.regime || ''))}</div></div></div>` :
    `<div class="notice ${r.decision === 'EXCLUDED' ? 'neg' : 'warn'}">${ic('info')}<span><b>${r.decision === 'EXCLUDED' ? 'Blocked before scoring.' : 'No recommendation.'}</b> ${esc(FM.mainReason(ev))}</span></div>`;
  return `<div class="card reveal stack" style="gap:24px"><div class="row between wrap"><div><div class="eyebrow">${esc((FM.stock(sym) || {}).sector || 'EGX')} · Data ${FM.fdy(r.trading_date)}</div><h2 class="h2" style="margin-top:6px">${sym} · ${esc(FM.stockName(sym))}</h2></div><a class="btn sm" href="#rec-${sym}">Open full record</a></div>${top}<div><h3 class="h3" style="margin-bottom:4px">Gates</h3>${FM.gateList(FM.gatesFor(r, FM.S.profile))}</div></div>`;
}
document.addEventListener('click', async e => {
  const f = e.target.closest('#recs-filter [data-f]'); if (f) { recF = f.dataset.f; FM.render(); }
  const v = e.target.closest('#recs-view [data-v]'); if (v) { recView = v.dataset.v; FM.render(); }
  const run = e.target.closest('#recs-run'); if (run) { await FM.busy(run, async () => { try { await FM.market(true); await FM.evaluations(true); toast('Evaluation finished.'); FM.render(); } catch (err) { toast(err.message); } }); }
  const go = e.target.closest('#ev-go'); if (go) {
    evalPick = $('#ev-pick').value; $('#ev-out').innerHTML = `<div class="card stack"><div class="skel" style="height:28px;width:60%"></div><div class="skel" style="height:96px"></div><div class="skel" style="height:220px"></div></div>`;
    try { const res = await API.recs.batch([FM.tickerOf(evalPick)]); evalShown = res.evaluations[0]; if (FM.S.evals) FM.S.evals[evalPick] = evalShown; $('#ev-out').innerHTML = evalResult(evalShown); }
    catch (err) { $('#ev-out').innerHTML = FM.errorBox(err); }
  }
  const row = e.target.closest('tr[data-href]'); if (row && !e.target.closest('a,button')) location.hash = row.dataset.href;
  const b = e.target.closest('[data-fb]'); if (b) {
    const k = b.dataset.k, kind = b.dataset.fb;
    try { await API.investor.feedback(kind, FM.tickerOf(k)); FM.fbGiven[k] = kind; $$(`[data-fb][data-k="${k}"]`).forEach(x => x.classList.toggle('on', x.dataset.fb === kind));
      toast(kind === 'good_timing' ? 'Thanks. Feedback saved.' : 'Saved. FinMind may suggest a preference from this. It never changes your risk settings on its own.'); }
    catch (err) { toast(err.message); }
  }
});

/* ---------- one stock's recommendation record ---------- */
let fuThread = null;
V.rec = async (sym) => {
  const P = FM.S.profile; if (!P) return locked('Recommendation');
  sym = FM.symbolOf(sym || ''); if (!sym) return { redirect: 'recs' };
  await FM.market();
  const res = await API.recs.batch([FM.tickerOf(sym)]); const ev = res.evaluations[0], r = ev.result;
  if (FM.S.evals) FM.S.evals[sym] = ev;
  const has = RESULT.includes(r.decision), s = FM.stock(sym) || {};
  fuThread = `rec-${ev.recommendation_id}`;
  const fb = FM.fbGiven[sym];
  const ind = r.indicators || {};
  return { crumbs: ['Recommendations', sym], html: `${phead({ back: ['recs', 'Recommendations'], eyebrow: `${esc(s.sector || 'EGX')} · data ${FM.fdy(r.trading_date)} · record ${String(ev.recommendation_id).slice(0, 8)}`, title: esc(FM.stockName(sym)), lead: has ? 'Why FinMind reached this result, with every input it used.' : 'Why this stock has no recommendation today.', actions: `<a class="btn" href="#stock-${sym}">Stock page</a>${has ? `<button class="btn ${fb === 'good_timing' ? 'on' : ''}" data-fb="good_timing" data-k="${sym}">${ic('thumbUp')}Useful</button><button class="btn ${fb === 'not_interested' ? 'on' : ''}" data-fb="not_interested" data-k="${sym}">${ic('thumbDn')}Not for me</button>` : ''}` })}
 <section class="surface-main">${MOTIF}<div class="grid g4 keep2" style="align-items:center">
  <div class="stack" style="gap:10px"><div class="eyebrow">Decision</div><div>${FM.decPill(r.decision, true)}</div></div>
  <div class="stack" style="gap:6px"><div class="eyebrow">Confidence</div><div class="big">${has ? esc(r.confidence) : '—'}</div></div>
  <div class="stack" style="gap:6px"><div class="eyebrow">Setup score</div><div class="row" style="gap:14px">${r.setup_score != null ? ring(r.setup_score, 56, 5) + '<span class="meta">of 100</span>' : '<div class="big">—</div>'}</div></div>
  <div class="stack" style="gap:6px"><div class="eyebrow">Regime</div><div class="h2">${esc(FM.sentence(r.regime || 'Unknown'))}</div></div>
 </div></section>
 <div class="grid g2" style="align-items:start">
  <section class="plain"><div class="cardhead"><div><h2 class="h2">Gates</h2><p class="meta">Applied in order. A failed hard gate stops the evaluation.</p></div></div>${FM.gateList(FM.gatesFor(r, P))}</section>
  <div class="stack" style="gap:var(--gap)">
   <section class="plain"><div class="cardhead"><div><h2 class="h2">Family scores</h2><p class="meta">0 to 100 · the marker is your profile’s minimum</p></div></div>${FM.FAMILIES.map(([k, n]) => { const f = r.families[k] || {}; const sc = f.score; return `<div class="fam"><span>${n}</span><div class="meter" style="position:relative"><i style="width:${sc != null ? Math.max(0, Math.min(100, sc)) : 0}%;background:${f.passed ? 'var(--accent)' : 'var(--warn)'}"></i>${f.min_required != null ? `<b style="position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink);inset-inline-start:${f.min_required}%"></b>` : ''}</div><b class="num" style="text-align:end">${sc != null ? f0(sc) : '—'}</b></div>`; }).join('')}</section>
   ${r.what_would_change_it.length ? `<section class="plain"><div class="cardhead"><div><h2 class="h2">What would change it</h2><p class="meta">From the engine’s rules</p></div></div><ul class="why">${r.what_would_change_it.map(w => `<li>${esc(w)}</li>`).join('')}</ul></section>` : ''}
   <section class="plain"><div class="cardhead"><div><h2 class="h2">Inputs and versions</h2><p class="meta">Everything needed to reproduce this result</p></div></div>
    <dl class="kv"><div><dt>Profile</dt><dd>v${P.profile_version} · ${FM.RISK[P.risk_profile]}</dd></div><div><dt>Snapshot</dt><dd>${r.snapshot_id ? String(r.snapshot_id).slice(0, 8) : 'None valid'}</dd></div><div><dt>Data as of</dt><dd>${FM.fdy(r.data_quality.last_price_date)}</dd></div><div><dt>Data status</dt><dd>${esc(FM.sentence(r.data_quality.price_status))}</dd></div><div><dt>Configuration</dt><dd>${esc(r.config_version)}</dd></div><div><dt>Close · RSI · ADX</dt><dd>${f2(ind.close)} · ${f1(ind.rsi14)} · ${f1(ind.adx14)}</dd></div></dl></section>
  </div>
 </div>
 <section class="plain"><div class="grid g-side" style="align-items:start">
  <div class="stack"><div class="row between"><h2 class="h2">الشرح</h2><span class="pill acc">Explanation agent · Arabic</span></div><div id="rec-expl">${FM.skeleton(90)}</div></div>
  <div class="stack" style="gap:14px"><h3 class="h3">Ask a follow-up</h3><span class="linkchip">${ic('recs')}Linked to this record</span><div class="chat" id="fu-chat" style="max-height:300px"></div>
   <div class="chips">${['What would change this result?', 'Which gate was closest to failing?'].map(q => `<button class="chip" data-fu="${esc(q)}">${esc(q)}</button>`).join('')}</div>
   <p class="meta">Follow-ups reuse this result. They never change the decision.</p></div>
 </div></section>
 ${notice(NOT_ADVICE)}`,
  init() { loadExplanation(ev); FM._recCtx = ev; } };
};
FM.explainUnavailable = err => err && err.status === 503
  ? `<div class="notice warn">${ic('info')}<span><b>Explanations are off.</b> The explanation agent needs <code>GROQ_API_KEY</code> on the server. The decision above doesn’t depend on it.</span></div>`
  : `<div class="notice warn">${ic('info')}<span>${esc(err ? err.message : 'Unavailable')}</span></div>`;
async function loadExplanation(ev) {
  const box = $('#rec-expl'); if (!box) return;
  try {
    const x = await API.explain.recommendation(ev.result, fuThread);
    if (!$('#rec-expl')) return;
    $('#rec-expl').innerHTML = `<p class="ar" style="font-size:17px">${esc(x.explanation || x.summary)}</p>${x.facts && x.facts.length ? `<ul class="why ar">${x.facts.map(f => `<li>${esc(f)}</li>`).join('')}</ul>` : ''}${x.limitations && x.limitations.length ? `<p class="meta">${x.limitations.map(esc).join(' ')}</p>` : ''}<p class="ar meta">${esc(x.disclaimer)}</p>`;
  } catch (err) { if ($('#rec-expl')) $('#rec-expl').innerHTML = FM.explainUnavailable(err); }
}
document.addEventListener('click', async e => {
  const q = e.target.closest('[data-fu]'); if (!q) return;
  const ev = FM._recCtx, box = $('#fu-chat'); if (!ev || !box) return;
  box.insertAdjacentHTML('beforeend', `<div class="msg me">${esc(q.dataset.fu)}</div><div class="msg" id="fu-typing"><span class="typing"><i></i><i></i><i></i></span></div>`); box.scrollTop = box.scrollHeight;
  let html;
  try {
    const x = await API.explain.followUp({ question: q.dataset.fu, subject_type: 'recommendation', subject_id: ev.recommendation_id, prior_context: { recommendation: ev.result }, thread_id: fuThread });
    html = `<div class="msg ar">${esc(x.explanation || x.summary)}<span class="disc">${esc(x.disclaimer)}</span>${x.citations && x.citations.length ? `<div class="cites">${x.citations.map(c => `<span>${esc(c.title)}</span>`).join('')}</div>` : ''}</div>`;
  } catch (err) { html = `<div class="msg">${err.status === 503 ? 'Follow-ups need the explanation agent, which isn’t configured on this server.' : esc(err.message)}</div>`; }
  const t = $('#fu-typing'); t && t.remove(); box.insertAdjacentHTML('beforeend', html); box.scrollTop = box.scrollHeight;
});
})();

/* Home: universe index, KPIs, top picks, latest alerts and news. */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, esc, ic, f0, f2, phead, empty, rangeSeg, setChart, V } = FM;

/* Shared card for one evaluation (used by Home and Recommendations). */
FM.recCard = (ev, i) => {
  const r = ev.result, sym = FM.symbolOf(r.ticker), s = FM.stock(sym);
  const fb = FM.fbGiven || {};
  return `<article class="card lift rcard${i === 0 && r.decision === 'BUY' ? ' top1' : ''}" data-anim="card"><div class="top"><div><span class="ticker">${sym}</span><div class="name">${esc(FM.stockName(sym))}</div></div><div class="fb"><button class="iconbtn ${fb[sym] === 'good_timing' ? 'on' : ''}" data-fb="good_timing" data-k="${sym}" aria-label="Useful">${ic('thumbUp')}</button><button class="iconbtn ${fb[sym] === 'not_interested' ? 'on' : ''}" data-fb="not_interested" data-k="${sym}" aria-label="Not for me">${ic('thumbDn')}</button></div></div>
 <div class="row" style="gap:14px;align-items:baseline"><span class="score">${r.setup_score != null ? f0(r.setup_score) : '—'}<small>setup</small></span>${FM.decPill(r.decision)}</div>
 <p class="reason">${esc(FM.mainReason(ev))}</p>
 <div class="row between" style="margin-top:auto"><span class="meta">${esc(r.confidence)} confidence</span><a class="link" style="white-space:nowrap" href="#rec-${sym}">Details →</a></div></article>`;
};
FM.newsDir = { positive: ['Positive', 'pos', '▲'], negative: ['Negative', 'neg', '▼'], neutral: ['Neutral', 'warn', '●'], unknown: ['Unknown', '', '?'] };

V.home = async () => {
  const P = FM.S.profile;
  const [mk, evs, al, ru, nw] = await Promise.allSettled([
    FM.market(), P ? FM.evaluations() : Promise.resolve(null), P ? FM.alerts() : Promise.resolve([]), P ? FM.rules() : Promise.resolve([]),
    FM.market().then(m => API.news.recent(m.stocks.slice(0, 20).map(s => s.symbol), 24 * 7)),
  ]);
  if (mk.status === 'rejected') throw mk.reason;
  const m = mk.value, list = evs.value ? Object.values(evs.value) : [];
  const buys = list.filter(e => e.result.decision === 'BUY').sort((a, b) => (b.result.setup_score || 0) - (a.result.setup_score || 0)).slice(0, 3);
  const withResult = list.filter(e => ['BUY', 'WATCH', 'AVOID'].includes(e.result.decision));
  const alerts = al.value || [], rules = ru.value || [];
  const unread = alerts.filter(a => !a.acknowledged_at).length;
  const articles = nw.status === 'fulfilled' ? (nw.value.data.articles || []) : null;
  const hour = new Date().getHours(), greet = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const fresh = m.stocks.filter(s => s.sessions_behind === 0).length;

  const kpis = `<div class="stats">
  <a href="#recs"><div class="lbl">Buy setups today</div><div class="big">${list.filter(e => e.result.decision === 'BUY').length}<small>of ${list.length}</small></div><div class="meta" style="margin-top:6px">${withResult.length} with a result · ${list.length - withResult.length} blocked or without data</div></a>
  <a href="#alerts"><div class="lbl">Unread alerts</div><div class="big">${unread}<small>of ${alerts.length}</small></div><div class="meta" style="margin-top:6px">${rules.filter(r => r.is_active).length} active rule${rules.filter(r => r.is_active).length === 1 ? '' : 's'}</div></a>
  <a href="#profile"><div class="lbl">Your profile</div><div class="big">${P ? FM.RISK[P.risk_profile] : '—'}</div><div class="meta" style="margin-top:6px">${P ? `Version ${P.profile_version} · confirmed ${FM.fdy(P.confirmed_at)}` : ''}</div></a>
 </div>`;
  const dayName = new Date().toLocaleDateString('en-GB', { weekday: 'long', day: '2-digit', month: 'long', year: 'numeric' });

  return { crumbs: ['Home'], html: `${phead({ eyebrow: `${dayName} · data as of ${FM.fdy(m.as_of)}`, title: `${greet}, ${esc(FM.firstName())}`, lead: P ? 'Here is where your universe stands after the latest close.' : 'Finish setting up to see recommendations made for you.', actions: `<a class="btn" href="#assistant">${ic('asst')}Ask FinMind</a>` })}
 ${!P ? `<section class="card ink" style="padding:40px"><div class="grid g2" style="align-items:center"><div class="stack"><div class="eyebrow" style="color:var(--accent-2)">Setup</div><h2 class="h1" style="font-size:32px">Finish your interview to unlock FinMind</h2><p class="sub">Your answers are saved. It takes about two more minutes.</p><div><a class="btn lg" style="background:var(--lime);color:var(--on-lime);border-color:var(--lime)" href="#interview">Continue the interview ${ic('arrowR')}</a></div></div></div></section>` : ''}
 <section class="surface-main" data-anim="hero">
  <div class="row between wrap" style="align-items:flex-end;gap:20px;margin-bottom:20px"><div><div class="meta">${esc(m.index.label)} · close ${FM.fdy(m.as_of)}</div><div class="row wrap" style="gap:16px;align-items:baseline;margin-top:10px"><span class="display">${f2(m.index.values[m.index.values.length - 1])}</span><span class="delta" id="egx-chg"></span></div></div>${rangeSeg('egx')}</div>
  <div class="chart tall" id="egx"></div>
  <div class="meta" style="margin-top:12px">Computed from stored end-of-day closes · ${fresh} of ${m.count} tickers fresh · Not the official EGX30 index</div>
 </section>
 ${P ? kpis : ''}
 <section class="section"><div class="section-head"><div><h2 class="h2">Top for you</h2><p class="lead">Buy setups that pass every gate for profile v${P ? P.profile_version : 1}, ranked by setup score.</p></div><a class="btn ghost" href="#recs">All recommendations ${ic('arrowR')}</a></div>
  ${!P ? `<div class="card">${empty('lock', 'Locked until you confirm your profile', 'Recommendations depend on your risk band and exclusions.')}</div>` : evs.status === 'rejected' ? FM.errorBox(evs.reason) : `<div class="grid g3">${buys.map(FM.recCard).join('')}${buys.length < 3 ? `<a class="card lift" href="#recs-evaluate" style="text-decoration:none;display:flex;flex-direction:column;justify-content:center;gap:12px;border-style:dashed;background:transparent;box-shadow:none;backdrop-filter:none"><span class="meta">${buys.length} buy setup${buys.length === 1 ? '' : 's'} for your profile</span><b class="h2">Check any other stock</b><span class="sub">Run the same gates on a ticker you’re watching and see exactly where it stops.</span><span class="link">Evaluate a stock →</span></a>` : ''}</div>`}</section>
 <section class="section"><div class="grid g2">
  <div class="plain"><div class="cardhead"><div><h2 class="h2">Latest alerts</h2><p class="meta">From your monitoring rules</p></div><a class="link" href="#alerts">Open inbox →</a></div>
   <div class="list">${!P ? '<p class="sub">Alerts start after you confirm your profile and create a rule.</p>' : alerts.length ? alerts.slice(0, 3).map(a => `<div class="li clickrow" data-alert="${a.id}"><div><div class="row" style="gap:10px"><span class="ticker">${FM.symbolOf(a.ticker)}</span>${!a.acknowledged_at ? '<span class="pill warn">New</span>' : ''}</div><b style="display:block;margin-top:6px">${esc(a.reason)}</b><div class="meta">${FM.fdt(a.created_at)}</div></div>${ic('arrowR')}</div>`).join('') : `<p class="sub">No alerts yet. <a class="link" href="#alerts-rules">Create a rule</a> to get one when a condition is met.</p>`}</div></div>
  <div class="plain"><div class="cardhead"><div><h2 class="h2">Latest news</h2><p class="meta">Linked to EGX30 companies, last 7 days</p></div><a class="link" href="#news">All news →</a></div>
   <div class="list">${articles === null ? '<p class="sub">News isn’t available right now.</p>' : articles.length ? articles.slice(0, 3).map(n => { const d = FM.newsDir[n.direction] || FM.newsDir.unknown; return `<div class="li clickrow" data-article="${n.article_id}"><div><div class="row" style="gap:10px"><span class="pill ${d[1]}">${d[2]} ${d[0]}</span>${(n.ticker_links || []).slice(0, 2).map(t => `<span class="ticker">${FM.symbolOf(t)}</span>`).join('')}</div><b style="display:block;margin-top:8px">${esc(n.title)}</b><div class="meta">${esc(n.source_name)} · ${FM.fdt(n.published_at)}</div></div>${ic('arrowR')}</div>`; }).join('') : '<p class="sub">No linked articles in the last 7 days.</p>'}</div></div>
 </div></section>`,
  init() { setChart($('#egx'), m.index, '3M', m.index.label, true); } };
};
})();

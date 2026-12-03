/* News: feed (company-linked, last 7 days), search, Ask the News agent, article drawer. */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, esc, ic, f0, phead, tabs, empty, notice, toast, openDrawer, V } = FM;

const ARTICLES = FM._articles = {};
const remember = list => (list || []).forEach(a => { ARTICLES[a.article_id] = a; });
const dirOf = n => FM.newsDir[n.direction] || FM.newsDir.unknown;

FM.newsRow = n => { remember([n]); const d = dirOf(n); const conf = n.relevance_score != null ? Math.round(n.relevance_score * 100) : null;
  return `<article class="news"><div style="min-width:0"><div class="row wrap" style="gap:8px"><span class="pill ${d[1]}">${d[2]} ${d[0]}</span>${(n.ticker_links || []).slice(0, 3).map(t => `<a class="pill acc" style="text-decoration:none" href="#stock-${FM.symbolOf(t)}">${FM.symbolOf(t)}</a>`).join('')}${n.event_type ? `<span class="meta">${esc(FM.sentence(n.event_type))}</span>` : ''}</div><h3>${esc(n.title)}</h3><div class="meta">${esc(n.source_name)} · ${FM.fdt(n.published_at)}${n.analysis_status !== 'analyzed' ? ' · not analysed yet' : ''}</div></div>
 <div class="side-m"><div class="row between"><span class="meta">Relevance</span><b class="num">${conf != null ? conf + '%' : '—'}</b></div><div class="meter"><i style="width:${conf || 0}%"></i></div><button class="btn sm" data-article="${n.article_id}">Evidence &amp; details</button></div></article>`; };

let newsF = 'all', nsQ = '', nsT = '', nsP = '30', nsRes = null, naLog = [];
V.news = async (sub) => {
  const m = await FM.market();
  const syms = m.stocks.map(s => s.symbol).slice(0, 20);
  const head = phead({ eyebrow: 'Company-linked EGX news', title: 'News', lead: 'Articles linked to EGX30 companies, each labelled with an evidence-backed direction when it has been analysed. Direction is never a buy or sell signal.', actions: sub ? '' : `<button class="btn" id="news-sync">${ic('refresh')}Refresh</button>` });
  let body = '', count = null;
  if (!sub) {
    let res, err; try { res = await API.news.recent(syms, 24 * 7); } catch (e) { err = e; }
    const arts = res ? res.data.articles : []; remember(arts); count = arts.length;
    const shown = arts.filter(n => newsF === 'all' || (n.direction || 'unknown') === newsF);
    body = err ? FM.errorBox(err) : `<section class="card"><div class="row between wrap" style="gap:16px;margin-bottom:8px"><div class="seg" id="news-filter" role="group" aria-label="Filter by direction">${[['all', 'All'], ['positive', 'Positive'], ['negative', 'Negative'], ['neutral', 'Neutral'], ['unknown', 'Unknown']].map(([k, l]) => `<button data-f="${k}" aria-pressed="${newsF === k}">${l}</button>`).join('')}</div><span class="meta">Last 7 days · ${esc(FM.sentence(res.data.coverage_status))}${res.status !== 'ok' ? ' · ' + esc(res.status) : ''}</span></div>
  ${res.warnings && res.warnings.length ? notice(res.warnings.map(esc).join(' '), 'warn') : ''}
  <div class="list">${shown.map(FM.newsRow).join('') || empty('news', arts.length ? 'No articles with this direction' : 'No linked articles in the last 7 days', arts.length ? 'Try another filter.' : 'News appears here after the ingestion job links articles to EGX30 companies.')}</div></section>`;
    // EGX30 has 30 tickers; the news tool takes 20 at a time.
    if (m.stocks.length > 20) body += `<p class="meta" style="margin-top:8px">Showing the first 20 tickers of the universe. Use Search for the rest.</p>`;
  } else if (sub === 'search') {
    body = `<section class="card solid"><form id="ns-form" class="grid" style="grid-template-columns:minmax(0,2fr) minmax(0,1fr) minmax(0,1fr) auto;gap:16px;align-items:end">
   <div class="field"><label for="ns-q">Keywords</label><input class="input" id="ns-q" placeholder="For example profit, dividend, contract" value="${esc(nsQ)}" required></div>
   <div class="field"><label for="ns-t">Company</label><select class="select" id="ns-t"><option value="">Any company</option>${m.stocks.map(s => `<option value="${s.symbol}" ${s.symbol === nsT ? 'selected' : ''}>${s.symbol}</option>`).join('')}</select></div>
   <div class="field"><label for="ns-p">Period</label><select class="select" id="ns-p">${[['7', 'Last 7 days'], ['30', 'Last 30 days'], ['90', 'Last 90 days']].map(([v, l]) => `<option value="${v}" ${v === nsP ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
   <button class="btn primary lg">Search</button></form></section>
  <section class="card" id="ns-out">${!nsRes ? empty('search', 'Search permitted news sources', 'Results keep their source, publication date, article ID and company link.') : nsResults(nsRes)}</section>`;
  } else {
    body = `<div class="grid g-side" style="align-items:start"><section class="card solid" style="display:flex;flex-direction:column;gap:16px;min-height:520px"><div><h2 class="h2">Ask the News agent</h2><p class="meta">Answers come only from permitted, linked articles, with citations.</p></div><div class="chat" id="na-chat" style="flex:1">${naLog.length ? naLog.join('') : '<div class="msg">Ask about any EGX company. I’ll answer from linked articles and cite each one.</div>'}</div>
   <div class="chips">${['ما آخر أخبار البنك التجاري الدولي؟', 'Any negative news on SWDY?', 'What happened with Juhayna?'].map(q => `<button class="chip" data-na="${esc(q)}">${esc(q)}</button>`).join('')}</div>
   <form class="composer" id="na-form"><input class="input" id="na-input" placeholder="Ask about company news" aria-label="Question" maxlength="4000"><button class="btn primary">Ask</button></form></section>
   <aside class="stack">${notice('The News agent reports what articles say and how confident it is. It never returns a buy or sell decision.')}<div class="card tight"><div class="eyebrow">Statuses you may see</div><div class="list" style="margin-top:12px">${[['pos', 'OK', 'Articles found'], ['warn', 'Partial', 'Some sources didn’t respond'], ['', 'Not found', 'No permitted article exists'], ['neg', 'Unavailable', 'The agent or its model isn’t configured']].map(([c, l, m2]) => `<div class="li" style="padding:12px 0"><span class="pill ${c}">${l}</span><span class="meta">${m2}</span></div>`).join('')}</div></div></aside></div>`;
  }
  const t = tabs('news', [['', 'Feed', count], ['search', 'Search'], ['ask', 'Ask News']], sub || '');
  return { crumbs: ['News', sub === 'search' ? 'Search' : sub === 'ask' ? 'Ask News' : 'Feed'], html: head + t + body, init() { const c = $('#na-chat'); if (c) c.scrollTop = c.scrollHeight; } };
};
function nsResults(res) {
  if (res.error) return FM.errorBox(res.error);
  const arts = res.data.articles; remember(arts);
  if (res.status === 'unavailable') return `<div class="notice warn">${ic('info')}<span><b>Unavailable.</b> ${esc((res.errors || []).join(' ') || 'This period or source can’t be searched yet.')} This is different from “no results”.</span></div>`;
  return arts.length ? `<div class="meta" style="margin-bottom:8px">${arts.length} result${arts.length > 1 ? 's' : ''}</div><div class="list">${arts.map(FM.newsRow).join('')}</div>` : empty('news', 'No articles found', 'Nothing in permitted sources matches. Missing news is reported as missing, never guessed.');
}
document.addEventListener('click', e => {
  const f = e.target.closest('#news-filter [data-f]'); if (f) { newsF = f.dataset.f; FM.render(); }
  if (e.target.closest('#news-sync')) FM.render().then(() => toast('News refreshed.'));
  const q = e.target.closest('[data-na]'); if (q) newsAsk(q.dataset.na);
  const a = e.target.closest('[data-article]'); if (a) openArticle(a.dataset.article);
});
document.addEventListener('submit', async e => {
  if (e.target.id === 'ns-form') {
    e.preventDefault(); nsQ = $('#ns-q').value.trim(); nsT = $('#ns-t').value; nsP = $('#ns-p').value; if (!nsQ) { $('#ns-q').focus(); return; }
    $('#ns-out').innerHTML = FM.skeleton(160);
    const end = new Date(), start = new Date(end - (+nsP) * 86400000);
    try { nsRes = await API.news.search({ query: nsQ, tickers: nsT ? [nsT] : [], start_at: start.toISOString(), end_at: end.toISOString(), limit: 20 }); }
    catch (err) { nsRes = { error: err }; }
    $('#ns-out').innerHTML = nsResults(nsRes);
  }
  if (e.target.id === 'na-form') { e.preventDefault(); const i = $('#na-input'); if (i.value.trim()) { newsAsk(i.value.trim()); i.value = ''; } }
});
const STATUS = { ok: 'pos', partial: 'warn', not_found: '', unavailable: 'neg', failed: 'neg' };
async function newsAsk(q) {
  const box = $('#na-chat'); const me = `<div class="msg me">${esc(q)}</div>`; naLog.push(me);
  box.insertAdjacentHTML('beforeend', me + '<div class="msg" id="na-typing"><span class="typing"><i></i><i></i><i></i></span></div>'); box.scrollTop = box.scrollHeight;
  let html;
  try {
    const x = await API.news.ask(q, /[؀-ۿ]/.test(q) ? 'ar' : 'en');
    html = `<div class="msg${/[؀-ۿ]/.test(x.answer) ? ' ar' : ''}"><span class="pill ${STATUS[x.status] || ''}" style="margin-bottom:8px">${esc(FM.sentence(x.status))}</span><div>${esc(x.answer)}</div>${x.citations && x.citations.length ? `<div class="cites">${x.citations.map(c => `<span>${esc(c.title || c.source_name || c.article_id || 'Source')}</span>`).join('')}</div>` : ''}${x.limitations && x.limitations.length ? `<span class="disc">${x.limitations.map(esc).join(' ')}</span>` : ''}</div>`;
  } catch (err) { html = `<div class="msg"><span class="pill neg" style="margin-bottom:8px">Unavailable</span><div>${err.status === 503 ? 'The News agent needs a Groq model (<code>NEWS_ANALYSIS_MODEL</code>, <code>GROQ_API_KEY</code>) on the server.' : esc(err.message)}</div></div>`; }
  naLog.push(html);
  const t = $('#na-typing'); t && t.remove(); box.insertAdjacentHTML('beforeend', html); box.scrollTop = box.scrollHeight;
}
function openArticle(id) {
  const n = ARTICLES[id]; if (!n) return;
  const d = dirOf(n);
  openDrawer('Article', `<div class="stack" style="gap:10px"><div class="row wrap" style="gap:8px"><span class="pill ${d[1]} lg">${d[2]} ${d[0]}</span>${(n.ticker_links || []).map(t => `<a class="pill acc lg" style="text-decoration:none" href="#stock-${FM.symbolOf(t)}">${FM.symbolOf(t)}</a>`).join('')}<span class="pill">${esc(FM.sentence(n.analysis_status))}</span></div><h3 class="h2" style="margin-top:8px">${esc(n.title)}</h3><div class="meta">${esc(n.source_name)} · ${FM.fdt(n.published_at)} · ${esc(n.language)}</div></div>
 ${n.snippet ? `<p class="sub">${esc(n.snippet)}</p>` : ''}
 <section><h3 class="h3" style="margin-bottom:12px">Evidence quoted</h3>${n.evidence && n.evidence.length ? `<div class="stack" style="gap:12px">${n.evidence.map(q => `<blockquote style="margin:0;padding:4px 0 4px 16px;border-inline-start:3px solid var(--accent-2);color:var(--ink-2);font-size:15.5px">${esc(q.text || q.quote || q.span || JSON.stringify(q))}</blockquote>`).join('')}</div>` : '<p class="sub">No evidence spans stored for this article yet.</p>'}</section>
 <dl class="kv"><div><dt>Event type</dt><dd>${esc(FM.sentence(n.event_type || 'Not classified'))}</dd></div><div><dt>Source type</dt><dd>${esc(FM.sentence(n.source_type))}</dd></div><div><dt>Company match</dt><dd>${(n.ticker_links || []).map((t, i) => `${FM.symbolOf(t)} · ${n.link_confidence[i] != null ? Math.round(n.link_confidence[i] * 100) + '%' : '—'}`).join(', ') || '—'}</dd></div><div><dt>Relevance</dt><dd>${n.relevance_score != null ? f0(n.relevance_score * 100) + '%' : '—'}</dd></div><div><dt>Content rights</dt><dd>${esc(FM.sentence(n.content_rights))}</dd></div><div><dt>Duplicate</dt><dd>${n.duplicate_content ? 'Yes' : 'No'}</dd></div></dl>
 <a class="btn" href="${esc(n.source_url)}" target="_blank" rel="noopener noreferrer">Open the source ${ic('arrowR')}</a>
 ${notice('Direction describes what the article says about the company. FinMind doesn’t use it alone to recommend buying or selling.')}`);
}
FM.openArticle = openArticle;
})();

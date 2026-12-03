/* Assistant: one place to ask the Explanation agent about stocks, recommendations and alerts. */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, esc, ic, phead, notice, V } = FM;

const MODES = [
  ['qa', 'Stock questions', 'Plain questions about stored data for up to 5 stocks', 'search'],
  ['rec', 'Explain a recommendation', 'Why a stock got its result for your profile', 'recs'],
  ['alert', 'Explain an alert', 'The rule, the value observed and the evidence', 'bell'],
];
let mode = 'qa', log = [], picked = [];
const SUGG = { qa: s => [`What is ${s}'s RSI?`, `What regime is ${s} in?`, `How liquid is ${s}?`], rec: s => [`Explain the ${s} result`], alert: () => [] };

function detectTickers(q, m) {
  const up = q.toUpperCase(), found = [];
  m.stocks.forEach(s => { if (new RegExp(`(^|[^A-Z])${s.symbol}([^A-Z]|$)`).test(up) || (s.name_en && q.toLowerCase().includes(s.name_en.toLowerCase()))) found.push(s.symbol); });
  return found.slice(0, 5);
}
const msg = m => m.me ? `<div class="msg me">${esc(m.q)}</div>` : m.html;

V.assistant = async () => {
  const m = await FM.market();
  if (!picked.length) picked = [m.stocks[0].symbol];
  let alerts = [];
  if (mode === 'alert' && FM.S.profile) alerts = await FM.alerts().catch(() => []);
  const cur = MODES.find(x => x[0] === mode);
  const sym = picked[0];
  const picker = mode === 'alert'
    ? `<div class="field"><label for="as-alert">Alert</label><select class="select" id="as-alert">${alerts.length ? alerts.map(a => `<option value="${a.id}">${FM.symbolOf(a.ticker)} · ${esc(a.reason)} · ${FM.fd(a.created_at)}</option>`).join('') : '<option value="">No alerts yet</option>'}</select></div>`
    : `<div class="field"><label for="as-tk">Stock${mode === 'qa' ? 's' : ''}</label><select class="select" id="as-tk" ${mode === 'qa' ? 'multiple size="4"' : ''}>${m.stocks.map(s => `<option value="${s.symbol}" ${picked.includes(s.symbol) ? 'selected' : ''}>${s.symbol} · ${esc(s.name_en || '')}</option>`).join('')}</select>${mode === 'qa' ? '<span class="hint">Tickers you name in the question are added automatically.</span>' : ''}</div>`;
  return { crumbs: ['Assistant'], html: `${phead({ eyebrow: 'Explanation agent', title: 'Assistant', lead: 'Explanations of your recommendations, alerts and stored data. Every answer lists the facts and records it used.' })}
 <div class="grid" style="grid-template-columns:minmax(260px,.42fr) minmax(0,1fr);align-items:start" id="asst-grid">
  <aside class="stack" style="gap:6px"><div class="eyebrow" style="padding:0 16px 8px">Modes</div>${MODES.map(([k, t, d, i]) => `<button class="mode" data-mode="${k}" aria-pressed="${k === mode}"><span class="ic">${ic(i)}</span><span><b style="display:block">${t}</b><span class="meta">${d}</span></span></button>`).join('')}
   <div class="card tight" style="margin-top:12px">${picker}</div></aside>
  <section class="card solid" style="display:flex;flex-direction:column;gap:16px;min-height:600px">
   <div class="row between wrap"><span class="pill acc">${cur[1]}</span><span class="meta">Data as of ${FM.fdy(m.as_of)}</span></div>
   <div class="chat" id="asst-chat" style="flex:1;max-height:560px">${log.length ? log.map(msg).join('') : `<div class="msg">${mode === 'qa' ? 'Ask about RSI, regime, trend, liquidity or volatility for the stocks you pick. I only describe stored data.' : mode === 'rec' ? 'Pick a stock and ask, or tap the suggestion. I’ll explain its result for your profile.' : 'Pick an alert and press Explain.'}</div>`}</div>
   <div class="chips">${mode === 'alert' ? `<button class="chip" id="as-explain-alert" ${alerts.length ? '' : 'disabled'}>Explain this alert</button>` : SUGG[mode](sym).map(s => `<button class="chip" data-ask="${esc(s)}">${esc(s)}</button>`).join('')}</div>
   ${mode === 'qa' ? `<form class="composer" id="asst-form"><input class="input" id="asst-input" placeholder="Ask in Arabic or English" aria-label="Your question" maxlength="4000"><button class="btn primary">Send</button></form>` : ''}
  </section></div>
  ${notice('The assistant explains. It never changes a recommendation, and Stock Q&amp;A routes buy or sell questions to the rule-based result.')}`,
  init() { const b = $('#asst-chat'); b.scrollTop = b.scrollHeight; if (innerWidth < 760) $('#asst-grid').style.gridTemplateColumns = 'minmax(0,1fr)'; FM._asstMarket = m; FM._asstAlerts = alerts; } };
};
function push(entry) { log.push(entry); const box = $('#asst-chat'); if (!box) return; if (log.length === 1) box.innerHTML = ''; box.insertAdjacentHTML('beforeend', msg(entry)); box.scrollTop = box.scrollHeight; }
function typing(on) { const box = $('#asst-chat'); if (!box) return; const t = $('#asst-typing'); if (on && !t) box.insertAdjacentHTML('beforeend', '<div class="msg" id="asst-typing"><span class="typing"><i></i><i></i><i></i></span></div>'); if (!on && t) t.remove(); box.scrollTop = box.scrollHeight; }
const unavailable = err => `<div class="msg">${err.status === 503 ? 'The explanation agent needs <code>GROQ_API_KEY</code> on the server, so I can’t answer right now. Rule-based results on the Recommendations page still work.' : esc(err.message)}</div>`;
const explHTML = x => `<div class="msg ar">${esc(x.explanation || x.summary)}${x.facts && x.facts.length ? `<div class="cites">${x.facts.slice(0, 6).map(f => `<span>${esc(f)}</span>`).join('')}</div>` : ''}<span class="disc">${esc(x.disclaimer)}</span></div>`;

async function ask(q) {
  const m = FM._asstMarket; push({ me: true, q }); typing(true);
  try {
    if (mode === 'rec') {
      const sym = picked[0]; const res = await API.recs.batch([FM.tickerOf(sym)]); const ev = res.evaluations[0];
      const x = await API.explain.recommendation(ev.result, `asst-rec-${ev.recommendation_id}`);
      push({ html: `<div class="msg">${sym}: ${FM.decPill(ev.result.decision)} · <a class="link" href="#rec-${sym}">open the record</a></div>` + explHTML(x) });
    } else {
      const tickers = [...new Set([...detectTickers(q, m), ...picked])].slice(0, 5).map(FM.tickerOf);
      const x = await API.explain.question(q, tickers, /[؀-ۿ]/.test(q) ? 'ar' : 'en');
      push({ html: FM.routedAnswer(x, FM.symbolOf(tickers[0])) });
    }
  } catch (err) { push({ html: unavailable(err) }); }
  typing(false);
}
async function explainAlert() {
  const id = $('#as-alert').value, a = (FM._asstAlerts || []).find(x => x.id === id); if (!a) return;
  push({ me: true, q: `Explain the ${FM.symbolOf(a.ticker)} alert: ${a.reason}` }); typing(true);
  try { const x = await API.explain.alert(a); push({ html: explHTML(x) }); } catch (err) { push({ html: unavailable(err) }); }
  typing(false);
}
FM.askAssistantAboutAlert = alertObj => { mode = 'alert'; log = []; location.hash = 'assistant'; setTimeout(() => { const sel = $('#as-alert'); if (sel) { sel.value = alertObj.id; explainAlert(); } }, 400); };
document.addEventListener('click', e => {
  const md = e.target.closest('[data-mode]'); if (md) { mode = md.dataset.mode; log = []; FM.render(); }
  const a = e.target.closest('[data-ask]'); if (a) ask(a.dataset.ask);
  if (e.target.closest('#as-explain-alert')) explainAlert();
});
document.addEventListener('change', e => { if (e.target.id === 'as-tk') { picked = [...e.target.selectedOptions].map(o => o.value).slice(0, 5); if (mode !== 'qa') FM.render(); else { const c = document.querySelector('#asst-grid .chips'); if (c) c.innerHTML = SUGG.qa(picked[0]).map(s => `<button class="chip" data-ask="${esc(s)}">${esc(s)}</button>`).join(''); } } });
document.addEventListener('submit', e => { if (e.target.id !== 'asst-form') return; e.preventDefault(); const i = $('#asst-input'); if (i.value.trim()) { ask(i.value.trim()); i.value = ''; } });
})();

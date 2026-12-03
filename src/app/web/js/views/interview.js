/* Interview (real Investor Agent graph) and Review & confirm (HITL summary card). */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, $$, esc, ic, LOGO, phead, notice, toast, V, GOAL, HORIZON, RISK, EXPERIENCE, SECTORS } = FM;

const STEPS = [
  ['investment_goal', 'Goal'], ['investment_horizon', 'Horizon'], ['risk_profile', 'Risk'], ['investment_experience', 'Experience'],
];
/* Quick replies. Each one contains words the keyword extractor recognises, so
   they work with or without an LLM configured (see investor/extraction.py). */
const QUICK = {
  investment_goal: ['تنمية رأس المال', 'دخل دوري من التوزيعات', 'الحفاظ على رأس المال', 'مضاربة سريعة'],
  investment_horizon: ['طويل الأجل (سنة أو أكثر)', 'متوسط الأجل (من شهر إلى 6 شهور)', 'قصير الأجل (أيام إلى أسابيع)'],
  risk_profile: ['فلوس فايضة وأتحمل تقلبات معقولة', 'فائض كبير وأقبل المخاطرة العالية', 'فلوس طوارئ وأنا متحفظ'],
  investment_experience: ['خبرة متوسطة من سنة إلى 3 سنوات', 'مبتدئ، أقل من سنة', 'متقدم، أكثر من 3 سنوات'],
};
const WELCOME_AR = 'أهلاً بك في FinMind. لبدء إعداد ملفك الاستثماري في البورصة المصرية، ما هو هدفك الأساسي من الاستثمار؟ (الحفاظ على رأس المال، تحقيق دخل دوري من التوزيعات، تنمية رأس المال على المدى المتوسط والطويل، أم المضاربة السريعة؟)';

let state = null, card = null, sending = false;

async function loadInterview() {
  state = null; card = null;
  if (!FM.interview.log().length) return;
  try {
    const r = await API.investor.session(FM.interview.id);
    state = r.state; card = r.summary_card;
    if (state.is_confirmed) { FM.interview.reset(); state = null; card = null; }
  } catch (e) { if (e.status === 404) { FM.interview.reset(); } else throw e; }
}
const curStep = () => state ? state.current_step : 'investment_goal';
const answered = () => state ? STEPS.filter(([k]) => !state.missing_dimensions.includes(k)).length : 0;

V.interview = async () => {
  await loadInterview();
  const retake = !!FM.S.profile;
  const n = answered(), resumed = FM.interview.log().length > 0 && !card;
  return { shell: retake ? 'app' : 'onb', crumbs: ['Account', 'Interview'], html: `${phead({ eyebrow: retake ? 'Retake · creates a new profile version' : 'Step 3 of 4 · About 3 minutes', title: 'Tell FinMind how you invest', lead: 'Answer in Arabic by tapping an option or typing in your own words. FinMind turns your answers into a profile draft you can edit before confirming.' })}
 ${resumed ? `<div class="banner" id="resume"><div class="row" style="gap:16px"><span class="pill acc">Saved</span><div><b>You’ve answered ${n} of ${STEPS.length} topics</b><div class="meta">Your answers are kept on the server until you confirm or start over.</div></div></div><div class="row"><button class="btn ghost" id="int-restart">Start over</button><button class="btn primary" id="int-resume">Continue</button></div></div>` : ''}
 <div class="grid g-side">
  <section class="card solid" style="display:flex;flex-direction:column;gap:18px;height:min(680px,calc(100vh - 220px));min-height:520px">
   <div class="row between"><div class="row"><span class="avatar" style="background:var(--ink);color:var(--bg);width:40px;height:40px">${LOGO.replace(/#f3f2ef/g, 'currentColor').replace('width="24" height="28"', 'width="16" height="18"')}</span><div><b>FinMind interviewer</b><div class="meta">Arabic · structured answers</div></div></div>${FM.interview.log().length ? `<button class="btn ghost sm" id="int-restart2">Start over</button>` : ''}</div>
   <div class="chat rtl" id="int-chat" style="flex:1" aria-live="polite"></div>
   <div class="chips" id="int-chips" dir="rtl"></div>
   <form class="composer" id="int-form"><input class="input ar" id="int-input" placeholder="اكتب إجابتك هنا…" aria-label="Type your answer" maxlength="2000"><button class="btn primary" type="submit">Send</button></form>
  </section>
  <aside class="stack" style="gap:var(--gap)">
   <section class="card" id="int-draft"></section>
   ${notice('FinMind doesn’t recommend stocks during the interview. Your profile only becomes active after you review and confirm it.')}
  </aside>
 </div>`, init: drawInterview };
};

function drawInterview() {
  const box = $('#int-chat'); if (!box) return;
  const log = FM.interview.log();
  const msgs = log.length ? log : [{ w: 'b', t: WELCOME_AR }];
  box.innerHTML = msgs.map(m => `<div class="msg${m.w === 'u' ? ' me' : ''}${m.w === 'c' ? ' clar' : ''}">${esc(m.t).replace(/\n/g, '<br>')}</div>`).join('') + (sending ? '<div class="msg"><span class="typing"><i></i><i></i><i></i></span></div>' : '');
  box.scrollTop = box.scrollHeight;
  const step = curStep();
  const opts = sending || card ? [] : (QUICK[step] || []);
  $('#int-chips').innerHTML = opts.map((o, i) => `<button class="chip" data-opt="${i}">${esc(o)}</button>`).join('');
  $('#int-form').hidden = !!card;
  $$('#int-form input, #int-form button').forEach(x => x.disabled = sending);
  const n = answered(), done = !!card;
  const p = card && card.extracted_parameters;
  $('#int-draft').innerHTML = `<div class="cardhead" style="margin-bottom:18px"><div><h2 class="h2">Profile draft</h2><p class="meta">${done ? 'All topics covered. Review and confirm next.' : `${n} of ${STEPS.length} topics covered`}</p></div><span class="pill ${done ? 'acc' : 'warn'}">${done ? 'Ready to review' : 'In progress'}</span></div>
  <div class="progress" style="margin-bottom:8px"><i style="width:${n / STEPS.length * 100}%"></i></div>
  <div class="list">${STEPS.map(([k, label]) => { const got = state && !state.missing_dimensions.includes(k); const val = p ? { investment_goal: GOAL[p.investment_goal], investment_horizon: HORIZON[p.investment_horizon], risk_profile: RISK[p.risk_profile], investment_experience: EXPERIENCE[p.investment_experience] }[k] : null;
    return `<div class="li" style="padding:14px 0"><span class="sub">${label}</span><b style="text-align:end;font-size:14.5px">${val ? esc(val) : got ? '<span class="pill pos">Captured</span>' : step === k ? '<span class="pill acc">Now</span>' : '<span class="sub">Not yet</span>'}</b></div>`; }).join('')}
  ${state && state.detected_conflicts && state.detected_conflicts.length ? `<div class="li" style="padding:14px 0"><span class="sub">Needs clarifying</span><b><span class="pill warn">${state.detected_conflicts.length} conflict</span></b></div>` : ''}
  ${state && state.safety_cap_applied ? `<div class="li" style="padding:14px 0"><span class="sub">Safety cap</span><b><span class="pill warn">Risk capped</span></b></div>` : ''}</div>
  <a class="btn primary block lg" href="#review" style="margin-top:22px" ${done ? '' : 'aria-disabled="true" tabindex="-1" data-block="1"'}>Review profile ${ic('arrowR')}</a>`;
  const rb = $('#int-draft [data-block]'); if (rb) { rb.style.opacity = .45; rb.addEventListener('click', e => { e.preventDefault(); toast('Answer all the questions first.'); }); }
}

async function send(text) {
  if (sending || !text.trim()) return;
  if (!FM.interview.log().length) FM.interview.push({ w: 'b', t: WELCOME_AR });
  FM.interview.push({ w: 'u', t: text });
  sending = true; drawInterview();
  try {
    const r = await API.investor.message(FM.interview.id, text);
    state = r.state; card = r.summary_card;
    FM.interview.push({ w: r.state.detected_conflicts && r.state.detected_conflicts.length ? 'c' : 'b', t: r.agent_message_ar });
  } catch (e) {
    FM.interview.push({ w: 'c', t: 'تعذّر إرسال إجابتك. حاول مرة أخرى.' });
    toast(e.status === 503 ? 'The interview service isn’t available. Check the server logs.' : e.message);
  } finally { sending = false; drawInterview(); }
}
document.addEventListener('click', e => {
  const b = e.target.closest('#int-chips [data-opt]'); if (b) send((QUICK[curStep()] || [])[b.dataset.opt] || '');
  if (e.target.closest('#int-resume')) { const r = $('#resume'); r && r.remove(); }
  if (e.target.closest('#int-restart,#int-restart2')) { FM.confirmModal('Start the interview over?', 'Your answers in this interview will be discarded. A confirmed profile is not affected.', 'Start over', () => { FM.interview.reset(); FM.render(); toast('Started a new interview.'); }); }
});
document.addEventListener('submit', e => { if (e.target.id !== 'int-form') return; e.preventDefault(); const i = $('#int-input'), v = i.value.trim(); if (!v) return; i.value = ''; send(v); });

/* ---------- review & confirm ---------- */
let draft = null, extracted = null;
const opt = (m, v) => Object.keys(m).map(k => `<option value="${k}" ${k === v ? 'selected' : ''}>${esc(m[k])}</option>`).join('');
const RANK = { conservative: 0, moderate: 1, aggressive: 2 };
const GATES = { conservative: [50, 60], moderate: [70, 75], aggressive: [85, 90] };

V.review = async () => {
  await loadInterview();
  if (!card) return { redirect: 'interview' };
  extracted = card.extracted_parameters;
  draft = { ...extracted, excluded_sectors: [...extracted.excluded_sectors], preferred_sectors: [...extracted.preferred_sectors], excluded_tickers: [...extracted.excluded_tickers] };
  const sel = (id, label, map, v, hint) => `<div class="field"><label for="${id}">${label}</label><select class="select" id="${id}" data-f="${id.slice(3)}">${opt(map, v)}</select>${hint ? `<span class="hint">${hint}</span>` : ''}</div>`;
  const ar = card.profile_summary_ar;
  return { shell: FM.S.profile ? 'app' : 'onb', crumbs: ['Interview', 'Review'], html: `${phead({ eyebrow: FM.S.profile ? 'New version' : 'Step 4 of 4', title: 'Review your profile', lead: 'This is what FinMind understood. Change anything that’s wrong, then confirm. Until you do, nothing uses it.', back: ['interview', 'Back to interview'] })}
 <div class="grid g-side" style="align-items:start">
  <form class="card solid stack" id="rv-form" style="gap:28px" novalidate>
   <div><h2 class="h2">Goals</h2></div>
   <div class="grid g2" style="gap:20px">${sel('rv-investment_goal', 'Investment goal', GOAL, draft.investment_goal)}${sel('rv-investment_horizon', 'Investment horizon', HORIZON, draft.investment_horizon)}</div>
   <hr class="divider">
   <div><h2 class="h2">Risk</h2><p class="meta">Derived from what you said about your money and how you react to losses.</p></div>
   <div class="grid g2" style="gap:20px">${sel('rv-risk_profile', 'Risk profile', RISK, draft.risk_profile, 'Raising it above what FinMind derived needs your explicit acknowledgement.')}${sel('rv-investment_experience', 'Experience', EXPERIENCE, draft.investment_experience)}</div>
   <div class="banner" style="background:var(--accent-tint);border-color:transparent"><div><div class="eyebrow">Gates for this risk profile</div><div class="big" style="margin-top:6px" id="rv-risk">${RISK[draft.risk_profile]}</div></div><div class="meta" style="max-width:34ch" id="rv-gates"></div></div>
   <label class="row" id="rv-disc-row" style="gap:10px;font-size:14px" hidden><input type="checkbox" id="rv-disc" style="width:18px;height:18px;accent-color:var(--ink)"> I understand a higher risk profile allows more volatile stocks than my answers suggested.</label>
   <hr class="divider">
   <div><h2 class="h2">Sectors and exclusions</h2><p class="meta">If you pick preferred sectors, only those sectors are evaluated. Excluded sectors and tickers are always blocked before scoring.</p></div>
   <div class="field"><span class="flabel">Preferred sectors</span><div class="chips" data-chips="preferred_sectors">${SECTORS.map(x => `<button type="button" class="chip" aria-pressed="${draft.preferred_sectors.includes(x)}" data-sec="${esc(x)}">${esc(x)}</button>`).join('')}</div></div>
   <div class="field"><span class="flabel">Excluded sectors</span><div class="chips" data-chips="excluded_sectors">${SECTORS.map(x => `<button type="button" class="chip neg" aria-pressed="${draft.excluded_sectors.includes(x)}" data-sec="${esc(x)}">${esc(x)}</button>`).join('')}</div><span class="err" id="rv-sec-err" hidden></span></div>
   <div class="field"><label for="rv-tickers">Excluded tickers</label><input class="input" id="rv-tickers" placeholder="For example ABUK, ORAS" value="${esc(draft.excluded_tickers.join(', '))}"><span class="hint">EGX codes, separated by commas.</span><span class="err" id="rv-tickers-err" hidden></span></div>
  </form>
  <aside class="stack" style="gap:var(--gap);position:sticky;top:120px">
   <section class="card"><div class="cardhead" style="margin-bottom:16px"><div><h2 class="h2">${esc(ar.title)}</h2><p class="meta">From the interviewer · updates as you edit</p></div></div><p class="ar" id="rv-ar" style="font-size:16.5px"></p><p class="ar meta" style="margin-top:10px">${esc(ar.recommendation_engine_impact)}</p></section>
   ${notice('Confirming creates a new profile version and logs it in your audit history. Learned preferences can never change your risk settings on their own.', 'acc')}
   <button class="btn primary lg block" id="rv-confirm">${ic('check')}Confirm profile</button>
  </aside>
 </div>`, init: syncReview };
};
function syncReview() {
  if (!$('#rv-form')) return;
  const [f, c] = GATES[draft.risk_profile];
  $('#rv-risk').textContent = RISK[draft.risk_profile];
  $('#rv-gates').innerHTML = `Stocks must be at or above the <b>${f}th</b> EGX30 liquidity percentile and at or below the <b>${c}th</b> ATR percentile.`;
  $('#rv-disc-row').hidden = !(RANK[draft.risk_profile] > RANK[extracted.risk_profile]);
  $('#rv-ar').innerHTML = FM.arSummary(draft);
}
document.addEventListener('change', e => { const s = e.target.closest('#rv-form select'); if (!s) return; draft[s.dataset.f] = s.value; syncReview(); });
document.addEventListener('click', e => {
  const c = e.target.closest('#rv-form [data-sec]'); if (c) { const list = c.parentElement.dataset.chips, x = c.dataset.sec, a = draft[list]; const i = a.indexOf(x); i < 0 ? a.push(x) : a.splice(i, 1); c.setAttribute('aria-pressed', i < 0); syncReview(); }
  const b = e.target.closest('#rv-confirm'); if (b) confirmProfile(b);
});
document.addEventListener('input', e => { if (e.target.id === 'rv-tickers') { draft.excluded_tickers = e.target.value.split(/[\s,،]+/).map(x => x.trim().toUpperCase()).filter(Boolean); } });

async function confirmProfile(btn) {
  let bad = null;
  const both = draft.preferred_sectors.filter(x => draft.excluded_sectors.includes(x)); const se = $('#rv-sec-err'); se.hidden = !both.length;
  if (both.length) { se.textContent = `${both.join(', ')} can’t be both preferred and excluded.`; bad = se; }
  const badT = draft.excluded_tickers.filter(t => !/^[A-Z0-9]{3,6}(\.CA)?$/.test(t)); const te = $('#rv-tickers-err'); te.hidden = !badT.length;
  if (badT.length) { te.textContent = `${badT.join(', ')} doesn’t look like an EGX code.`; bad = bad || $('#rv-tickers'); }
  const raised = RANK[draft.risk_profile] > RANK[extracted.risk_profile];
  if (raised && !$('#rv-disc').checked) { bad = bad || $('#rv-disc'); toast('Tick the acknowledgement to raise your risk profile.'); }
  if (bad) { bad.scrollIntoView({ block: 'center', behavior: FM.reduce ? 'auto' : 'smooth' }); return; }
  const overrides = {};
  ['risk_profile', 'investment_horizon', 'investment_goal', 'investment_experience'].forEach(k => { if (draft[k] !== extracted[k]) overrides[k] = draft[k]; });
  ['excluded_sectors', 'preferred_sectors', 'excluded_tickers'].forEach(k => { if (JSON.stringify([...draft[k]].sort()) !== JSON.stringify([...extracted[k]].sort())) overrides[k] = draft[k]; });
  const firstTime = !FM.S.profile;
  await FM.busy(btn, async () => {
    try {
      const res = await API.investor.confirm({ session_id: FM.interview.id, user_overrides: Object.keys(overrides).length ? overrides : null, accept_risk_disclaimer: raised });
      FM.profileChanged(res.profile); FM.interview.reset();
      toast(firstTime ? 'Profile confirmed. Your first recommendations are ready.' : `Profile v${res.profile.profile_version} confirmed.`);
      FM.firstReveal = firstTime;
      location.hash = firstTime ? 'recs' : 'profile-history';
    } catch (err) {
      toast(err.detail && err.detail.code === 'risk_disclaimer_required' ? 'Tick the acknowledgement to raise your risk profile.' : err.message);
    }
  });
}
})();

/* Profile (overview, constraints, history, audit, learned preferences) and Preferences. */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, esc, ic, f0, phead, tabs, empty, notice, toast, confirmModal, V, SECTORS, GOAL, HORIZON, RISK, EXPERIENCE } = FM;

const FIELDS = [['Risk profile', 'risk_profile', RISK], ['Goal', 'investment_goal', GOAL], ['Horizon', 'investment_horizon', HORIZON], ['Experience', 'investment_experience', EXPERIENCE], ['Preferred sectors', 'preferred_sectors'], ['Excluded sectors', 'excluded_sectors'], ['Excluded tickers', 'excluded_tickers']];
const show = (v, map) => Array.isArray(v) ? (v.length ? v.join(', ') : 'None') : v == null ? '—' : map ? (map[v] || v) : String(v);
const CHANGE = { initial_creation: 'Profile created from the interview', user_edit: 'Constraints edited', re_profiling: 'Profile replaced after a new interview', preference_update: 'Preferences updated' };
let pending = null;

V.profile = async (sub) => {
  const P = FM.S.profile;
  if (!P) return { crumbs: ['Profile'], html: `${phead({ eyebrow: 'Not confirmed yet', title: 'Profile', lead: 'Your profile appears here once you confirm it.' })}<div class="card">${empty('user', 'No confirmed profile', 'Finish the interview and confirm your profile. Until then, FinMind doesn’t use anything you said.', '<a class="btn primary" href="#interview">Continue the interview</a>')}</div>` };
  const [review, audit, prefs] = await Promise.all([API.investor.reviewStatus().catch(() => null), API.investor.audit(100).catch(() => []), API.investor.preferences().catch(() => [])]);
  const head = phead({ eyebrow: `Version ${P.profile_version} · confirmed ${FM.fdt(P.confirmed_at)}`, title: esc((FM.S.me && FM.S.me.full_name) || FM.S.me.email), lead: 'Your confirmed investor profile. Every change creates a new version, and every step is logged.', actions: `<a class="btn" href="#interview">${ic('chat')}Retake interview</a>` });
  const t = tabs('profile', [['', 'Overview'], ['constraints', 'Constraints'], ['history', 'History', audit.length], ['audit', 'Audit log', audit.length], ['learned', 'Learned preferences', prefs.filter(p => !p.user_validated).length || null]], sub || '');
  const reviewBanner = review && review.needs_review ? `<div class="banner"><div class="row" style="gap:16px"><span class="pill warn">Review</span><div><b>FinMind suggests reviewing your profile</b>${review.triggers.map(x => `<div class="meta ar">${esc(x.message_ar)}</div>`).join('')}</div></div><a class="btn sm" href="#interview">Review now</a></div>` : '';
  let body = '';
  if (!sub) {
    body = `${reviewBanner}<div class="grid g-main" style="align-items:start">
  <section class="surface-main">${FM.MOTIF}<div class="grid g2" style="gap:32px;margin-bottom:32px;align-items:end"><div style="grid-column:1/-1"><div class="eyebrow">Risk profile</div><div class="display" style="margin-top:10px">${RISK[P.risk_profile]}</div></div>
   <div><div class="row between"><span class="meta">Liquidity floor</span><b class="num">${f0(P.liquidity_floor_pct)}th pct</b></div><div class="meter" style="margin-top:8px"><i style="width:${P.liquidity_floor_pct}%"></i></div></div><div><div class="row between"><span class="meta">Max ATR percentile</span><b class="num">${f0(P.max_atr_pctl_cap)}th</b></div><div class="meter" style="margin-top:8px"><i style="width:${P.max_atr_pctl_cap}%;background:var(--warn)"></i></div></div></div>
   <hr class="divider" style="margin-bottom:28px"><dl class="kv three"><div><dt>Goal</dt><dd>${GOAL[P.investment_goal]}</dd></div><div><dt>Horizon</dt><dd>${HORIZON[P.investment_horizon]}</dd></div><div><dt>Experience</dt><dd>${EXPERIENCE[P.investment_experience]}</dd></div><div><dt>Preferred sectors</dt><dd>${esc(show(P.preferred_sectors))}</dd></div><div><dt>Excluded sectors</dt><dd>${esc(show(P.excluded_sectors))}</dd></div><div><dt>Excluded tickers</dt><dd>${esc(show(P.excluded_tickers))}</dd></div></dl></section>
  <section class="plain"><div class="cardhead" style="margin-bottom:16px"><h2 class="h2">ملخص ملفك</h2><span class="pill">Arabic</span></div><p class="ar" style="font-size:16.5px">${FM.arSummary(P)}</p></section></div>`;
  } else if (sub === 'constraints') {
    const d = pending || (pending = { preferred_sectors: [...P.preferred_sectors], excluded_sectors: [...P.excluded_sectors], excluded_tickers: [...P.excluded_tickers], reason: '' });
    body = `<div class="grid g-side" style="align-items:start"><form class="card solid stack" id="cs-form" style="gap:26px" novalidate>
   <div><h2 class="h2">Sectors and tickers</h2><p class="meta">Risk, goal, horizon and experience come from your interview and change only by retaking it.</p></div>
   <div class="field"><span class="flabel">Preferred sectors</span><span class="hint">If you choose any, only these sectors are evaluated.</span><div class="chips" data-cs="preferred_sectors">${SECTORS.map(x => `<button type="button" class="chip" aria-pressed="${d.preferred_sectors.includes(x)}" data-sec="${esc(x)}">${esc(x)}</button>`).join('')}</div></div>
   <div class="field"><span class="flabel">Excluded sectors</span><div class="chips" data-cs="excluded_sectors">${SECTORS.map(x => `<button type="button" class="chip neg" aria-pressed="${d.excluded_sectors.includes(x)}" data-sec="${esc(x)}">${esc(x)}</button>`).join('')}</div><span class="err" id="cs-sec-err" hidden></span></div>
   <div class="field"><label for="cs-tickers">Excluded tickers</label><input class="input" id="cs-tickers" value="${esc(d.excluded_tickers.join(', '))}" placeholder="For example ABUK"><span class="err" id="cs-t-err" hidden></span></div>
   <div class="field"><label for="cs-reason">Reason for the change <span class="meta">(optional)</span></label><textarea class="textarea" id="cs-reason" maxlength="500" placeholder="For example: I no longer want exposure to fertilizer companies.">${esc(d.reason)}</textarea></div>
   <div class="row"><button class="btn primary lg" type="submit" id="cs-save">Save as version ${P.profile_version + 1}</button><button class="btn ghost lg" type="button" id="cs-reset">Reset</button></div></form>
   <aside class="stack">${notice('Saving creates version ' + (P.profile_version + 1) + ' and logs the change. Recommendations are re-evaluated with it right away.', 'acc')}<div class="plain"><div class="meta">Fixed by your interview</div><dl class="kv" style="margin-top:16px"><div><dt>Risk profile</dt><dd>${RISK[P.risk_profile]}</dd></div><div><dt>Horizon</dt><dd>${HORIZON[P.investment_horizon]}</dd></div></dl></div></aside></div>`;
  } else if (sub === 'history') {
    body = `<section class="plain"><div class="cardhead"><div><h2 class="h2">Versions</h2><p class="meta">Each confirmed change, newest first, with what changed.</p></div></div>${audit.length ? `<div class="timeline">${audit.map((x, i) => { const prev = x.previous_state || {}, next = x.new_state || {}; const diffs = FIELDS.filter(([, k]) => JSON.stringify(prev[k]) !== JSON.stringify(next[k]) && x.previous_state);
      return `<div class="tl"><span class="nd ${i === 0 ? 'on' : ''}">v${esc(next.profile_version || '')}</span><div><div class="row wrap" style="gap:10px"><b>${esc(CHANGE[x.change_type] || FM.sentence(x.change_type))}</b>${i === 0 ? '<span class="pill pos">Active</span>' : '<span class="pill">Superseded</span>'}</div><div class="meta">${FM.fdt(x.created_at)} · by ${esc(x.changed_by)}</div>${x.reason ? `<div class="meta">“${esc(x.reason)}”</div>` : ''}${diffs.length ? `<table class="tbl diff" style="margin-top:10px"><tbody>${diffs.map(([l, k, map]) => `<tr><td>${l}</td><td class="chg" style="white-space:normal"><span class="diffold">${esc(show(prev[k], map))}</span>${esc(show(next[k], map))}</td></tr>`).join('')}</tbody></table>` : ''}</div></div>`; }).join('')}</div>` : empty('sliders', 'No history yet', 'Changes appear here once your profile changes.')}</section>`;
  } else if (sub === 'audit') {
    body = `<section class="card"><div class="cardhead"><div><h2 class="h2">Audit log</h2><p class="meta">Every change to your profile, newest first. Entries can’t be edited or deleted.</p></div></div>${audit.length ? `<div class="tablewrap"><table class="tbl"><thead><tr><th>When</th><th>Event</th><th>By</th><th>Version</th><th class="hide-m">Reason</th></tr></thead><tbody>${audit.map(x => `<tr><td>${FM.fdt(x.created_at)}</td><td style="white-space:normal;min-width:220px">${esc(CHANGE[x.change_type] || FM.sentence(x.change_type))}</td><td><span class="pill ${x.changed_by === 'user' ? 'acc' : ''}">${esc(FM.sentence(x.changed_by))}</span></td><td>v${esc((x.new_state || {}).profile_version || '—')}</td><td class="hide-m meta" style="white-space:normal">${esc(x.reason || '—')}</td></tr>`).join('')}</tbody></table></div>` : empty('db', 'Nothing logged yet', 'Events appear here as soon as your profile changes.')}</section>`;
  } else {
    body = `${notice('Learned preferences come from your feedback on recommendations. They never change your risk profile, horizon or exclusions on their own.', 'acc')}
  <section class="card"><div class="list">${prefs.map(l => `<div class="li" style="align-items:flex-start"><div style="min-width:0"><div class="row wrap" style="gap:10px"><b style="font-size:16px">${esc(FM.sentence(l.preference_key))}</b><span class="pill ${l.user_validated ? 'pos' : 'warn'}">${l.user_validated ? 'Validated' : 'Suggested'}</span></div><div class="meta" style="margin-top:6px">${esc(Object.entries(l.preference_value || {}).map(([k, v]) => `${FM.sentence(k)}: ${Array.isArray(v) ? v.join(', ') : v}`).join(' · '))}</div><div class="meta">Source: ${esc(FM.sentence(l.source_event))} · updated ${FM.fdt(l.updated_at)}</div></div>
   <div class="row" style="gap:10px;flex:none;min-width:170px"><span class="meta" style="white-space:nowrap">Confidence</span><div class="meter" style="flex:1"><i style="width:${Math.round(l.confidence_score * 100)}%"></i></div><b class="num">${Math.round(l.confidence_score * 100)}%</b></div></div>`).join('') || empty('sliders', 'No learned preferences yet', 'They appear when you give feedback on recommendations with the thumbs buttons.')}</div></section>`;
  }
  return { crumbs: ['Profile', sub ? { constraints: 'Constraints', history: 'History', audit: 'Audit log', learned: 'Learned preferences' }[sub] : 'Overview'], html: head + t + body };
};
document.addEventListener('click', e => {
  const c = e.target.closest('#cs-form [data-sec]'); if (c) { const list = c.parentElement.dataset.cs, x = c.dataset.sec, a = pending[list], i = a.indexOf(x); i < 0 ? a.push(x) : a.splice(i, 1); c.setAttribute('aria-pressed', i < 0); }
  if (e.target.closest('#cs-reset')) { pending = null; FM.render(); }
});
document.addEventListener('input', e => { if (e.target.id === 'cs-tickers') pending.excluded_tickers = e.target.value.split(/[\s,،]+/).map(x => x.trim().toUpperCase()).filter(Boolean); if (e.target.id === 'cs-reason') pending.reason = e.target.value; });
document.addEventListener('submit', e => {
  if (e.target.id !== 'cs-form') return; e.preventDefault(); const d = pending, P = FM.S.profile; let bad = false;
  const both = d.preferred_sectors.filter(x => d.excluded_sectors.includes(x)); const se = $('#cs-sec-err'); se.hidden = !both.length; if (both.length) { se.textContent = `${both.join(', ')} can’t be both preferred and excluded.`; bad = true; }
  const bt = d.excluded_tickers.filter(t => !/^[A-Z0-9]{3,6}(\.CA)?$/.test(t)); const te = $('#cs-t-err'); te.hidden = !bt.length; if (bt.length) { te.textContent = `${bt.join(', ')} doesn’t look like an EGX code.`; bad = true; }
  if (bad) { toast('Fix the highlighted fields first.'); return; }
  const same = ['preferred_sectors', 'excluded_sectors', 'excluded_tickers'].every(k => JSON.stringify([...d[k]].sort()) === JSON.stringify([...P[k]].sort()));
  if (same) { toast('Nothing changed yet.'); return; }
  const v = P.profile_version + 1;
  confirmModal(`Save version ${v}?`, `Recommendations will start using the new sectors and tickers. The change is logged in your audit history.`, 'Save version ' + v, async () => {
    try {
      const np = await API.investor.updateConstraints({ preferred_sectors: d.preferred_sectors, excluded_sectors: d.excluded_sectors, excluded_tickers: d.excluded_tickers, reason: d.reason || null });
      FM.profileChanged(np); pending = null; location.hash = 'profile-history'; toast(`Version ${np.profile_version} is active.`);
    } catch (err) { toast(err.message); }
  }, { danger: false });
});

/* ---------- preferences ---------- */
V.prefs = async () => ({ crumbs: ['Preferences'], html: `${phead({ eyebrow: 'Account', title: 'Preferences', lead: 'How FinMind looks on this device, and your account.' })}
 <div class="grid g2" style="align-items:start">
  <section class="card stack" style="gap:28px"><div><h2 class="h2">Appearance</h2><p class="meta">Saved on this device.</p></div>
   <div class="field"><span class="flabel">Theme</span><div class="seg" id="theme-seg" role="group" aria-label="Theme">${['system', 'light', 'dark'].map(m => `<button data-theme="${m}" aria-pressed="false">${m[0].toUpperCase() + m.slice(1)}</button>`).join('')}</div></div>
   <div class="field"><span class="flabel">Language</span><div class="seg" role="group" aria-label="Language"><button aria-pressed="true">English</button><button disabled title="Coming soon">العربية · coming soon</button></div><span class="hint">The interview and explanations are already in Arabic.</span></div></section>
  <section class="card stack" style="gap:16px"><div><h2 class="h2">Account</h2></div><dl class="kv"><div><dt>Name</dt><dd>${esc(FM.S.me.full_name || '—')}</dd></div><div><dt>Email</dt><dd>${esc(FM.S.me.email)}</dd></div><div><dt>Role</dt><dd>${esc(FM.sentence(FM.S.me.role))}</dd></div><div><dt>Member since</dt><dd>${FM.fdy(FM.S.me.created_at)}</dd></div></dl><div><button class="btn" data-act="signout">${ic('out')}Sign out</button></div></section>
 </div>`, init() { FM.syncThemeSeg(); } });
})();

/* App shell: navigation, async router, account menu, palette source. */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, $$, esc, ic, LOGO, LOGO_INK, wordmark, toast, V } = FM;

const NAV = [
  ['Workspace', [['home', 'Home', 'home'], ['recs', 'Recommendations', 'recs'], ['assistant', 'Assistant', 'asst']]],
  ['Markets', [['markets', 'Markets', 'markets'], ['news', 'News', 'news'], ['alerts', 'Alerts', 'bell']]],
  ['Account', [['profile', 'Profile', 'user'], ['interview', 'Interview', 'chat'], ['prefs', 'Preferences', 'sliders']]],
  ['Admin', [['admin', 'Admin', 'admin']]],
];
const LOCKED = new Set(['recs', 'rec', 'markets', 'stock', 'alerts']);
const NAVOF = { stock: 'markets', rec: 'recs', review: 'interview' };
const isAdmin = () => FM.S.me && FM.S.me.role === 'admin';

function navItem([k, label, icon], cur) {
  const locked = !FM.S.profile && LOCKED.has(k); const n = k === 'alerts' && !locked ? FM.unread() : 0;
  return `<a class="nav${locked ? ' locked' : ''}" href="#${k}" ${cur === k ? 'aria-current="page"' : ''} title="${label}${locked ? ' (confirm your profile to unlock)' : ''}">${ic(icon)}<span class="lbl">${label}</span>${locked ? ic('lock', 'i lock') : ''}${n ? `<span class="count" data-unread>${n}</span>` : ''}</a>`;
}
let railPin = (() => { try { const v = localStorage.getItem('fm-rail'); return v === null ? null : v === '1'; } catch (e) { return null; } })();
const railOpen = () => innerWidth >= 1200 && (railPin === null ? true : railPin);
function applyRail() { const o = railOpen(); $('#app').classList.toggle('rail-open', o); const b = $('#rail-pin'); if (b) { b.setAttribute('aria-pressed', o); b.setAttribute('aria-label', o ? 'Collapse sidebar ([)' : 'Keep sidebar open ([)'); b.title = b.getAttribute('aria-label'); } }
function toggleRail() { railPin = !railOpen(); try { localStorage.setItem('fm-rail', railPin ? '1' : '0'); } catch (e) { } applyRail(); if (!railPin && document.activeElement) document.activeElement.blur(); setTimeout(() => window.dispatchEvent(new Event('resize')), 280); }
document.addEventListener('click', e => { if (e.target.closest('#rail-pin')) toggleRail(); });
document.addEventListener('keydown', e => { if (e.key === '[' && !e.metaKey && !e.ctrlKey && !e.altKey && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && $('#app').dataset.shell === 'app') { e.preventDefault(); toggleRail(); } });
let railW = innerWidth; window.addEventListener('resize', () => { if ((innerWidth >= 1200) !== (railW >= 1200)) { railW = innerWidth; applyRail(); } });

function renderNav(cur) {
  const P = FM.S.profile, groups = NAV.filter(([g]) => g !== 'Admin' || isAdmin());
  $('#side').innerHTML = `<div class="brand">${LOGO}${wordmark()}<button class="iconbtn railpin" id="rail-pin" aria-pressed="false">${ic('pin')}</button></div>` + groups.map(([g, items]) => `<div class="navlabel">${g}</div>` + items.map(i => navItem(i, cur)).join('')).join('') +
    `<div class="side-foot"><span class="avatar">${esc(FM.initials())}</span><div><b>${esc((FM.S.me && (FM.S.me.full_name || FM.S.me.email)) || '')}</b><span>${P ? `Profile v${P.profile_version} · ${FM.RISK[P.risk_profile]}` : 'Profile not confirmed'}</span></div></div>`;
  $('#bottombar').innerHTML = [['home', 'Home', 'home'], ['recs', 'Picks', 'recs'], ['markets', 'Markets', 'markets'], ['alerts', 'Alerts', 'bell']].map(i => navItem(i, cur)).join('') + `<button class="nav" id="more-btn">${ic('more')}<span class="lbl">More</span></button>`;
  applyRail();
  $$('[data-initials]').forEach(el => el.textContent = FM.initials());
  $$('.topbar [data-unread]').forEach(el => { const n = FM.unread(); el.textContent = n; el.hidden = !n || !P; });
  const chip = $('#data-chip'), m = FM.S.market;
  if (m && m.as_of) { const fresh = m.stocks.filter(s => s.sessions_behind === 0).length; chip.hidden = false; chip.innerHTML = `<i class="dot ${fresh === m.count ? 'pos' : 'warn'}"></i>Data ${FM.fd(m.as_of)} · ${fresh}/${m.count} fresh`; chip.title = 'Latest stored end-of-day close'; }
  else chip.hidden = true;
}
document.addEventListener('click', e => { if (e.target.closest('#more-btn')) FM.openDrawer('Menu', `<div class="stack" style="gap:4px">${NAV.filter(([g]) => g !== 'Admin' || isAdmin()).flatMap(g => g[1]).map(([k, l, i]) => `<a class="btn ghost" style="justify-content:flex-start;height:52px" href="#${k}">${ic(i)}${l}</a>`).join('')}</div>`); });

function renderOnbBar(base) {
  const steps = [['Account', 'login'], ['Welcome', 'welcome'], ['Interview', 'interview'], ['Review', 'review']]; const idx = steps.findIndex(s => s[1] === base);
  $('#onbbar').innerHTML = `<div class="row" style="gap:12px">${LOGO_INK}${wordmark('var(--ink)', 16)}</div>
 <ol class="stepper" style="list-style:none;margin:0;padding:0">${steps.map(([l], i) => `${i ? '<li class="bar" aria-hidden="true"></li>' : ''}<li class="st ${i < idx ? 'done' : i === idx ? 'cur' : ''}" ${i === idx ? 'aria-current="step"' : ''}><i>${i < idx ? '✓' : i + 1}</i><span>${l}</span></li>`).join('')}</ol>
 <button class="btn ghost sm" data-act="signout">Sign out</button>`;
}

/* Palette: pages + EGX30 stocks + alerts. */
const PAGES = [['home', 'Home'], ['recs', 'Recommendations'], ['recs-evaluate', 'Evaluate a stock'], ['recs-history', 'Recommendation history'], ['markets', 'Markets'], ['news', 'News'], ['news-search', 'Search news'], ['news-ask', 'Ask the News agent'], ['assistant', 'Assistant'], ['alerts', 'Alerts inbox'], ['alerts-rules', 'Alert rules'], ['profile', 'Profile'], ['profile-constraints', 'Edit constraints'], ['profile-history', 'Profile history'], ['profile-audit', 'Audit log'], ['profile-learned', 'Learned preferences'], ['interview', 'Interview'], ['prefs', 'Preferences']];
FM.setPaletteSource(() => [
  ...PAGES.concat(isAdmin() ? [['admin', 'Admin · monitoring runs'], ['admin-data', 'Admin · data health']] : []).map(([h, l]) => ({ g: 'Pages', label: l, hint: 'Page', run: () => { location.hash = h; } })),
  ...((FM.S.market && FM.S.market.stocks) || []).map(s => ({ g: 'EGX30 stocks', label: `${s.symbol} · ${s.name_en || ''}`, hint: s.last_close != null ? 'EGP ' + FM.f2(s.last_close) : '', run: () => { location.hash = 'stock-' + s.symbol; } })),
  ...(FM.S.alerts || []).map(a => ({ g: 'Alerts', label: `${FM.symbolOf(a.ticker)} · ${a.reason}`, hint: FM.fd(a.created_at), run: () => { location.hash = 'alerts'; setTimeout(() => FM.openAlert(a.id), 400); } })),
]);

/* Account menu */
$('#avatar-btn').addEventListener('click', e => { e.stopPropagation(); const me = FM.S.me || {}; $('#avatar-menu').innerHTML = `<div class="who"><b>${esc(me.full_name || '')}</b>${esc(me.email || '')}</div><hr><a href="#profile">${ic('user')}Profile</a><a href="#prefs">${ic('sliders')}Preferences</a><hr><button data-act="signout">${ic('out')}Sign out</button>`; FM.toggleMenu(e.currentTarget, $('#avatar-menu')); });
function signOut(msg) { API.setToken(null); FM.resetSession(); FM.setAuthMode('signin'); location.hash = 'login'; render(); if (msg) toast(msg); }
document.addEventListener('click', e => { const a = e.target.closest('[data-act]'); if (!a) return; if (a.dataset.act === 'signout') signOut('Signed out.'); if (a.dataset.act === 'reload') render(); });
API.onUnauthorized(() => { if (FM.S.me) signOut('Your session expired. Sign in again.'); });

/* ---------- router ---------- */
const PUBLIC = new Set(['login']);
function route() {
  const h = (location.hash || '').slice(1); const parts = h.split('-'); const base = parts[0] || '', a = parts[1], b = parts[2];
  if (!API.hasToken()) return { base: 'login' };
  if (!base || base === 'login') return { base: FM.S.profile ? 'home' : 'welcome' };
  if (!V[base]) return { base: 'home' };
  return { base, a, b };
}
let navCur = 'home', lastHash = '', seq = 0;
async function render() {
  const my = ++seq;
  const page = $('#page');
  try {
    if (API.hasToken() && !FM.S.me) {
      page.innerHTML = `<div class="loading-page">${FM.skeleton(64)}${FM.skeleton(320)}</div>`;
      await FM.loadSession();
      FM.market().then(() => { if (my === seq && $('#app').dataset.shell === 'app') renderNav(navCur); }).catch(() => { });
      if (FM.S.profile) FM.alerts().then(() => { if (my === seq && $('#app').dataset.shell === 'app') renderNav(navCur); }).catch(() => { });
    }
  } catch (err) {
    if (err.status === 401) return; // onUnauthorized already signed out
    page.innerHTML = FM.errorBox(err); return;
  }
  if (my !== seq) return;
  const r = route(); const want = r.base + (r.a ? '-' + r.a : '') + (r.b ? '-' + r.b : '');
  const shellGuess = PUBLIC.has(r.base) ? 'auth' : (['welcome', 'interview', 'review'].includes(r.base) && !FM.S.profile) ? 'onb' : 'app';
  if (shellGuess === 'app') { $('#app').dataset.shell = 'app'; navCur = NAVOF[r.base] || r.base; renderNav(navCur); }
  const changed = lastHash !== want;
  if (changed && shellGuess !== 'auth') page.innerHTML = `<div class="loading-page">${FM.skeleton(90)}${FM.skeleton(280)}${FM.skeleton(180)}</div>`;
  let view;
  try { view = await V[r.base](r.a, r.b); }
  catch (err) { if (my !== seq) return; if (err.status === 401) return; view = { crumbs: [r.base], html: FM.errorBox(err) }; console.error(err); }
  if (my !== seq) return;
  if (view.redirect) { location.replace('#' + view.redirect); return; }
  const shell = view.shell || 'app'; const app = $('#app'); app.dataset.shell = shell;
  navCur = NAVOF[r.base] || r.base;
  if (shell === 'app') { renderNav(navCur); $('#crumbs').innerHTML = (view.crumbs || []).map((c, i, arr) => i === arr.length - 1 ? `<b>${esc(c)}</b>` : `<span>${esc(c)}</span><span aria-hidden="true">/</span>`).join(''); }
  if (shell === 'onb') renderOnbBar(r.base);
  page.innerHTML = `<div class="view" style="display:contents">${view.html}</div>`;
  document.title = r.base === 'login' ? 'FinMind Workspace' : `${(view.crumbs || ['FinMind']).slice(-1)[0]} · FinMind Workspace`;
  if ((location.hash || '').slice(1) !== want) history.replaceState(null, '', '#' + want);
  lastHash = want;
  view.init && view.init(); FM.mountCharts();
  if (changed) window.scrollTo({ top: 0, behavior: 'auto' });
}
FM.render = render;
window.addEventListener('hashchange', () => { FM.closeDrawer(); FM.closePal(); FM.closeMenus(); render(); });
render();
/* top bar picks up its glass only once the page scrolls */
const tb = $('.topbar'); const on = () => tb.classList.toggle('scrolled', window.scrollY > 8); window.addEventListener('scroll', on, { passive: true }); on();
})();

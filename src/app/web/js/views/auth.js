/* Sign in / create account (real JWT auth) and the welcome slides. */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, esc, ic, LOGO, wordmark, MOTIF, spark, toast, V } = FM;

let authMode = 'signin';

V.login = async () => {
  const c = authMode === 'create';
  return { shell: 'auth', html: `<div class="auth">
 <section class="auth-brand" aria-label="About FinMind" style="color:var(--side-hi)"><div class="glow"></div><div class="glow2"></div>${MOTIF}
  <div class="row" style="gap:14px;position:relative">${LOGO}${wordmark('#f3f2ef', 20)}</div>
  <div style="position:relative"><div class="eyebrow" style="color:var(--accent-2)">For investors on the Egyptian Exchange</div><h1 style="margin-top:16px">See the EGX through your own profile.</h1><p>FinMind interviews you in Arabic, checks every stock against fixed technical and profile rules, and explains each result with the data it used.</p></div>
  <div class="props"><div><b>Profile first</b><span>A short interview in Arabic decides what fits you.</span></div><div><b>Rules, not hunches</b><span>Data quality, liquidity and risk gates run before any score.</span></div><div><b>Explained</b><span>Every result cites its snapshot, data date and profile version.</span></div></div>
 </section>
 <section class="auth-form"><div class="box">
  <div class="stack" style="gap:10px"><div class="eyebrow">${c ? 'New to FinMind' : 'Welcome back'}</div><h2 class="h1" style="font-size:36px">${c ? 'Create your account' : 'Sign in to FinMind'}</h2><p class="sub">${c ? 'It takes about four minutes, including the interview.' : 'Pick up where you left off.'}</p></div>
  <div class="seg" role="group" aria-label="Sign in or create account" style="align-self:flex-start"><button data-auth="signin" aria-pressed="${!c}">Sign in</button><button data-auth="create" aria-pressed="${c}">Create account</button></div>
  <form id="auth-form" class="stack" style="gap:18px" novalidate>
   ${c ? `<div class="field"><label for="au-name">Full name</label><input class="input" id="au-name" autocomplete="name"><span class="err" id="au-name-err" hidden>Enter your name.</span></div>` : ''}
   <div class="field"><label for="au-email">Email</label><input class="input" id="au-email" type="email" autocomplete="email" placeholder="you@example.com"><span class="err" id="au-email-err" hidden>Enter an email address like name@example.com.</span></div>
   <div class="field"><label for="au-pass">Password</label><input class="input" id="au-pass" type="password" autocomplete="${c ? 'new-password' : 'current-password'}"><span class="${c ? 'hint' : 'err'}" id="au-pass-err" ${c ? '' : 'hidden'}>${c ? 'At least 8 characters.' : 'Passwords are at least 8 characters.'}</span></div>
   <label class="row" style="gap:10px;font-size:14px"><input type="checkbox" id="au-remember" checked style="width:18px;height:18px;accent-color:var(--ink)"> Keep me signed in on this device</label>
   <p class="formerr" id="au-error" role="alert" hidden></p>
   <button class="btn primary lg block" type="submit" id="au-submit">${c ? 'Create account' : 'Sign in'}</button>
  </form>
  <p class="meta" style="text-align:center;border-top:1px solid var(--line);padding-top:20px">FinMind gives information, not personal investment advice.</p>
 </div></section></div>`,
  init() {
    $('#auth-form').addEventListener('submit', async e => {
      e.preventDefault(); let ok = true;
      const show = (id, bad) => { $('#' + id).setAttribute('aria-invalid', bad); const er = $('#' + id + '-err'); if (er && er.classList.contains('err')) er.hidden = !bad; if (bad && ok) { $('#' + id).focus(); ok = false; } };
      if (c) show('au-name', !$('#au-name').value.trim());
      show('au-email', !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test($('#au-email').value.trim()));
      const pw = $('#au-pass').value; const badPw = pw.length < 8;
      $('#au-pass').setAttribute('aria-invalid', badPw); if (badPw) { if (c) $('#au-pass-err').className = 'err'; else $('#au-pass-err').hidden = false; if (ok) { $('#au-pass').focus(); ok = false; } }
      if (!ok) return;
      const email = $('#au-email').value.trim(), errEl = $('#au-error'); errEl.hidden = true;
      await FM.busy($('#au-submit'), async () => {
        try {
          if (c) await API.auth.register(email, pw, $('#au-name').value.trim());
          const { access_token } = await API.auth.login(email, pw);
          API.setToken(access_token, $('#au-remember').checked);
          FM.resetSession(); await FM.loadSession(true);
          toast(c ? `Account created. Welcome, ${FM.firstName()}.` : `Signed in as ${email}`);
          location.hash = FM.S.profile ? 'home' : 'welcome';
        } catch (err) {
          errEl.textContent = err.status === 401 ? 'That email and password don’t match an account.' : err.status === 409 ? 'An account with this email already exists. Sign in instead.' : err.message;
          errEl.hidden = false;
        }
      });
    });
  } };
};
document.addEventListener('click', e => { const a = e.target.closest('[data-auth]'); if (a) { authMode = a.dataset.auth; FM.render(); } });
FM.setAuthMode = m => { authMode = m; };

/* ---------- welcome ---------- */
let slide = 0;
const SLIDES = [
  ['Step 1 · You', 'FinMind starts by understanding you', 'A few short questions in Arabic about your goal, horizon, and how much risk you can and want to take. Nothing is used until you review and confirm it.',
    () => `<div class="mini chatmini"><div class="msg bot">ما هو هدفك الأساسي من الاستثمار؟</div><div class="msg me">تنمية رأس المال</div><div class="msg bot">ما هي المدة الزمنية التي تنوي ترك أموالك مستثمرة فيها؟</div></div><div class="chips">${['قصير الأجل', 'متوسط الأجل', 'طويل الأجل'].map((c, i) => `<span class="chip" ${i === 2 ? 'aria-pressed="true"' : ''}>${c}</span>`).join('')}</div>`],
  ['Step 2 · Rules', 'Every EGX30 stock goes through the same gates', 'Data quality first, then your exclusions, liquidity and your risk band. Only then do the technical families count, and the decision never rests on one score.',
    () => `<div class="mini"><div class="list">${[['Data quality', 'Valid snapshot'], ['Your exclusions', 'Sector allowed'], ['Liquidity', 'Above your floor']].map(([n, m]) => `<div class="gate"><span class="gi pass">✓</span><div><b>${n}</b><div class="meta">${m}</div></div></div>`).join('')}</div></div>`],
  ['Step 3 · Explained', 'Every answer shows its sources', 'Explanations cite the snapshot, news and profile version they used, with the data date. If something is missing or stale, FinMind says so instead of guessing.',
    () => `<div class="mini"><p class="ar" style="font-size:15.5px">اجتاز السهم كل البوابات، ودرجة الاتجاه أعلى من الحد الأدنى المطلوب لملفك.</p><div class="row wrap" style="gap:6px;margin-top:12px"><span class="pill acc">Snapshot</span><span class="pill acc">News</span><span class="pill">Profile v1</span></div></div>`],
];
V.welcome = async () => {
  const s = SLIDES[slide], last = slide === SLIDES.length - 1;
  return { shell: FM.S.profile ? 'app' : 'onb', crumbs: ['Welcome'], html: `<div class="welcome"><div class="card solid slide reveal" style="padding:56px">
  <div class="art">${s[3]()}</div>
  <div class="stack" style="gap:20px"><div class="eyebrow">${s[0]}</div><h1 class="h1">${slide === 0 ? `Hi ${esc(FM.firstName())}. ` : ''}${s[1]}</h1><p class="lead">${s[2]}</p>
   <div class="row between" style="margin-top:16px"><div class="dots" aria-label="Slide ${slide + 1} of ${SLIDES.length}">${SLIDES.map((_, i) => `<i class="${i === slide ? 'on' : ''}"></i>`).join('')}</div>
   <div class="row">${slide ? `<button class="btn ghost" data-slide="-1">Back</button>` : ''}${last ? `<a class="btn primary lg" href="#interview">Start your interview ${ic('arrowR')}</a>` : `<button class="btn primary lg" data-slide="1">Next ${ic('arrowR')}</button>`}</div></div>
  </div></div>
  <p class="meta" style="text-align:center;margin-top:24px">About 3 minutes · You can stop and continue later</p></div>` };
};
document.addEventListener('click', e => { const b = e.target.closest('[data-slide]'); if (b) { slide = Math.max(0, Math.min(SLIDES.length - 1, slide + +b.dataset.slide)); FM.render(); } });
})();

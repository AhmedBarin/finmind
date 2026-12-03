/* Session state, cached API loaders and shared domain labels. */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { esc, f1, f0, num, sentence } = FM;

/* ---------- labels (values match the backend enums) ---------- */
const GOAL = { growth: 'Capital growth', income: 'Regular dividend income', capital_preservation: 'Capital preservation', speculation: 'Short-term speculation' };
const HORIZON = { short: 'Short · days to weeks', medium: 'Medium · 1–6 months', long: 'Long · over 6 months' };
const RISK = { conservative: 'Conservative', moderate: 'Moderate', aggressive: 'Aggressive' };
const EXPERIENCE = { beginner: 'Beginner', intermediate: 'Intermediate', advanced: 'Advanced' };
const AR = {
  goal: { growth: 'تنمية رأس المال', income: 'دخل دوري من التوزيعات', capital_preservation: 'الحفاظ على رأس المال', speculation: 'المضاربة السريعة' },
  horizon: { short: 'قصير الأجل', medium: 'متوسط الأجل (من شهر إلى ٦ أشهر)', long: 'طويل الأجل (أكثر من ٦ أشهر)' },
  risk: { conservative: 'متحفظ', moderate: 'معتدل', aggressive: 'مرتفع' },
  experience: { beginner: 'مبتدئ', intermediate: 'متوسط الخبرة', advanced: 'متقدم' },
  sector: { 'Banks': 'البنوك', 'Non-Bank Financial Services': 'الخدمات المالية غير المصرفية', 'Real Estate': 'العقارات', 'Telecommunications': 'الاتصالات', 'Technology': 'التكنولوجيا', 'Food & Beverages': 'الأغذية والمشروبات', 'Healthcare & Pharmaceuticals': 'الرعاية الصحية والأدوية', 'Basic Resources': 'الموارد الأساسية', 'Chemicals & Fertilizers': 'الكيماويات والأسمدة', 'Construction & Building Materials': 'المقاولات ومواد البناء', 'Industrial Goods': 'السلع الصناعية', 'Energy': 'الطاقة', 'Tourism & Leisure': 'السياحة والترفيه', 'Textiles': 'المنسوجات', 'Tobacco': 'التبغ', 'Gambling & Alcohol': 'القمار والكحول' },
};
/* Canonical sector names. Keep in sync with app.investor.extraction.SECTOR_KEYWORDS
   and app.companies.catalog.EGX_COMPANY_SECTORS: the engine compares them as text. */
const SECTORS = ['Banks', 'Non-Bank Financial Services', 'Real Estate', 'Telecommunications', 'Technology', 'Food & Beverages', 'Healthcare & Pharmaceuticals', 'Basic Resources', 'Chemicals & Fertilizers', 'Construction & Building Materials', 'Industrial Goods', 'Energy', 'Tourism & Leisure', 'Textiles', 'Tobacco', 'Gambling & Alcohol'];

/* Recommendation decisions: [label, pill class, glyph] */
const DEC = {
  BUY: ['Buy setup', 'pos', '▲'], WATCH: ['Watch', 'warn', '●'], AVOID: ['Avoid', 'neg', '▼'],
  EXCLUDED: ['Excluded', 'neg', '✕'], NO_RECOMMENDATION: ['No recommendation', '', '–'],
};
const DEC_ORDER = { BUY: 0, WATCH: 1, AVOID: 2, EXCLUDED: 3, NO_RECOMMENDATION: 4 };
const decPill = (d, lg) => { const x = DEC[d] || DEC.NO_RECOMMENDATION; return `<span class="pill ${x[1]}${lg ? ' lg' : ''}">${x[2]} ${x[0]}</span>`; };
const CONF = { High: 'pos', Medium: 'acc', Low: '' };
const confPill = c => `<span class="pill ${CONF[c] || ''}">${esc(c || '—')} confidence</span>`;

/* Mirrors app.recommendation.results._REASON_TEXT. */
const REASON = {
  trend: 'Price and moving-average alignment need to improve.',
  momentum: 'Momentum needs to improve for a better entry.',
  volume: 'Volume confirmation is needed.',
  support_resistance: 'The price needs more room from resistance or a better support entry.',
  volatility: 'Volatility needs to fall within your risk limit.',
  extreme_volatility: 'Volatility must fall below the extreme-risk level.',
  liquidity_rank_unavailable: 'A valid EGX liquidity rank is required.',
  volatility_percentile_unavailable: 'A valid volatility percentile is required.',
  valid_snapshot_missing: 'A valid technical snapshot is required.',
  active_profile_missing: 'A confirmed investor profile is required.',
  stale_snapshot: 'The latest technical snapshot is stale. A fresh close is needed.',
  insufficient_history: 'Not enough price history yet (200 sessions needed).',
  flagged_snapshot: 'The latest snapshot failed a data-quality check.',
  sector_unavailable: 'The company’s sector is unknown, so your sector settings can’t be applied.',
  liquidity_below_profile_minimum: 'Below your profile’s liquidity floor.',
  ticker_excluded: 'You excluded this ticker in your profile.',
  sector_restricted: 'This sector is outside your profile’s sector settings.',
  trend_score_unavailable: 'A trend score is required.',
  momentum_score_unavailable: 'A momentum score is required.',
  support_resistance_score_unavailable: 'A support/resistance score is required.',
  bearish_technical_trigger: 'A bearish technical condition was detected.',
};
const reasonText = r => REASON[r] || sentence(r);
function mainReason(ev) { const r = ev.result.reasons || []; return r.length ? reasonText(r[0]) : 'Every gate passed.'; }

const FAMILIES = [['trend', 'Trend'], ['momentum', 'Momentum'], ['volume', 'Volume'], ['support_resistance', 'Support & resistance']];

/* Gates in the order the engine applies them. Status: pass | fail | warn | skip. */
function gatesFor(result, profile) {
  const fp = (result.rules && result.rules.filters_passed) || [];
  const reasons = result.reasons || [];
  const has = r => reasons.includes(r);
  const stop = ['active_profile_missing', 'valid_snapshot_missing', 'stale_snapshot', 'insufficient_history', 'flagged_snapshot'].find(has);
  const g = [];
  if (has('active_profile_missing')) return [['Investor profile', 'fail', reasonText('active_profile_missing')]];
  g.push(['Data quality', fp.includes('data_quality') ? 'pass' : 'fail',
    fp.includes('data_quality') ? `Valid snapshot for ${FM.fdy(result.data_quality.last_price_date)}` : reasonText(stop || 'valid_snapshot_missing')]);
  const exclR = ['ticker_excluded', 'sector_restricted', 'sector_unavailable'].find(has);
  g.push(['Your exclusions', fp.includes('user_restrictions') ? 'pass' : exclR ? 'fail' : 'skip',
    fp.includes('user_restrictions') ? 'Not excluded by your tickers or sectors' : exclR ? reasonText(exclR) : 'Not checked']);
  const liq = num(result.indicators && result.indicators.liquidity_rank_pct), floor = profile ? profile.liquidity_floor_pct : null;
  g.push(['Liquidity', fp.includes('liquidity') ? 'pass' : has('liquidity_below_profile_minimum') || has('liquidity_rank_unavailable') ? 'fail' : 'skip',
    liq !== null ? `${f0(liq)}th percentile in EGX30 · your floor is ${f0(floor)}th` : has('liquidity_rank_unavailable') ? reasonText('liquidity_rank_unavailable') : 'Not checked']);
  const vol = result.families && result.families.volatility || {};
  g.push(['Risk band', vol.passed === true ? 'pass' : vol.passed === false ? 'fail' : has('volatility_percentile_unavailable') ? 'fail' : 'skip',
    num(vol.percentile) !== null ? `ATR percentile ${f0(vol.percentile)} · your cap is ${f0(vol.cap)}` : 'Not checked']);
  FAMILIES.forEach(([k, label]) => {
    const f = result.families && result.families[k] || {};
    const st = f.passed === true ? 'pass' : f.passed === false ? 'fail' : (k === 'volume' && f.reliable === false) ? 'warn' : 'skip';
    const msg = num(f.score) !== null ? `Score ${f0(f.score)} · minimum ${f0(f.min_required)}${f.reliable === false ? ' · unreliable volume data' : ''}` : has(`${k}_score_unavailable`) ? reasonText(`${k}_score_unavailable`) : 'Not checked';
    g.push([label, st, msg]);
  });
  return g;
}
const GI = { pass: ['Pass', 'pass', '✓'], warn: ['Partial', 'warn', '–'], fail: ['Fail', 'fail', '✕'], skip: ['Not checked', '', '·'] };
function gateList(g) { return `<div class="list">${g.map(([n, st, m]) => { const x = GI[st]; return `<div class="gate"><span class="gi ${x[1]}" aria-label="${x[0]}">${x[2]}</span><div><b>${n}</b><div class="meta">${esc(m)}</div></div><span class="pill ${x[1] === 'pass' ? 'pos' : x[1] === 'fail' ? 'neg' : x[1] === 'warn' ? 'warn' : ''} hide-m">${x[0]}</span></div>`; }).join('')}</div>`; }

function arSummary(p) {
  if (!p) return '';
  const L = (m, v) => v ? (m[v] || v) : '—';
  const list = a => a && a.length ? a.map(x => AR.sector[x] || x).join('، ') : null;
  return `هدفك هو ${L(AR.goal, p.investment_goal)}، وأفق استثمارك ${L(AR.horizon, p.investment_horizon)}. مستوى المخاطرة المناسب لك <b>${L(AR.risk, p.risk_profile)}</b>، وخبرتك ${L(AR.experience, p.investment_experience)}. ${list(p.preferred_sectors) ? 'تقتصر التوصيات على قطاعات ' + esc(list(p.preferred_sectors)) : 'لا تقتصر التوصيات على قطاع معيّن'}، و${list(p.excluded_sectors) ? 'تستبعد ' + esc(list(p.excluded_sectors)) : 'لا تستبعد أي قطاع'}${p.excluded_tickers && p.excluded_tickers.length ? ' وأسهم ' + esc(p.excluded_tickers.join('، ')) : ''}.`;
}

/* ---------- state ---------- */
const S = { me: null, profile: undefined, market: null, marketAt: 0, evals: null, evalsAt: 0, alerts: null, rules: null };
const TTL = 60 * 1000;
const lsKey = k => `fm-${k}-${S.me ? S.me.id : 'anon'}`;
const lsGet = (k, d) => { try { const v = localStorage.getItem(lsKey(k)); return v ? JSON.parse(v) : d; } catch (e) { return d; } };
const lsSet = (k, v) => { try { v === undefined ? localStorage.removeItem(lsKey(k)) : localStorage.setItem(lsKey(k), JSON.stringify(v)); } catch (e) { } };

async function loadSession(force) {
  if (!API.hasToken()) { S.me = null; S.profile = undefined; return null; }
  if (S.me && S.profile !== undefined && !force) return S.me;
  S.me = await API.auth.me();
  await loadProfile();
  return S.me;
}
async function loadProfile() {
  try { S.profile = await API.investor.activeProfile(); }
  catch (e) { if (e.status === 404) S.profile = null; else throw e; }
  return S.profile;
}
function resetSession() { Object.assign(S, { me: null, profile: undefined, market: null, marketAt: 0, evals: null, evalsAt: 0, alerts: null, rules: null }); }
function profileChanged(p) { S.profile = p; S.evals = null; S.evalsAt = 0; }

async function market(force) {
  if (!force && S.market && Date.now() - S.marketAt < TTL) return S.market;
  S.market = await API.market.overview(); S.marketAt = Date.now();
  return S.market;
}
async function evaluations(force) {
  if (!S.profile) return null;
  if (!force && S.evals && Date.now() - S.evalsAt < TTL * 5) return S.evals;
  const res = await API.recs.batch();
  const map = {};
  res.evaluations.forEach(e => { map[symbolOf(e.result.ticker)] = e; });
  S.evals = map; S.evalsAt = Date.now();
  return map;
}
async function alerts(force) { if (!force && S.alerts) return S.alerts; S.alerts = await API.monitoring.alerts({ limit: 100 }); return S.alerts; }
async function rules(force) { if (!force && S.rules) return S.rules; S.rules = await API.monitoring.rules(); return S.rules; }
const unread = () => (S.alerts || []).filter(a => !a.acknowledged_at).length;

const symbolOf = t => String(t || '').toUpperCase().replace(/\.CA$/, '');
const tickerOf = sym => { sym = String(sym || '').toUpperCase(); return sym.includes('.') ? sym : sym + '.CA'; };
function stock(sym) { return S.market && S.market.stocks.find(s => s.symbol === symbolOf(sym)); }
const stockName = sym => { const s = stock(sym); return (s && s.name_en) || symbolOf(sym); };

/* Interview session and transcript are kept per user on this device. */
const interview = {
  get id() { let id = lsGet('interview-id'); if (!id) { id = FM.uuid(); lsSet('interview-id', id); } return id; },
  reset() { lsSet('interview-id', undefined); lsSet('interview-log', undefined); },
  log() { return lsGet('interview-log', []); },
  push(entry) { const l = interview.log(); l.push(entry); lsSet('interview-log', l.slice(-60)); },
};
const watch = {
  list: () => lsGet('watch', []),
  has: sym => watch.list().includes(sym),
  toggle(sym) { const l = watch.list(); const i = l.indexOf(sym); i < 0 ? l.push(sym) : l.splice(i, 1); lsSet('watch', l); return i < 0; },
};

const initials = () => { const n = (S.me && (S.me.full_name || S.me.email)) || '?'; return n.split(/[\s@.]+/).filter(Boolean).map(w => w[0]).join('').slice(0, 2).toUpperCase(); };
const firstName = () => { const n = S.me && S.me.full_name; return n ? n.split(/\s+/)[0] : (S.me ? S.me.email.split('@')[0] : ''); };

/* Rules: API shape <-> readable text */
const KINDS = { rsi_threshold: 'RSI threshold', price_ma_cross: 'Price crosses moving average', volatility_threshold: 'Volatility threshold', score_change: 'Setup score change' };
function ruleText(r) { const p = r.parameters || {}; switch (r.rule_type) {
  case 'rsi_threshold': return `RSI (14) ${p.direction} ${p.threshold}`;
  case 'price_ma_cross': return `Price crosses ${p.direction} SMA ${p.ma_period}`;
  case 'volatility_threshold': return `ATR percentile above ${p.atr_pct_threshold}`;
  case 'score_change': return `Setup score ${p.direction === 'below' ? 'falls' : p.direction === 'above' ? 'rises' : 'moves'} by ${p.delta_threshold}+`;
  default: return r.name || r.rule_type; } }
const COOLDOWNS = [[720, '12 h'], [1440, '24 h'], [2880, '48 h'], [10080, '7 days']];
const coolText = m => { const c = COOLDOWNS.find(x => x[0] === m); if (c) return c[1]; return m >= 1440 ? `${+(m / 1440).toFixed(1)} days` : m >= 60 ? `${+(m / 60).toFixed(1)} h` : `${m} min`; };

Object.assign(FM, {
  S, loadSession, loadProfile, resetSession, profileChanged, market, evaluations, alerts, rules, unread,
  symbolOf, tickerOf, stock, stockName, interview, watch, initials, firstName,
  GOAL, HORIZON, RISK, EXPERIENCE, AR, SECTORS, DEC, DEC_ORDER, decPill, confPill, REASON, reasonText, mainReason, FAMILIES,
  gatesFor, gateList, arSummary, KINDS, ruleText, COOLDOWNS, coolText,
});
})();

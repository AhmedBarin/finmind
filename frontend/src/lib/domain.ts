/** Domain labels and rules mirrored from the backend, kept in one place. */
import type { Decision, Evaluation, Experience, Goal, Horizon, Profile, RecommendationResult, RiskProfile, Rule } from '../api/types';
import type { ArKey } from '../i18n/ar';
import { f0, fdy, num, ord, sentence } from './format';
import { currentLocale, t, tx } from './i18n';

/** A label map whose values are translated each time they are read, so
 * `GOAL[x]` and `Object.entries(GOAL)` follow the UI language. */
function translated<K extends string>(m: Record<K, ArKey>): Record<K, string> {
  const o = {} as Record<K, string>;
  for (const k of Object.keys(m) as K[]) Object.defineProperty(o, k, { get: () => t(m[k]), enumerable: true });
  return o;
}

export const GOAL = translated<Goal>({
  growth: 'Capital growth',
  income: 'Regular dividend income',
  capital_preservation: 'Capital preservation',
  speculation: 'Short-term speculation',
});
export const HORIZON = translated<Horizon>({
  short: 'Short · days to weeks',
  medium: 'Medium · 1–6 months',
  long: 'Long · over 6 months',
});
export const RISK = translated<RiskProfile>({ conservative: 'Conservative', moderate: 'Moderate', aggressive: 'Aggressive' });
export const EXPERIENCE = translated<Experience>({ beginner: 'Beginner', intermediate: 'Intermediate', advanced: 'Advanced' });
/** A ticker is fresh only when it has the latest close; one with no prices at all is not. */
export const isFresh = (s: { sessions_behind?: number | null }) => s.sessions_behind === 0;
export const RISK_RANK: Record<RiskProfile, number> = { conservative: 0, moderate: 1, aggressive: 2 };
/** Mirrors investor.schemas.GATING_MATRIX: [liquidity floor pct, max ATR percentile]. */
export const GATING: Record<RiskProfile, [number, number]> = { conservative: [50, 60], moderate: [70, 75], aggressive: [85, 90] };
/** The liquidity floor is a "top X%" share of EGX30; ranks are percentiles where 100 is
 *  the most liquid, so top 85% means a rank of at least 15. Mirrors recommendation.decision. */
export const liquidityMinRank = (floorPct: number | null | undefined) => Math.max(0, 100 - (floorPct ?? 0));

/** Canonical sector names. Keep in sync with investor.extraction.SECTOR_KEYWORDS
 *  and companies.catalog.EGX_COMPANY_SECTORS: the engine compares them as text. */
export const SECTORS = [
  'Banks', 'Non-Bank Financial Services', 'Real Estate', 'Telecommunications', 'Technology', 'Food & Beverages',
  'Healthcare & Pharmaceuticals', 'Basic Resources', 'Chemicals & Fertilizers', 'Construction & Building Materials',
  'Industrial Goods', 'Energy', 'Tourism & Leisure', 'Textiles', 'Tobacco', 'Gambling & Alcohol',
] as const;

export const AR = {
  goal: { growth: 'تنمية رأس المال', income: 'دخل دوري من التوزيعات', capital_preservation: 'الحفاظ على رأس المال', speculation: 'المضاربة السريعة' } as Record<Goal, string>,
  horizon: { short: 'قصير الأجل', medium: 'متوسط الأجل (من شهر إلى ٦ أشهر)', long: 'طويل الأجل (أكثر من ٦ أشهر)' } as Record<Horizon, string>,
  risk: { conservative: 'متحفظ', moderate: 'معتدل', aggressive: 'مرتفع' } as Record<RiskProfile, string>,
  experience: { beginner: 'مبتدئ', intermediate: 'متوسط الخبرة', advanced: 'متقدم' } as Record<Experience, string>,
  sector: {
    Banks: 'البنوك', 'Non-Bank Financial Services': 'الخدمات المالية غير المصرفية', 'Real Estate': 'العقارات',
    Telecommunications: 'الاتصالات', Technology: 'التكنولوجيا', 'Food & Beverages': 'الأغذية والمشروبات',
    'Healthcare & Pharmaceuticals': 'الرعاية الصحية والأدوية', 'Basic Resources': 'الموارد الأساسية',
    'Chemicals & Fertilizers': 'الكيماويات والأسمدة', 'Construction & Building Materials': 'المقاولات ومواد البناء',
    'Industrial Goods': 'السلع الصناعية', Energy: 'الطاقة', 'Tourism & Leisure': 'السياحة والترفيه',
    Textiles: 'المنسوجات', Tobacco: 'التبغ', 'Gambling & Alcohol': 'القمار والكحول',
  } as Record<string, string>,
};

/** A company's name in the UI language, falling back to the other one. */
export const companyName = (c: { name_en?: string | null; name_ar?: string | null } | null | undefined) =>
  !c ? '' : currentLocale() === 'ar' ? c.name_ar || c.name_en || '' : c.name_en || c.name_ar || '';

/** A server enum value ("strongly_bullish", "very_high") as words in the UI language. */
export const enumText = (v: string | null | undefined) => (v == null || v === '' || v === '—' ? '—' : tx(sentence(v)));

/** "high" → "High confidence", translated. */
export const confidenceText = (c: string | null | undefined) => (c ? tx(`${sentence(c)} confidence`) : '—');

/** A sector's display name in the UI language (canonical names are English). */
export const sectorName = (s: string | null | undefined) =>
  s == null ? '' : currentLocale() === 'ar' ? AR.sector[s] ?? s : s;

type ProfileLike = Pick<Profile, 'investment_goal' | 'investment_horizon' | 'risk_profile' | 'investment_experience' | 'preferred_sectors' | 'excluded_sectors' | 'excluded_tickers'>;
/** Plain-text Arabic summary of a profile (rendered as text, never HTML). */
export function arSummary(p: ProfileLike): string {
  const list = (a?: string[]) => (a && a.length ? a.map((x) => AR.sector[x] ?? x).join('، ') : null);
  const pref = list(p.preferred_sectors), excl = list(p.excluded_sectors);
  const tickers = p.excluded_tickers?.length ? ` وأسهم ${p.excluded_tickers.join('، ')}` : '';
  return `هدفك هو ${AR.goal[p.investment_goal]}، وأفق استثمارك ${AR.horizon[p.investment_horizon]}. مستوى المخاطرة المناسب لك ${AR.risk[p.risk_profile]}، وخبرتك ${AR.experience[p.investment_experience]}. ${pref ? `تقتصر التوصيات على قطاعات ${pref}` : 'لا تقتصر التوصيات على قطاع معيّن'}، و${excl ? `تستبعد ${excl}` : 'لا تستبعد أي قطاع'}${tickers}.`;
}

/** Decision display: [label, pill class, glyph]. */
const DEC_LABEL = translated<Decision>({
  BUY: 'Buy setup', WATCH: 'Watch', AVOID: 'Avoid', EXCLUDED: 'Excluded', NO_RECOMMENDATION: 'No recommendation',
});
const DEC_STYLE: Record<Decision, [string, string]> = {
  BUY: ['pos', '▲'], WATCH: ['warn', '●'], AVOID: ['neg', '▼'], EXCLUDED: ['neg', '✕'], NO_RECOMMENDATION: ['', '–'],
};
export const DEC = {} as Record<Decision, [string, string, string]>;
for (const d of Object.keys(DEC_STYLE) as Decision[])
  Object.defineProperty(DEC, d, { get: () => [DEC_LABEL[d], ...DEC_STYLE[d]], enumerable: true });
export const DEC_ORDER: Record<Decision, number> = { BUY: 0, WATCH: 1, AVOID: 2, EXCLUDED: 3, NO_RECOMMENDATION: 4 };
export const HAS_RESULT: Decision[] = ['BUY', 'WATCH', 'AVOID'];

/** Mirrors recommendation.results._REASON_TEXT, phrased for the investor. */
export const REASON: Record<string, ArKey> = {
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
export const reasonText = (r: string) => (REASON[r] ? t(REASON[r]) : sentence(r));
export const mainReason = (ev: Evaluation) => {
  const r = ev.result.reasons ?? [];
  return r.length ? reasonText(r[0]!) : t('Every gate passed.');
};

const FAMILY_KEYS = ['trend', 'momentum', 'volume', 'support_resistance'] as const;
const FAMILY_LABEL = translated<(typeof FAMILY_KEYS)[number]>({
  trend: 'Trend', momentum: 'Momentum', volume: 'Volume', support_resistance: 'Support & resistance',
});
/** [family key, label] pairs; the labels follow the UI language when read. */
export const FAMILIES = {
  *[Symbol.iterator]() { for (const k of FAMILY_KEYS) yield [k, FAMILY_LABEL[k]] as const; },
  map<T>(f: (x: readonly [(typeof FAMILY_KEYS)[number], string]) => T): T[] { return [...this].map(f); },
};

export type GateStatus = 'pass' | 'fail' | 'warn' | 'skip';
export interface Gate { name: string; status: GateStatus; detail: string }

/** Gates in the order the engine applies them (recommendation.decision). */
export function gatesFor(r: RecommendationResult, profile: Profile | null | undefined): Gate[] {
  const fp = r.rules?.filters_passed ?? [];
  const reasons = r.reasons ?? [];
  const has = (x: string) => reasons.includes(x);
  if (has('active_profile_missing')) return [{ name: t('Investor profile'), status: 'fail', detail: reasonText('active_profile_missing') }];
  const stop = ['valid_snapshot_missing', 'stale_snapshot', 'insufficient_history', 'flagged_snapshot'].find(has);
  const gates: Gate[] = [];
  gates.push(fp.includes('data_quality')
    ? { name: t('Data quality'), status: 'pass', detail: t('Valid snapshot for {date}', { date: fdy(r.data_quality.last_price_date) }) }
    : { name: t('Data quality'), status: 'fail', detail: reasonText(stop ?? 'valid_snapshot_missing') });
  const excl = ['ticker_excluded', 'sector_restricted', 'sector_unavailable'].find(has);
  gates.push({
    name: t('Your exclusions'),
    status: fp.includes('user_restrictions') ? 'pass' : excl ? 'fail' : 'skip',
    detail: fp.includes('user_restrictions') ? t('Not excluded by your tickers or sectors') : excl ? reasonText(excl) : t('Not checked'),
  });
  const liq = num(r.indicators?.liquidity_rank_pct);
  gates.push({
    name: t('Liquidity'),
    status: fp.includes('liquidity') ? 'pass' : has('liquidity_below_profile_minimum') || has('liquidity_rank_unavailable') ? 'fail' : 'skip',
    detail: liq !== null
      ? t('{rank} percentile in EGX30 · you need the top {floor}% ({min} or above)', { rank: ord(liq), floor: f0(profile?.liquidity_floor_pct), min: ord(liquidityMinRank(profile?.liquidity_floor_pct)) })
      : has('liquidity_rank_unavailable') ? reasonText('liquidity_rank_unavailable') : t('Not checked'),
  });
  const vol = r.families?.volatility ?? {};
  gates.push({
    name: t('Risk band'),
    status: vol.passed === true ? 'pass' : vol.passed === false || has('volatility_percentile_unavailable') ? 'fail' : 'skip',
    detail: num(vol.percentile) !== null ? t('ATR percentile {p} · your cap is {cap}', { p: f0(vol.percentile), cap: f0(vol.cap) }) : t('Not checked'),
  });
  for (const [k, label] of FAMILIES) {
    const f = r.families?.[k] ?? {};
    gates.push({
      name: label,
      status: f.passed === true ? 'pass' : f.passed === false ? 'fail' : k === 'volume' && f.reliable === false ? 'warn' : 'skip',
      detail: num(f.score) !== null
        ? t('Score {score} · minimum {min}', { score: f0(f.score), min: f0(f.min_required) }) + (f.reliable === false ? ` · ${t('unreliable volume data')}` : '')
        : has(`${k}_score_unavailable`) ? reasonText(`${k}_score_unavailable`) : t('Not checked'),
    });
  }
  return gates;
}

const RULE_KIND_TEXT: Record<Rule['rule_type'], [ArKey, ArKey]> = {
  rsi_threshold: ['RSI threshold', 'RSI (14) goes above or below a level'],
  price_ma_cross: ['Price crosses moving average', 'Close crosses SMA 20 or SMA 50'],
  volatility_threshold: ['Volatility threshold', 'ATR (14) as a % of the price rises above a level'],
  score_change: ['Setup score change', 'Setup score moves by a number of points'],
};
/** [name, description] per rule type, in the UI language. */
export const RULE_KINDS = {} as Record<Rule['rule_type'], [string, string]>;
for (const k of Object.keys(RULE_KIND_TEXT) as Rule['rule_type'][])
  Object.defineProperty(RULE_KINDS, k, { get: () => RULE_KIND_TEXT[k].map((x) => t(x)), enumerable: true });

/** "above" / "below" (and other parameter words) in the UI language. */
export const dirWord = (d: unknown) => tx(String(d ?? ''));
export function ruleText(r: { rule_type: Rule['rule_type']; parameters: Record<string, unknown> }): string {
  const p = r.parameters as Record<string, string | number | null | undefined>;
  switch (r.rule_type) {
    case 'rsi_threshold': return t('RSI (14) {dir} {threshold}', { dir: dirWord(p.direction), threshold: p.threshold });
    case 'price_ma_cross': return t('Price crosses {dir} SMA {period}', { dir: dirWord(p.direction), period: p.ma_period });
    case 'volatility_threshold': return t('ATR above {pct}% of price', { pct: p.atr_pct_threshold });
    case 'score_change': return p.direction === 'below' ? t('Setup score falls by {delta}+', { delta: p.delta_threshold })
      : p.direction === 'above' ? t('Setup score rises by {delta}+', { delta: p.delta_threshold })
      : t('Setup score moves by {delta}+', { delta: p.delta_threshold });
  }
}
const COOLDOWN_MINUTES = [720, 1440, 2880, 10080];
const hours = (h: number) => t('{h} h', { h });
const days = (d: number) => t('{d} days', { d });
/** [minutes, label] cooldown choices, labels in the UI language. */
export const COOLDOWNS = {
  map<T>(f: (c: [number, string]) => T): T[] { return COOLDOWN_MINUTES.map((m) => f([m, coolText(m)])); },
};
export const coolText = (m: number) =>
  m === 10080 ? days(7) : m >= 1440 && m % 1440 !== 0 ? days(+(m / 1440).toFixed(1)) : m >= 1440 && m <= 2880 ? hours(m / 60)
    : m >= 1440 ? days(m / 1440) : m >= 60 ? hours(+(m / 60).toFixed(1)) : t('{m} min', { m });

/** An alert's server-written reason in the UI language. The server writes
 * English sentences in a few fixed shapes; anything else is shown as is. */
export function alertReason(reason: string): string {
  if (currentLocale() === 'en') return reason;
  let m = /^RSI ([\d.]+) is (above|below) threshold ([\d.]+)$/.exec(reason);
  if (m) return t('RSI {v} is {dir} the {th} threshold', { v: m[1], dir: dirWord(m[2]), th: m[3] });
  m = /^Price ([\d.]+) crossed (above|below) SMA-(\d+) \(([\d.]+)\)$/.exec(reason);
  if (m) return t('Price {p} crossed {dir} SMA {n} ({v})', { p: m[1], dir: dirWord(m[2]), n: m[3], v: m[4] });
  m = /^ATR% ([\d.]+)% exceeds threshold ([\d.]+)%$/.exec(reason);
  if (m) return t('ATR {v}% is above the {th}% threshold', { v: m[1], th: m[2] });
  m = /^Score changed by ([+-][\d.]+) \(\|[\d.]+\| vs threshold ([\d.]+)\)/.exec(reason);
  if (m) return t('Setup score changed by {d} (threshold {th})', { d: m[1], th: m[2] });
  return tx(reason);
}
/** A limitation the explanation service attached, in the UI language. The
 * server writes fixed English sentences, a few with a status filled in. */
export function limitationText(text: string): string {
  if (currentLocale() === 'en') return text;
  let m = /^Recommendation price data is (\w+)\.$/.exec(text);
  if (m) return t('The price data for this recommendation is {status}.', { status: enumText(m[1]) });
  m = /^The (old|new) technical snapshot is unavailable\.$/.exec(text);
  if (m) return m[1] === 'old' ? t('The earlier technical snapshot is unavailable.') : t('The latest technical snapshot is unavailable.');
  m = /^The (old|new) technical snapshot is (\w+)\.$/.exec(text);
  if (m) return t(m[1] === 'old' ? 'The earlier technical snapshot is {status}.' : 'The latest technical snapshot is {status}.', { status: enumText(m[2]) });
  return tx(text);
}

/** A snapshot data-quality flag ("zero_volume_sessions") as words. */
export const qualityFlagText = (f: string) =>
  f === 'inconsistent_ohlc' ? t('Open or close outside the day’s range') : enumText(f);

export const severityText = (s: string) => tx(sentence(s.toLowerCase()));

export const notAdvice = () => t('Recommendations come from fixed technical and profile rules. They are information, not personal investment advice. Check the snapshot date before acting.');

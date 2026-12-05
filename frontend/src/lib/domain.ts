/** Domain labels and rules mirrored from the backend, kept in one place. */
import type { Decision, Evaluation, Experience, Goal, Horizon, Profile, RecommendationResult, RiskProfile, Rule } from '../api/types';
import { f0, fdy, num, ord, sentence } from './format';

export const GOAL: Record<Goal, string> = {
  growth: 'Capital growth',
  income: 'Regular dividend income',
  capital_preservation: 'Capital preservation',
  speculation: 'Short-term speculation',
};
export const HORIZON: Record<Horizon, string> = {
  short: 'Short · days to weeks',
  medium: 'Medium · 1–6 months',
  long: 'Long · over 6 months',
};
export const RISK: Record<RiskProfile, string> = { conservative: 'Conservative', moderate: 'Moderate', aggressive: 'Aggressive' };
export const EXPERIENCE: Record<Experience, string> = { beginner: 'Beginner', intermediate: 'Intermediate', advanced: 'Advanced' };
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

type ProfileLike = Pick<Profile, 'investment_goal' | 'investment_horizon' | 'risk_profile' | 'investment_experience' | 'preferred_sectors' | 'excluded_sectors' | 'excluded_tickers'>;
/** Plain-text Arabic summary of a profile (rendered as text, never HTML). */
export function arSummary(p: ProfileLike): string {
  const list = (a?: string[]) => (a && a.length ? a.map((x) => AR.sector[x] ?? x).join('، ') : null);
  const pref = list(p.preferred_sectors), excl = list(p.excluded_sectors);
  const tickers = p.excluded_tickers?.length ? ` وأسهم ${p.excluded_tickers.join('، ')}` : '';
  return `هدفك هو ${AR.goal[p.investment_goal]}، وأفق استثمارك ${AR.horizon[p.investment_horizon]}. مستوى المخاطرة المناسب لك ${AR.risk[p.risk_profile]}، وخبرتك ${AR.experience[p.investment_experience]}. ${pref ? `تقتصر التوصيات على قطاعات ${pref}` : 'لا تقتصر التوصيات على قطاع معيّن'}، و${excl ? `تستبعد ${excl}` : 'لا تستبعد أي قطاع'}${tickers}.`;
}

/** Decision display: [label, pill class, glyph]. */
export const DEC: Record<Decision, [string, string, string]> = {
  BUY: ['Buy setup', 'pos', '▲'],
  WATCH: ['Watch', 'warn', '●'],
  AVOID: ['Avoid', 'neg', '▼'],
  EXCLUDED: ['Excluded', 'neg', '✕'],
  NO_RECOMMENDATION: ['No recommendation', '', '–'],
};
export const DEC_ORDER: Record<Decision, number> = { BUY: 0, WATCH: 1, AVOID: 2, EXCLUDED: 3, NO_RECOMMENDATION: 4 };
export const HAS_RESULT: Decision[] = ['BUY', 'WATCH', 'AVOID'];

/** Mirrors recommendation.results._REASON_TEXT, phrased for the investor. */
export const REASON: Record<string, string> = {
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
export const reasonText = (r: string) => REASON[r] ?? sentence(r);
export const mainReason = (ev: Evaluation) => {
  const r = ev.result.reasons ?? [];
  return r.length ? reasonText(r[0]!) : 'Every gate passed.';
};

export const FAMILIES = [
  ['trend', 'Trend'],
  ['momentum', 'Momentum'],
  ['volume', 'Volume'],
  ['support_resistance', 'Support & resistance'],
] as const;

export type GateStatus = 'pass' | 'fail' | 'warn' | 'skip';
export interface Gate { name: string; status: GateStatus; detail: string }

/** Gates in the order the engine applies them (recommendation.decision). */
export function gatesFor(r: RecommendationResult, profile: Profile | null | undefined): Gate[] {
  const fp = r.rules?.filters_passed ?? [];
  const reasons = r.reasons ?? [];
  const has = (x: string) => reasons.includes(x);
  if (has('active_profile_missing')) return [{ name: 'Investor profile', status: 'fail', detail: reasonText('active_profile_missing') }];
  const stop = ['valid_snapshot_missing', 'stale_snapshot', 'insufficient_history', 'flagged_snapshot'].find(has);
  const gates: Gate[] = [];
  gates.push(fp.includes('data_quality')
    ? { name: 'Data quality', status: 'pass', detail: `Valid snapshot for ${fdy(r.data_quality.last_price_date)}` }
    : { name: 'Data quality', status: 'fail', detail: reasonText(stop ?? 'valid_snapshot_missing') });
  const excl = ['ticker_excluded', 'sector_restricted', 'sector_unavailable'].find(has);
  gates.push({
    name: 'Your exclusions',
    status: fp.includes('user_restrictions') ? 'pass' : excl ? 'fail' : 'skip',
    detail: fp.includes('user_restrictions') ? 'Not excluded by your tickers or sectors' : excl ? reasonText(excl) : 'Not checked',
  });
  const liq = num(r.indicators?.liquidity_rank_pct);
  gates.push({
    name: 'Liquidity',
    status: fp.includes('liquidity') ? 'pass' : has('liquidity_below_profile_minimum') || has('liquidity_rank_unavailable') ? 'fail' : 'skip',
    detail: liq !== null
      ? `${ord(liq)} percentile in EGX30 · you need the top ${f0(profile?.liquidity_floor_pct)}% (${ord(liquidityMinRank(profile?.liquidity_floor_pct))} or above)`
      : has('liquidity_rank_unavailable') ? reasonText('liquidity_rank_unavailable') : 'Not checked',
  });
  const vol = r.families?.volatility ?? {};
  gates.push({
    name: 'Risk band',
    status: vol.passed === true ? 'pass' : vol.passed === false || has('volatility_percentile_unavailable') ? 'fail' : 'skip',
    detail: num(vol.percentile) !== null ? `ATR percentile ${f0(vol.percentile)} · your cap is ${f0(vol.cap)}` : 'Not checked',
  });
  for (const [k, label] of FAMILIES) {
    const f = r.families?.[k] ?? {};
    gates.push({
      name: label,
      status: f.passed === true ? 'pass' : f.passed === false ? 'fail' : k === 'volume' && f.reliable === false ? 'warn' : 'skip',
      detail: num(f.score) !== null
        ? `Score ${f0(f.score)} · minimum ${f0(f.min_required)}${f.reliable === false ? ' · unreliable volume data' : ''}`
        : has(`${k}_score_unavailable`) ? reasonText(`${k}_score_unavailable`) : 'Not checked',
    });
  }
  return gates;
}

export const RULE_KINDS: Record<Rule['rule_type'], [string, string]> = {
  rsi_threshold: ['RSI threshold', 'RSI (14) goes above or below a level'],
  price_ma_cross: ['Price crosses moving average', 'Close crosses SMA 20 or SMA 50'],
  volatility_threshold: ['Volatility threshold', 'ATR (14) as a % of the price rises above a level'],
  score_change: ['Setup score change', 'Setup score moves by a number of points'],
};
export function ruleText(r: { rule_type: Rule['rule_type']; parameters: Record<string, unknown> }): string {
  const p = r.parameters as Record<string, string | number | null | undefined>;
  switch (r.rule_type) {
    case 'rsi_threshold': return `RSI (14) ${p.direction} ${p.threshold}`;
    case 'price_ma_cross': return `Price crosses ${p.direction} SMA ${p.ma_period}`;
    case 'volatility_threshold': return `ATR above ${p.atr_pct_threshold}% of price`;
    case 'score_change': return `Setup score ${p.direction === 'below' ? 'falls' : p.direction === 'above' ? 'rises' : 'moves'} by ${p.delta_threshold}+`;
  }
}
export const COOLDOWNS: [number, string][] = [[720, '12 h'], [1440, '24 h'], [2880, '48 h'], [10080, '7 days']];
export const coolText = (m: number) =>
  COOLDOWNS.find((c) => c[0] === m)?.[1] ?? (m >= 1440 ? `${+(m / 1440).toFixed(1)} days` : m >= 60 ? `${+(m / 60).toFixed(1)} h` : `${m} min`);

export const NOT_ADVICE = 'Recommendations come from fixed technical and profile rules. They are information, not personal investment advice. Check the snapshot date before acting.';

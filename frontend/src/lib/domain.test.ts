import type { Profile, RecommendationResult } from '../api/types';
import { arSummary, gatesFor, isFresh, mainReason, ruleText } from './domain';

const profile = { liquidity_floor_pct: 70, max_atr_pctl_cap: 75 } as Profile;
const family = (score: number, min: number) => ({ score, state: null, min_required: min, passed: score >= min, reliable: true });
const base = (over: Partial<RecommendationResult>): RecommendationResult => ({
  ticker: 'COMI.CA', trading_date: '2026-12-03', snapshot_id: 'x', config_version: 'recommendation-v1', decision: 'BUY',
  reasons: [], watch_reasons: [], confidence: 'High', setup_score: 80, regime: 'trending',
  families: {
    trend: family(90, 70), momentum: family(60, 40), volume: family(50, 35), support_resistance: family(45, 30),
    volatility: { atr_pct: 1, percentile: 20, label: 'low', cap: 75, passed: true },
  },
  indicators: { liquidity_rank_pct: 90 }, user_fit: null,
  rules: { fired: [], filters_passed: ['data_quality', 'user_restrictions', 'liquidity'] },
  what_would_change_it: [], data_quality: { price_status: 'valid', last_price_date: '2026-12-03' },
  ...over,
});

describe('gatesFor', () => {
  it('passes every gate for a clean BUY', () => {
    const gates = gatesFor(base({}), profile);
    expect(gates.map((g) => g.status)).toEqual(Array(8).fill('pass'));
    // Top 70% of EGX30 means a rank of at least 30, not 70.
    expect(gates[2]!.detail).toBe('90th percentile in EGX30 · you need the top 70% (30th or above)');
  });

  it('stops at the exclusion gate and leaves later gates unchecked', () => {
    const r = base({
      decision: 'EXCLUDED', reasons: ['sector_restricted'], rules: { fired: ['sector_restricted'], filters_passed: ['data_quality'] },
      families: { trend: {}, momentum: {}, volume: {}, support_resistance: {}, volatility: {} } as RecommendationResult['families'],
      indicators: {},
    });
    const gates = gatesFor(r, profile);
    expect(gates[0]!.status).toBe('pass');
    expect(gates[1]).toMatchObject({ name: 'Your exclusions', status: 'fail' });
    expect(gates.slice(2).every((g) => g.status === 'skip')).toBe(true);
  });

  it('fails data quality on a stale snapshot', () => {
    const r = base({ decision: 'NO_RECOMMENDATION', reasons: ['stale_snapshot'], rules: { fired: [], filters_passed: [] } });
    expect(gatesFor(r, profile)[0]).toMatchObject({ status: 'fail', detail: expect.stringContaining('stale') });
  });

  it('reports a missing profile as the only gate', () => {
    const r = base({ reasons: ['active_profile_missing'] });
    expect(gatesFor(r, null)).toHaveLength(1);
  });
});

describe('text helpers', () => {
  it('explains the main reason', () => {
    expect(mainReason({ recommendation_id: '1', created_at: '', result: base({ reasons: ['momentum'] }) })).toMatch(/Momentum/);
    expect(mainReason({ recommendation_id: '1', created_at: '', result: base({}) })).toBe('Every gate passed.');
  });
  it('describes rules', () => {
    expect(ruleText({ rule_type: 'rsi_threshold', parameters: { threshold: 70, direction: 'above' } })).toBe('RSI (14) above 70');
    expect(ruleText({ rule_type: 'score_change', parameters: { delta_threshold: 10, direction: null } })).toBe('Setup score moves by 10+');
  });
  it('writes the Arabic summary with Arabic sector names', () => {
    const s = arSummary({ investment_goal: 'growth', investment_horizon: 'long', risk_profile: 'moderate', investment_experience: 'beginner', preferred_sectors: [], excluded_sectors: ['Tobacco'], excluded_tickers: [] });
    expect(s).toContain('تنمية رأس المال');
    expect(s).toContain('التبغ');
  });
});

describe('isFresh', () => {
  it('counts a ticker with no stored prices as not fresh', () => {
    expect(isFresh({ sessions_behind: 0 })).toBe(true);
    expect(isFresh({ sessions_behind: 2 })).toBe(false);
    expect(isFresh({ sessions_behind: null })).toBe(false);
  });
});

describe('volatility rule wording', () => {
  it('describes ATR as a % of price, which is what the backend compares', () => {
    // It said "ATR percentile above 75": a percentile, so users picked 75 and the
    // rule never fired (EGX30 ATR is usually 2–5% of the price).
    expect(ruleText({ rule_type: 'volatility_threshold', parameters: { atr_pct_threshold: 4 } })).toBe('ATR above 4% of price');
  });
});

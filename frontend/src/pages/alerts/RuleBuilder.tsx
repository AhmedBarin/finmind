/** Create or edit a monitoring rule (drawer content). */
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { api } from '../../api/endpoints';
import { keys } from '../../api/hooks';
import type { MarketStock, Rule, RuleParams, RuleType } from '../../api/types';
import { Notice } from '../../components/ui';
import { companyName, COOLDOWNS, RULE_KINDS, ruleText } from '../../lib/domain';
import { symbolOf } from '../../lib/format';
import { t } from '../../lib/i18n';

type Dir = 'above' | 'below';
function Seg<T extends string | number>({ id, label, value, options, onChange }: { id: string; label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <div className="field"><span className="flabel">{label}</span>
      <div className="seg" id={id} role="group">{options.map(([v, l]) => <button type="button" key={String(v)} aria-pressed={v === value} onClick={() => onChange(v)}>{l}</button>)}</div>
    </div>
  );
}

export function RuleBuilder({ rule, stocks, onDone, onError }: { rule?: Rule; stocks: MarketStock[]; onDone: (msg: string) => void; onError: (msg: string) => void }) {
  const qc = useQueryClient();
  const p = (rule?.parameters ?? {}) as Record<string, number | string | null | undefined>;
  const [ticker, setTicker] = useState(rule?.ticker ?? stocks[0]?.ticker ?? '');
  const [kind, setKind] = useState<RuleType>(rule?.rule_type ?? 'rsi_threshold');
  const [value, setValue] = useState(String(p.threshold ?? p.atr_pct_threshold ?? p.delta_threshold ?? 70));
  const [dir, setDir] = useState<Dir>((p.direction as Dir) ?? 'above');
  const [scoreDir, setScoreDir] = useState<'any' | Dir>((p.direction as Dir) ?? 'any');
  const [ma, setMa] = useState<20 | 50>(Number(p.ma_period) === 50 ? 50 : 20);
  const [cooldown, setCooldown] = useState(rule?.cooldown_minutes ?? 1440);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const pickKind = (k: RuleType) => {
    setKind(k);
    setError(null);
    if (!rule || rule.rule_type !== k) setValue(k === 'rsi_threshold' ? '70' : k === 'volatility_threshold' ? '4' : '10');
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = parseFloat(value);
    let params: RuleParams;
    if (kind === 'rsi_threshold') { if (!(v > 0 && v < 100)) return setError(t('Enter a number between 0 and 100, for example 70.')); params = { rule_type: kind, threshold: v, direction: dir }; }
    else if (kind === 'price_ma_cross') params = { rule_type: kind, ma_period: ma, direction: dir };
    else if (kind === 'volatility_threshold') { if (!(v > 0 && v <= 100)) return setError(t('Enter a percentage greater than 0 and up to 100, for example 4.')); params = { rule_type: kind, atr_pct_threshold: v }; }
    else { if (!(v > 0)) return setError(t('Enter a number of points greater than 0.')); params = { rule_type: kind, delta_threshold: v, direction: scoreDir === 'any' ? null : scoreDir }; }
    const name = `${symbolOf(ticker)} · ${ruleText({ rule_type: kind, parameters: params as unknown as Record<string, unknown> })}`;
    setBusy(true);
    try {
      if (rule) await api.monitoring.updateRule(rule.id, { name, parameters: params, cooldown_minutes: cooldown });
      else await api.monitoring.createRule({ name, ticker, parameters: params, cooldown_minutes: cooldown });
      await qc.invalidateQueries({ queryKey: keys.rules });
      onDone(rule ? t('Rule updated: {name}', { name }) : t('Rule created: {name}', { name }));
    } catch (err) {
      onError(err instanceof Error ? err.message : t('Failed'));
    } finally { setBusy(false); }
  }

  const needsValue = kind !== 'price_ma_cross';
  return (
    <form className="stack" style={{ gap: 22 }} noValidate onSubmit={submit}>
      <div className="field"><label htmlFor="rb-t">{t('Stock')}</label>
        <select className="select" id="rb-t" value={ticker} disabled={!!rule} onChange={(e) => setTicker(e.target.value)}>
          {stocks.map((s) => <option key={s.ticker} value={s.ticker}>{s.symbol} · {companyName(s)}</option>)}
        </select>
        {rule && <span className="hint">{t('To watch another stock, create a new rule.')}</span>}
      </div>
      <div className="field"><span className="flabel">{t('Rule type')}</span>
        <div className="stack" style={{ gap: 8 }}>
          {(Object.keys(RULE_KINDS) as RuleType[]).map((k) => (
            <button type="button" key={k} className="mode" aria-pressed={k === kind} style={{ padding: '12px 14px' }} onClick={() => pickKind(k)}>
              <span><b style={{ display: 'block', fontSize: 14.5 }}>{RULE_KINDS[k][0]}</b><span className="meta">{RULE_KINDS[k][1]}</span></span>
            </button>
          ))}
        </div>
      </div>
      {kind === 'price_ma_cross' && <Seg id="rb-ma" label={t('Moving average')} value={ma} options={[[20, 'SMA 20'], [50, 'SMA 50']]} onChange={setMa} />}
      {needsValue && (
        <div className="field"><label htmlFor="rb-v">{kind === 'rsi_threshold' ? t('RSI threshold') : kind === 'volatility_threshold' ? t('ATR above (% of price)') : t('Change of at least (points)')}</label>
          <input className="input" id="rb-v" inputMode="decimal" value={value} onChange={(e) => { setValue(e.target.value); setError(null); }} aria-invalid={!!error} />
          <span className="hint">{kind === 'rsi_threshold' ? t('Between 0 and 100, for example 70.') : kind === 'volatility_threshold' ? t('Average daily range as a % of the closing price. EGX30 stocks are usually 2–5%.') : t('Setup score change between two sessions.')}</span>
          {error && <span className="err">{error}</span>}
        </div>
      )}
      {(kind === 'rsi_threshold' || kind === 'price_ma_cross') && <Seg id="rb-dir" label={t('Direction')} value={dir} options={[['above', t('Above')], ['below', t('Below')]]} onChange={setDir} />}
      {kind === 'score_change' && <Seg id="rb-dir" label={t('Direction')} value={scoreDir} options={[['any', t('Either')], ['above', t('Rises')], ['below', t('Falls')]]} onChange={setScoreDir} />}
      <div className="field"><label htmlFor="rb-cool">{t('Don’t repeat for')}</label>
        <select className="select" id="rb-cool" value={cooldown} onChange={(e) => setCooldown(Number(e.target.value))}>
          {COOLDOWNS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select></div>
      <Notice>{t('Checked after each EGX session on validated end-of-day data.')}</Notice>
      <div className="row"><button className="btn primary lg" type="submit" id="rb-save" disabled={busy} aria-busy={busy}>{rule ? t('Save changes') : t('Create rule')}</button></div>
    </form>
  );
}

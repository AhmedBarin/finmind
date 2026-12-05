import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../api/endpoints';
import type { Evaluation, Feedback, MarketStock } from '../../api/types';
import { useOverlays } from '../../components/overlays';
import { CountUp, DecisionPill, Icon } from '../../components/ui';
import { companyName, confidenceText, mainReason } from '../../lib/domain';
import { fwd, t } from '../../lib/i18n';
import { f0, symbolOf, tickerOf } from '../../lib/format';

/** Thumbs up / down feedback, stored as episodic memory by the Investor Agent. */
export function useFeedback(symbol: string) {
  const { toast } = useOverlays();
  const [given, setGiven] = useState<Feedback | null>(null);
  const send = async (kind: Feedback) => {
    try {
      await api.investor.feedback(kind, tickerOf(symbol));
      setGiven(kind);
      toast(kind === 'good_timing' ? t('Thanks. Feedback saved.') : t('Saved. FinMind may suggest a preference from this. It never changes your risk settings on its own.'));
    } catch (e) {
      toast(e instanceof Error ? e.message : t('Failed'));
    }
  };
  return { given, send };
}

export function RecCard({ ev, stock, top }: { ev: Evaluation; stock?: MarketStock; top?: boolean }) {
  const r = ev.result, sym = symbolOf(r.ticker);
  const fb = useFeedback(sym);
  return (
    <article className={`card lift rcard${top ? ' top1 glow' : ''}`} data-anim="card" data-vt-scope="">
      <div className="top">
        <div><span className="ticker">{sym}</span><div className="name" data-vt-hero="">{companyName(stock) || sym}</div></div>
        <div className="fb">
          <button className={`iconbtn${fb.given === 'good_timing' ? ' on' : ''}`} onClick={() => void fb.send('good_timing')} aria-label={t('Useful')}><Icon name="thumbUp" /></button>
          <button className={`iconbtn${fb.given === 'not_interested' ? ' on' : ''}`} onClick={() => void fb.send('not_interested')} aria-label={t('Not for me')}><Icon name="thumbDn" /></button>
        </div>
      </div>
      <div className="row" style={{ gap: 14, alignItems: 'baseline' }}>
        <span className="score">{r.setup_score != null ? <CountUp value={r.setup_score} format={f0} /> : '—'}<small>{t('setup')}</small></span>
        <DecisionPill decision={r.decision} />
      </div>
      <p className="reason">{mainReason(ev)}</p>
      <div className="row between" style={{ marginTop: 'auto' }}>
        <span className="meta">{confidenceText(r.confidence)}</span>
        <Link className="link" style={{ whiteSpace: 'nowrap' }} to={`/recommendations/stock/${sym}`}>{t('Details')} {fwd()}</Link>
      </div>
    </article>
  );
}

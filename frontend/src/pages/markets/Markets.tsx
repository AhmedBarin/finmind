import { useMemo, useState } from 'react';
import { useEvaluations, useMarket } from '../../api/hooks';
import type { MarketStock } from '../../api/types';
import { usePageMeta } from '../../components/Layout';
import { CountUp, DecisionPill, Empty, ErrorBox, PageHead, PageSkeleton, Spark } from '../../components/ui';
import { useTransitionNavigate } from '../../lib/motion';
import { isFresh } from '../../lib/domain';
import { dcls, f2, fdy, pct } from '../../lib/format';

export const freshness = (s: MarketStock): [string, string] =>
  s.sessions_behind == null ? ['No data', 'warn'] : s.sessions_behind === 0 ? ['Fresh', 'pos'] : s.sessions_behind === 1 ? ['1 session behind', 'warn'] : [`Stale · ${s.sessions_behind} sessions`, 'warn'];

export function Markets() {
  usePageMeta(['Markets']);
  const market = useMarket();
  const evals = useEvaluations(true);
  const go = useTransitionNavigate();
  const [q, setQ] = useState('');
  const [sector, setSector] = useState('All');

  const m = market.data;
  const sectors = useMemo(() => ['All', ...[...new Set((m?.stocks ?? []).map((s) => s.sector).filter((x): x is string => !!x))].sort()], [m]);
  if (market.isPending) return <PageSkeleton />;
  if (market.error) return <ErrorBox error={market.error} onRetry={() => void market.refetch()} />;
  const rows = m!.stocks.filter((s) => (sector === 'All' || s.sector === sector) && `${s.symbol} ${s.name_en ?? ''}`.toLowerCase().includes(q.toLowerCase()));
  const idx = m!.index.values, ich = idx.length > 1 ? (idx[idx.length - 1]! / idx[idx.length - 2]! - 1) * 100 : null;
  const adv = m!.stocks.filter((s) => (s.change_pct ?? 0) > 0).length, dec = m!.stocks.filter((s) => (s.change_pct ?? 0) < 0).length;
  const behind = m!.stocks.filter((s) => !isFresh(s));

  return (
    <>
      <PageHead eyebrow={`EGX30 universe · close ${fdy(m!.as_of)}`} title="Markets" lead="The stocks FinMind tracks, with the freshness of each one’s data and today’s result for your profile." />
      <div className="stats">
        <div><div className="row between"><span className="lbl">Universe index</span><span className={`delta ${dcls(ich)}`}>{pct(ich)}</span></div><div className="big" style={{ margin: '12px 0 10px' }}><CountUp value={idx[idx.length - 1]} format={f2} /></div><Spark data={idx.slice(-40)} tone={dcls(ich)} height={44} /></div>
        <div><div className="lbl">Advancers · decliners</div><div className="big" style={{ margin: '12px 0 10px' }}><CountUp value={adv} /><small>up</small> <CountUp value={dec} /><small>down</small></div><div className="meta">On the last session, of {m!.count} tickers</div></div>
        <div><div className="lbl">Data freshness</div><div className="big" style={{ margin: '12px 0 10px' }}><CountUp value={m!.count - behind.length} /><small>of {m!.count} fresh</small></div><div className="meta">{behind.map((s) => s.symbol).join(', ') || 'Every ticker has the latest close'}</div></div>
      </div>
      <section className="surface-main" style={{ padding: 32 }}>
        <div className="row between wrap" style={{ gap: 16, marginBottom: 20 }}>
          <div className="field" style={{ flex: 1, maxWidth: 360 }}><input className="input" id="mk-q" placeholder="Search ticker or company" aria-label="Search ticker or company" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <div className="field"><select className="select" aria-label="Sector" style={{ width: 'auto' }} value={sector} onChange={(e) => setSector(e.target.value)}>{sectors.map((x) => <option key={x}>{x}</option>)}</select></div>
        </div>
        <div className="tablewrap"><table className="tbl">
          <thead><tr><th>Stock</th><th className="hide-m">Sector</th><th className="r">Last</th><th className="r">Change</th><th className="hide-m">60 days</th><th>Data</th><th>Your result</th></tr></thead>
          <tbody>
            {rows.map((s) => {
              const [label, tone] = freshness(s), ev = evals.data?.[s.symbol], stale = (s.sessions_behind ?? 0) > 0;
              return (
                <tr key={s.symbol} className="clickrow" onClick={(e) => go(`/markets/${s.symbol}`, { hero: e.currentTarget })}>
                  <td><span className="ticker">{s.symbol}</span><div className="meta" data-vt-hero="">{s.name_en}</div></td>
                  <td className="hide-m wrap">{s.sector ?? '—'}</td>
                  <td className="r">{f2(s.last_close)}</td>
                  <td className="r"><span className={`delta ${stale ? '' : dcls(s.change_pct)}`}>{stale ? '—' : pct(s.change_pct)}</span></td>
                  <td className="hide-m" style={{ width: 140 }}><Spark data={s.closes ?? []} tone={stale ? '' : dcls(s.change_pct)} height={32} /></td>
                  <td><span className="row" style={{ gap: 8 }}><i className={`dot ${tone}`} />{label}</span></td>
                  <td>{ev ? <DecisionPill decision={ev.result.decision} /> : '—'}</td>
                </tr>
              );
            })}
            {rows.length === 0 && <tr><td colSpan={7}><Empty icon="search" title="No stocks match" text="Try another name or sector." /></td></tr>}
          </tbody>
        </table></div>
      </section>
    </>
  );
}

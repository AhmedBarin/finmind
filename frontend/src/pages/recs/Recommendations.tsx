import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api } from '../../api/endpoints';
import { keys, useEvaluations, useMarket } from '../../api/hooks';
import type { Decision, Evaluation } from '../../api/types';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { DecisionPill, Empty, ErrorBox, GateList, Icon, Notice, PageHead, PageSkeleton, Ring, Spark, Tabs } from '../../components/ui';
import { DEC_ORDER, gatesFor, HAS_RESULT, mainReason, NOT_ADVICE, reasonText, RISK } from '../../lib/domain';
import { dcls, f0, f2, fdt, fdy, sentence, symbolOf, tickerOf } from '../../lib/format';
import { useSession } from '../../lib/session';
import { RecCard } from './RecCard';

export function Recommendations() {
  const { tab } = useParams();
  usePageMeta(['Recommendations', tab === 'evaluate' ? 'Evaluate' : tab === 'history' ? 'History' : 'For you']);
  const { profile } = useSession();
  const qc = useQueryClient();
  const { toast } = useOverlays();
  const market = useMarket();
  const evals = useEvaluations(true);
  const [refreshing, setRefreshing] = useState(false);

  if (market.isPending || evals.isPending) return <PageSkeleton />;
  const err = market.error ?? evals.error;
  if (err) return <ErrorBox error={err} onRetry={() => { void market.refetch(); void evals.refetch(); }} />;

  const all = Object.values(evals.data!).sort((a, b) => DEC_ORDER[a.result.decision] - DEC_ORDER[b.result.decision] || (b.result.setup_score ?? 0) - (a.result.setup_score ?? 0));
  const ok = all.filter((e) => HAS_RESULT.includes(e.result.decision));
  const run = async () => {
    setRefreshing(true);
    try {
      await qc.invalidateQueries({ queryKey: keys.market });
      await qc.refetchQueries({ queryKey: keys.evaluations });
      toast('Evaluation finished.');
    } catch (e) { toast(e instanceof Error ? e.message : 'Failed'); } finally { setRefreshing(false); }
  };

  return (
    <>
      <PageHead eyebrow={`Profile v${profile!.profile_version} · ${RISK[profile!.risk_profile]}`} title="Recommendations"
        lead="Every EGX30 stock, checked against data quality, your exclusions, liquidity and risk band, and then its technical families."
        actions={<button className="btn" onClick={run} disabled={refreshing} aria-busy={refreshing}><Icon name="refresh" />Run evaluation</button>} />
      <Tabs items={[{ to: '/recommendations', label: 'For you', count: ok.length }, { to: '/recommendations/evaluate', label: 'Evaluate a stock' }, { to: '/recommendations/history', label: 'History' }]} />
      {tab === 'evaluate' ? <Evaluate /> : tab === 'history' ? <History /> : <ForYou all={all} />}
    </>
  );
}

function ForYou({ all }: { all: Evaluation[] }) {
  const { profile } = useSession();
  const market = useMarket();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [filter, setFilter] = useState<'all' | Decision>('all');
  const [view, setView] = useState<'cards' | 'table'>('cards');
  const stockOf = (sym: string) => market.data?.stocks.find((s) => s.symbol === sym);
  const ok = all.filter((e) => HAS_RESULT.includes(e.result.decision));
  const blocked = all.filter((e) => !HAS_RESULT.includes(e.result.decision));
  const shown = ok.filter((e) => filter === 'all' || e.result.decision === filter);
  const first = params.get('first') ? ok.find((e) => e.result.decision === 'BUY') : undefined;
  const evaluatedAt = all.reduce((m, e) => (e.created_at > m ? e.created_at : m), '');

  return (
    <>
      {params.get('first') && (
        <section className="card lime reveal" style={{ padding: 36 }}>
          <div className="row between wrap" style={{ gap: 24 }}>
            <div className="stack" style={{ gap: 8, maxWidth: 640 }}>
              <div className="eyebrow" style={{ color: 'rgba(31,33,31,.6)' }}>Profile v{profile!.profile_version} is active</div>
              <h2 className="h1" style={{ fontSize: 30 }}>Your first recommendations are ready</h2>
              <p>FinMind checked {all.length} EGX30 stocks against your profile. {ok.length} have a result, {blocked.filter((e) => e.result.decision === 'EXCLUDED').length} are blocked by your filters and {blocked.filter((e) => e.result.decision === 'NO_RECOMMENDATION').length} have no usable data.</p>
            </div>
            {first && <Link className="btn primary lg" to={`/recommendations/stock/${symbolOf(first.result.ticker)}`}>See why {symbolOf(first.result.ticker)} ranks first <Icon name="arrowR" /></Link>}
          </div>
        </section>
      )}
      <div className="row between wrap" style={{ gap: 16 }}>
        <div className="seg" role="group" aria-label="Filter by decision">
          {([['all', 'All'], ['BUY', 'Buy setup'], ['WATCH', 'Watch'], ['AVOID', 'Avoid']] as const).map(([k, l]) => <button key={k} aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
        </div>
        <div className="row" style={{ gap: 12 }}>
          <span className="meta hide-m">Evaluated {fdt(evaluatedAt)}</span>
          <div className="seg" role="group" aria-label="Layout">
            <button aria-pressed={view === 'cards'} onClick={() => setView('cards')}>Cards</button>
            <button aria-pressed={view === 'table'} onClick={() => setView('table')}>Table</button>
          </div>
        </div>
      </div>
      {view === 'cards' ? (
        <div className="grid g3" id="recs-grid">
          {shown.length ? shown.map((e, i) => <RecCard key={e.recommendation_id} ev={e} stock={stockOf(symbolOf(e.result.ticker))} top={i === 0 && e.result.decision === 'BUY'} />)
            : <div className="card"><Empty icon="search" title="No stocks match this filter" text="Try another decision." /></div>}
        </div>
      ) : (
        <div className="plain"><div className="tablewrap"><table className="tbl">
          <thead><tr><th>Stock</th><th className="r">Last</th><th className="hide-m">60 days</th><th>Decision</th><th>Confidence</th><th className="r">Setup</th><th className="hide-m">Regime</th><th /></tr></thead>
          <tbody>{shown.map((e) => {
            const sym = symbolOf(e.result.ticker), s = stockOf(sym);
            return (
              <tr key={sym} className="clickrow" onClick={() => navigate(`/recommendations/stock/${sym}`)}>
                <td><span className="ticker">{sym}</span><div className="meta">{s?.name_en}</div></td>
                <td className="r">{f2(s?.last_close)}</td>
                <td className="hide-m" style={{ width: 130 }}><Spark data={s?.closes ?? []} tone={dcls(s?.change_pct)} height={32} /></td>
                <td><DecisionPill decision={e.result.decision} /></td><td>{e.result.confidence}</td>
                <td className="r">{e.result.setup_score != null ? f0(e.result.setup_score) : '—'}</td>
                <td className="hide-m">{sentence(e.result.regime ?? '—')}</td>
                <td className="r"><Link className="btn sm" to={`/recommendations/stock/${sym}`} onClick={(ev) => ev.stopPropagation()}>Details</Link></td>
              </tr>
            );
          })}</tbody>
        </table></div></div>
      )}
      <section className="section">
        <div className="section-head"><div><h2 className="h2">Without a result</h2><p className="lead">These stocks stopped at a gate. FinMind shows why instead of hiding them.</p></div></div>
        <div className="plain"><div className="list">
          {blocked.length ? blocked.map((e) => {
            const sym = symbolOf(e.result.ticker);
            return (
              <div className="li" key={sym}>
                <div className="row" style={{ gap: 20, minWidth: 0 }}><span className="ticker" style={{ width: 52 }}>{sym}</span><div style={{ minWidth: 0 }}><b>{stockOf(sym)?.name_en ?? sym}</b><div className="meta">{mainReason(e)}</div></div></div>
                <div className="row" style={{ flex: 'none' }}><DecisionPill decision={e.result.decision} /><Link className="btn sm hide-m" to={`/recommendations/stock/${sym}`}>Details</Link></div>
              </div>
            );
          }) : <p className="sub">Every stock produced a result.</p>}
        </div></div>
      </section>
      <Notice>{NOT_ADVICE}</Notice>
    </>
  );
}

function Evaluate() {
  const { profile } = useSession();
  const market = useMarket();
  const qc = useQueryClient();
  const stocks = market.data?.stocks ?? [];
  const [pick, setPick] = useState(stocks[0]?.symbol ?? '');
  const evaluate = useMutation({
    mutationFn: async (sym: string) => (await api.recs.batch([tickerOf(sym)])).evaluations[0]!,
    onSuccess: (ev) => qc.setQueryData<Record<string, Evaluation>>(keys.evaluations, (m) => (m ? { ...m, [symbolOf(ev.result.ticker)]: ev } : m)),
  });
  return (
    <div className="grid g-side" style={{ alignItems: 'start' }}>
      <section className="card solid stack" style={{ gap: 22 }}>
        <div><h2 className="h2">Evaluate one stock</h2><p className="meta">Runs the same gates against profile v{profile!.profile_version} and the newest snapshot. The result is saved to your history.</p></div>
        <div className="field"><label htmlFor="ev-pick">Stock</label>
          <select className="select" id="ev-pick" value={pick} onChange={(e) => setPick(e.target.value)}>
            {stocks.map((s) => <option key={s.symbol} value={s.symbol}>{s.symbol} · {s.name_en}</option>)}
          </select></div>
        <button className="btn primary lg" id="ev-go" onClick={() => evaluate.mutate(pick)} disabled={evaluate.isPending} aria-busy={evaluate.isPending}>Evaluate</button>
      </section>
      <section>
        {evaluate.isPending ? <div className="card stack"><div className="skel" style={{ height: 28, width: '60%' }} /><div className="skel" style={{ height: 96 }} /><div className="skel" style={{ height: 220 }} /></div>
          : evaluate.error ? <ErrorBox error={evaluate.error} />
          : evaluate.data ? <EvalResult ev={evaluate.data} />
          : <div className="card"><Empty icon="recs" title="Pick a stock and evaluate" text="The result shows every gate, the decision and its audit record." /></div>}
      </section>
    </div>
  );
}

function EvalResult({ ev }: { ev: Evaluation }) {
  const { profile } = useSession();
  const market = useMarket();
  const r = ev.result, sym = symbolOf(r.ticker), s = market.data?.stocks.find((x) => x.symbol === sym);
  return (
    <div className="card reveal stack" style={{ gap: 24 }}>
      <div className="row between wrap">
        <div><div className="eyebrow">{s?.sector ?? 'EGX'} · Data {fdy(r.trading_date)}</div><h2 className="h2" style={{ marginTop: 6 }}>{sym} · {s?.name_en}</h2></div>
        <Link className="btn sm" to={`/recommendations/stock/${sym}`}>Open full record</Link>
      </div>
      {HAS_RESULT.includes(r.decision) || r.setup_score !== null ? (
        <div className="row wrap" style={{ gap: 28, alignItems: 'center' }}>
          <Ring value={r.setup_score} size={96} stroke={8} />
          <div className="stack" style={{ gap: 8 }}><div><DecisionPill decision={r.decision} large /></div><div className="big">{r.confidence}<small>confidence</small></div><div className="meta">Setup score {f0(r.setup_score)}/100 · {sentence(r.regime ?? '')}</div></div>
        </div>
      ) : (
        <Notice tone={r.decision === 'EXCLUDED' ? 'neg' : 'warn'}><b>{r.decision === 'EXCLUDED' ? 'Excluded by a profile rule.' : 'No recommendation.'}</b> {mainReason(ev)}</Notice>
      )}
      {r.setup_score !== null && !HAS_RESULT.includes(r.decision) && <Notice tone={r.decision === 'EXCLUDED' ? 'neg' : 'warn'}><b>{r.decision === 'EXCLUDED' ? 'Excluded by a profile rule.' : 'Recommendation unavailable.'}</b> {mainReason(ev)} Scores and available gates below were still calculated.</Notice>}
      <div><h3 className="h3" style={{ marginBottom: 4 }}>Gates</h3><GateList gates={gatesFor(r, profile)} /></div>
    </div>
  );
}

function History() {
  const navigate = useNavigate();
  const history = useQuery({ queryKey: ['rec-history'], queryFn: () => api.recs.history(200) });
  if (history.isPending) return <div className="skel" style={{ height: 300 }} />;
  if (history.error) return <ErrorBox error={history.error} onRetry={() => void history.refetch()} />;
  const h = history.data;
  return (
    <div className="plain">
      <div className="cardhead"><div><h2 className="h2">Evaluation history</h2><p className="meta">Every distinct result is logged with its snapshot date and configuration. Identical re-evaluations reuse the existing record.</p></div><span className="pill">{h.count} records</span></div>
      {h.count ? (
        <div className="tablewrap"><table className="tbl">
          <thead><tr><th>Recorded</th><th>Stock</th><th>Decision</th><th>Confidence</th><th>Reason</th><th className="hide-m">Data date</th><th className="hide-m">Config</th><th /></tr></thead>
          <tbody>{h.recommendations.map((r) => {
            const sym = symbolOf(r.ticker);
            return (
              <tr key={r.id} className="clickrow" onClick={() => navigate(`/recommendations/stock/${sym}`)}>
                <td>{fdt(r.created_at)}</td><td><span className="ticker">{sym}</span></td><td><DecisionPill decision={r.decision} /></td><td>{r.confidence}</td>
                <td className="meta" style={{ whiteSpace: 'normal', minWidth: 220 }}>{r.blockers.length ? r.blockers.map(reasonText).join(' ') : 'Every gate passed.'}</td>
                <td className="hide-m">{fdy(r.trading_date)}</td><td className="hide-m meta">{r.config_version}</td>
                <td className="r"><Link className="btn sm" to={`/recommendations/stock/${sym}`} onClick={(e) => e.stopPropagation()}>Open</Link></td>
              </tr>
            );
          })}</tbody>
        </table></div>
      ) : <Empty icon="db" title="No evaluations yet" text="Open the For you tab to run your first evaluation." />}
    </div>
  );
}

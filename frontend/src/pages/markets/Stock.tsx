import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { api } from '../../api/endpoints';
import { useEvaluations, useMarket } from '../../api/hooks';
import type { MarketStock, RoutedQuestion, Snapshot } from '../../api/types';
import { Chart, RangeButtons, RangeChange, useChartRange } from '../../components/Chart';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { RichText } from '../../components/RichText';
import { CountUp, DecisionPill, Empty, ErrorBox, Icon, Notice, PageHead, PageSkeleton, Skeleton, Tabs, Typing } from '../../components/ui';
import { companyName, confidenceText, enumText, FAMILIES, HAS_RESULT, mainReason, notAdvice, qualityFlagText, sectorName } from '../../lib/domain';
import { daysAgoIso, dcls, f0, f1, f2, fd, fdt, fdy, isArabic, ord, pct, sentence, symbolOf, tickerOf } from '../../lib/format';
import { currentLocale, t, tx } from '../../lib/i18n';
import { useOptionalUserId, useSession } from '../../lib/session';
import { usePersistedQaLog, useWatchlist } from '../../lib/storage';
import { NewsRow } from '../news/articles';

const TABS = ['technicals', 'snapshots', 'news', 'ask'] as const;

export function Stock() {
  const params = useParams();
  const sym = symbolOf(params.symbol);
  const tab = (TABS as readonly string[]).includes(params.tab ?? '') ? params.tab : undefined;
  usePageMeta(['Markets', sym, tab ? sentence(tab) : 'Overview']);
  const { user } = useSession();
  const { toast } = useOverlays();
  const market = useMarket();
  const evals = useEvaluations(true);
  const watch = useWatchlist(user?.id ?? 'anon');
  const watching = watch.has(sym);

  if (market.isPending) return <PageSkeleton />;
  if (market.error) return <ErrorBox error={market.error} onRetry={() => void market.refetch()} />;
  const s = market.data.stocks.find((x) => x.symbol === sym);
  if (!s) return <Navigate to="/markets" replace />;
  const ev = evals.data?.[sym];
  const stale = (s.sessions_behind ?? 0) > 0;

  return (
    <>
      <PageHead back={['/markets', t('Markets')]} eyebrow={`${s.sector ? sectorName(s.sector) : 'EGX'} · EGX · ${sym}`} title={companyName(s) || sym} hero
        actions={<>
          <button className={`btn${watching ? ' on' : ''}`} onClick={() => { const added = watch.toggle(sym); toast(added ? t('{sym} added to your watchlist on this device', { sym }) : t('{sym} removed from your watchlist', { sym })); }}><Icon name="star" />{watching ? t('Watching') : t('Watch')}</button>
          <Link className="btn primary" to={`/markets/${sym}/ask`}><Icon name="asst" />{t('Ask about {sym}', { sym })}</Link>
        </>} />
      <div className="row wrap" style={{ gap: 18, alignItems: 'baseline', marginTop: -8 }}>
        <span className="display"><CountUp value={s.last_close} format={f2} /></span><span className="meta">{t('EGP')}</span>
        <span className={`delta ${stale ? '' : dcls(s.change_pct)}`} style={{ fontSize: 18 }}>{s.last_price_date == null ? t('No price data yet') : stale ? t('No close since {date}', { date: fdy(s.last_price_date) }) : t('{change} on {date}', { change: pct(s.change_pct), date: fd(s.last_price_date) })}</span>
        {ev && <DecisionPill decision={ev.result.decision} />}
      </div>
      <Tabs items={[{ to: `/markets/${sym}`, label: t('Overview') }, { to: `/markets/${sym}/technicals`, label: t('Technicals') }, { to: `/markets/${sym}/snapshots`, label: t('Snapshots') }, { to: `/markets/${sym}/news`, label: t('News') }, { to: `/markets/${sym}/ask`, label: t('Ask') }]} />
      {tab === 'technicals' ? <Technicals sym={sym} /> : tab === 'snapshots' ? <Snapshots sym={sym} /> : tab === 'news' ? <StockNews sym={sym} /> : tab === 'ask' ? <Ask stock={s} /> : <Overview stock={s} />}
    </>
  );
}

function Overview({ stock: s }: { stock: MarketStock }) {
  const tk = tickerOf(s.symbol);
  const evals = useEvaluations(true);
  const prices = useQuery({ queryKey: ['prices', tk], queryFn: () => api.technical.prices(tk, daysAgoIso(400)) });
  const snap = useQuery({ queryKey: ['snapshot', tk], queryFn: () => api.technical.latest(tk), retry: false });
  const [range, setRange] = useChartRange();
  const series = useMemo(() => {
    const pts = (prices.data?.prices ?? [])
      .map((p) => [p.date, Number(p.adj_close ?? p.raw_close)] as const)
      .filter((x) => Number.isFinite(x[1]))
      .sort((a, b) => (a[0] < b[0] ? -1 : 1));
    return { dates: pts.map((x) => x[0]), values: pts.map((x) => x[1]) };
  }, [prices.data]);
  const ev = evals.data?.[s.symbol], r = ev?.result, ind = (snap.data?.indicators ?? {}) as Record<string, number | null | undefined>;
  const stale = (s.sessions_behind ?? 0) > 0;
  return (
    <>
      <div className="g-stock">
        <section className="surface-main stack" style={{ gap: 16 }}>
          <div className="row between wrap"><div><span className="meta">{t('Closing price')}</span> <span style={{ marginInlineStart: 8 }}><RangeChange series={series} range={range} /></span></div><RangeButtons value={range} onChange={setRange} /></div>
          {prices.isPending ? <Skeleton height={300} /> : prices.error ? <ErrorBox error={prices.error} /> : <Chart series={series} range={range} label={t('{sym} closing price', { sym: s.symbol })} />}
          <div className="meta">{t('End-of-day closes · {n} sessions stored', { n: series.values.length })} · {stale ? t('Stale since {date}', { date: fdy(s.last_price_date) }) : t('Latest close {date}', { date: fdy(s.last_price_date) })}{snap.data ? ` · ${snap.data.config_version}` : ''}</div>
        </section>
        <section className="card stack" style={{ gap: 20 }}>
          <div className="row between"><h2 className="h2">{t('Today’s result')}</h2>{r && <DecisionPill decision={r.decision} />}</div>
          {!ev ? <p className="sub">{t('No evaluation yet.')}</p> : HAS_RESULT.includes(r!.decision) ? (
            <>
              <div className="row" style={{ gap: 14, alignItems: 'baseline' }}><span className="display">{f0(r!.setup_score)}</span><span className="meta">{t('setup score')}<br />{confidenceText(r!.confidence)}</span></div>
              <ul className="why">{(r!.what_would_change_it?.length ? r!.what_would_change_it : [t('Every gate passed for your profile.')]).slice(0, 3).map((w) => <li key={w}>{tx(w)}</li>)}</ul>
            </>
          ) : <p className="sub">{mainReason(ev)}</p>}
          <Link className="btn block" to={`/recommendations/stock/${s.symbol}`}>{t('Open the full record')} <Icon name="arrowR" /></Link>
        </section>
      </div>
      <div className="stats four">
        {([['RSI (14)', f1(snap.data?.rsi)], ['ADX (14)', f1(ind.adx14)], [t('ATR percentile'), ind.atr_pct_percentile_1y != null ? ord(ind.atr_pct_percentile_1y) : '—'], [t('Liquidity'), ind.liquidity_rank_pct != null ? t('{rank} pct', { rank: ord(ind.liquidity_rank_pct) }) : '—']] as const).map(([a, b]) => (
          <div key={a}><div className="lbl">{a}</div><div className="big">{b}</div></div>
        ))}
      </div>
      <Notice>{notAdvice()}</Notice>
    </>
  );
}

function Technicals({ sym }: { sym: string }) {
  const tk = tickerOf(sym);
  const snap = useQuery({ queryKey: ['snapshot', tk], queryFn: () => api.technical.latest(tk), retry: false });
  if (snap.isPending) return <Skeleton height={320} />;
  if (snap.error) return snap.error instanceof ApiError && snap.error.status === 404
    ? <div className="card"><Empty icon="db" title={t('No snapshot yet')} text={t('FinMind builds a snapshot after each successful end-of-day price fetch.')} /></div>
    : <ErrorBox error={snap.error} />;
  const x = snap.data, fam = ((x.scores as Record<string, unknown>).family_scores ?? {}) as Record<string, { score?: number; state?: string }>;
  const ind = x.indicators as Record<string, number | null | undefined>, valid = x.data_quality_status === 'valid';
  return (
    <>
      {!valid && <Notice tone="warn">{t('The newest snapshot ({date}) is', { date: fdy(x.date) })} <b>{enumText(x.data_quality_status)}</b>{x.quality_flags.length ? `: ${x.quality_flags.map(qualityFlagText).join(t(', '))}` : ''}. {t('FinMind won’t use it for recommendations or alerts.')}</Notice>}
      <div className="stats four">
        {FAMILIES.map(([k, n]) => {
          const sc = fam[k]?.score;
          return (
            <div key={k}><div className="lbl">{n}</div><div className="big">{sc != null ? f0(sc) : '—'}<small>/100</small></div>
              <div className="meter" style={{ marginTop: 14 }}><i style={{ width: `${sc ?? 0}%`, background: (sc ?? 0) >= 55 ? 'var(--accent)' : 'var(--warn)' }} /></div>
              <div className="meta" style={{ marginTop: 8 }}>{fam[k]?.state ? enumText(fam[k]?.state) : ''}</div></div>
          );
        })}
      </div>
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <section className="plain"><div className="cardhead"><div><h2 className="h2">{t('Indicators')}</h2><p className="meta">{t('Stored values from the {date} snapshot', { date: fdy(x.date) })}</p></div></div>
          <dl className="kv">
            <div><dt>{t('Market regime')}</dt><dd>{enumText(x.regime)}</dd></div><div><dt>{t('Risk label')}</dt><dd>{enumText(x.risk_label)}</dd></div>
            <div><dt>RSI (14)</dt><dd>{f1(x.rsi)}</dd></div><div><dt>ADX (14)</dt><dd>{f1(ind.adx14)}</dd></div>
            <div><dt>SMA 20 / 50</dt><dd>{f2(x.sma_20)} / {f2(x.sma_50)}</dd></div><div><dt>SMA 200</dt><dd>{f2(ind.sma200)}</dd></div>
            <div><dt>{t('ATR (14) · percentile')}</dt><dd>{f2(x.atr)} · {ord(ind.atr_pct_percentile_1y)}</dd></div>
            <div><dt>{t('Liquidity percentile')}</dt><dd>{ind.liquidity_rank_pct != null ? ord(ind.liquidity_rank_pct) : t('Not ranked')}</dd></div>
            <div><dt>{t('Support / resistance')}</dt><dd>{f2(ind.support)} / {f2(ind.resistance)}</dd></div>
            <div><dt>{t('Setup score')}</dt><dd>{x.setup_score != null ? `${f0(x.setup_score)}/100` : '—'}</dd></div>
          </dl></section>
        <section className="plain"><div className="cardhead"><div><h2 className="h2">{t('Provenance')}</h2><p className="meta">{t('Where these numbers come from')}</p></div><span className={`pill ${valid ? 'pos' : 'warn'}`}>{enumText(x.data_quality_status)}</span></div>
          <dl className="kv">
            <div><dt>{t('Trading date')}</dt><dd>{fdy(x.date)}</dd></div><div><dt>{t('Calculated')}</dt><dd>{fdt(x.calculated_at)}</dd></div>
            <div><dt>{t('Configuration')}</dt><dd>{x.config_version}</dd></div><div><dt>{t('Sessions used')}</dt><dd>{String((x.input_data as Record<string, unknown>).calculation_window_sessions ?? '—')}</dd></div>
            <div><dt>{t('Quality flags')}</dt><dd>{x.quality_flags.length ? x.quality_flags.map(qualityFlagText).join(t(', ')) : t('None')}</dd></div>
            <div><dt>{t('Input hash')}</dt><dd style={{ fontFamily: 'monospace', fontSize: 12 }}>{x.input_hash.slice(0, 12)}…</dd></div>
          </dl></section>
      </div>
    </>
  );
}

/** One row per trading day: the history endpoint returns ranked and unranked variants. */
const byDate = (snaps: Snapshot[]) => { const seen = new Set<string>(); return snaps.filter((x) => (seen.has(x.date) ? false : (seen.add(x.date), true))); };

function Snapshots({ sym }: { sym: string }) {
  const tk = tickerOf(sym);
  const history = useQuery({ queryKey: ['snapshots', tk], queryFn: () => api.technical.history(tk) });
  const snaps = useMemo(() => byDate(history.data?.snapshots ?? []).slice(0, 20), [history.data]);
  const valid = snaps.filter((x) => x.data_quality_status === 'valid');
  const [a, setA] = useState<string>();
  const [b, setB] = useState<string>();
  const first = a ?? valid[valid.length - 1]?.date, second = b ?? valid[0]?.date;
  const cmp = useQuery({ queryKey: ['compare', tk, first, second], enabled: !!first && !!second && valid.length > 1, queryFn: () => api.technical.compare(tk, first!, second!) });
  if (history.isPending) return <Skeleton height={320} />;
  if (history.error) return <ErrorBox error={history.error} />;
  const famScore = (x: Snapshot, k: string) => (((x.scores as Record<string, unknown>).family_scores ?? {}) as Record<string, { score?: number }>)[k]?.score;
  return (
    <div className="grid g-side" style={{ alignItems: 'start' }}>
      <section className="plain"><div className="cardhead"><div><h2 className="h2">{t('Snapshot history')}</h2><p className="meta">{t('One row per trading day, newest first. Invalid days are kept and marked.')}</p></div></div>
        {snaps.length ? (
          <div className="tablewrap"><table className="tbl">
            <thead><tr><th>{t('Date')}</th><th className="r">{t('Setup')}</th><th className="r hide-m">RSI</th><th className="hide-m">{t('Regime')}</th><th>{t('Status')}</th></tr></thead>
            <tbody>{snaps.map((x) => (
              <tr key={x.date}><td>{fdy(x.date)}<div className="meta">{x.config_version}</div></td><td className="r">{x.setup_score != null ? f0(x.setup_score) : '—'}</td><td className="r hide-m">{f1(x.rsi)}</td><td className="hide-m">{enumText(x.regime)}</td>
                <td>{x.data_quality_status === 'valid' ? <span className="pill pos">{t('Valid')}</span> : <span className="pill warn">{enumText(x.data_quality_status)}</span>}</td></tr>
            ))}</tbody>
          </table></div>
        ) : <Empty icon="db" title={t('No snapshots')} text={t('No data for this stock yet.')} />}
      </section>
      <section className="card stack" style={{ gap: 20 }}>
        <div><h2 className="h2">{t('Compare two dates')}</h2><p className="meta">{t('See what moved between snapshots.')}</p></div>
        {valid.length > 1 ? (
          <>
            <div className="grid g2" style={{ gap: 12 }}>
              <div className="field"><label htmlFor="cmp-a">{t('From')}</label><select className="select" id="cmp-a" value={first} onChange={(e) => setA(e.target.value)}>{valid.map((x) => <option key={x.date} value={x.date}>{fdy(x.date)}</option>)}</select></div>
              <div className="field"><label htmlFor="cmp-b">{t('To')}</label><select className="select" id="cmp-b" value={second} onChange={(e) => setB(e.target.value)}>{valid.map((x) => <option key={x.date} value={x.date}>{fdy(x.date)}</option>)}</select></div>
            </div>
            {cmp.isPending ? <Skeleton height={200} /> : cmp.error ? <ErrorBox error={cmp.error} /> : !cmp.data?.first || !cmp.data.second ? <p className="sub">{t('One of these dates has no snapshot.')}</p> : (() => {
              const x = cmp.data.first, y = cmp.data.second, xi = x.indicators as Record<string, number>, yi = y.indicators as Record<string, number>;
              const rows: [string, number | null | undefined, number | null | undefined, number][] = [
                [t('Close'), xi.close, yi.close, 2], [t('Setup score'), x.setup_score, y.setup_score, 0], [t('Trend'), famScore(x, 'trend'), famScore(y, 'trend'), 0],
                [t('Momentum'), famScore(x, 'momentum'), famScore(y, 'momentum'), 0], [t('Volume'), famScore(x, 'volume'), famScore(y, 'volume'), 0],
                ['RSI (14)', x.rsi, y.rsi, 1], ['ADX (14)', xi.adx14, yi.adx14, 1], [t('ATR percentile'), xi.atr_pct_percentile_1y, yi.atr_pct_percentile_1y, 0],
              ];
              const fx = (v: number | null | undefined, d: number) => (v == null ? '—' : v.toFixed(d));
              return (
                <table className="tbl diff"><thead><tr><th>{t('Field')}</th><th className="r">{fd(x.date)}</th><th className="r">{fd(y.date)}</th><th className="r">{t('Change')}</th></tr></thead>
                  <tbody>
                    {rows.map(([n, p, q, d]) => { const dv = p != null && q != null ? q - p : null; return (
                      <tr key={n}><td>{n}</td><td className="r">{fx(p, d)}</td><td className="r">{fx(q, d)}</td>
                        <td className="r"><span className={`delta ${dv == null || Math.abs(dv) < 1e-9 ? '' : dcls(dv)}`}>{dv == null ? '—' : `${dv > 0 ? '+' : dv < 0 ? '−' : ''}${Math.abs(dv).toFixed(d)}`}</span></td></tr>
                    ); })}
                    <tr><td>{t('Regime')}</td><td className="r">{enumText(x.regime)}</td><td className="r">{enumText(y.regime)}</td><td className="r">{x.regime === y.regime ? t('Same') : <span className="pill acc">{t('Changed')}</span>}</td></tr>
                  </tbody></table>
              );
            })()}
          </>
        ) : <p className="sub">{t('Needs at least two valid snapshots.')}</p>}
      </section>
    </div>
  );
}

function StockNews({ sym }: { sym: string }) {
  const news = useQuery({ queryKey: ['news', 'company', sym], queryFn: () => api.news.company(sym), retry: false });
  if (news.isPending) return <Skeleton height={200} />;
  if (news.error) return news.error instanceof ApiError && news.error.status === 404
    ? <section className="plain"><Empty icon="news" title={t('No company match')} text={t('FinMind has no news company record for {sym}.', { sym })} /></section>
    : <ErrorBox error={news.error} />;
  const arts = news.data.data.articles;
  return <section className="plain">{arts.length ? <div className="list">{arts.map((n) => <NewsRow key={n.article_id} n={n} />)}</div> : <Empty icon="news" title={t('No linked news')} text={t('No permitted article is linked to {sym}. Missing news is reported as missing, never guessed.', { sym })} />}</section>;
}

/** Answer from /explanations/question: stock Q&A facts and/or the rule-based recommendation. */
export function RoutedAnswer({ x, sym }: { x: RoutedQuestion; sym?: string }) {
  return (
    <>
      {x.clarification && <div className="msg">{x.clarification}</div>}
      {x.stock_qa && (
        <div className={`msg${isArabic(x.stock_qa.answer) ? ' ar' : ''}`}>
          <RichText text={x.stock_qa.answer} />
          {x.stock_qa.facts.length > 0 && <div className="cites">{x.stock_qa.facts.slice(0, 6).map((f) => <span key={f.label}>{f.label}: {f.value}</span>)}</div>}
          {x.stock_qa.data_date && <span className="disc">{t('Data as of {date}', { date: fdy(x.stock_qa.data_date) })}</span>}
        </div>
      )}
      {x.recommendations.map((ev) => {
        const k = symbolOf(ev.result.ticker);
        return <div key={k} className="msg">{t('The rule-based result for {sym} is', { sym: k })} <DecisionPill decision={ev.result.decision} /> ({confidenceText(ev.result.confidence)}). <Link className="link" to={`/recommendations/stock/${k}`}>{t('Open the record')}</Link> {t('to see why.')}</div>;
      })}
      {x.recommendation_question && !x.recommendations.length && <div className="msg">{t('Stock Q&A doesn’t recommend.')} {sym && <>{t('See the')} <Link className="link" to={`/recommendations/stock/${sym}`}>{t('recommendation record for {sym}', { sym })}</Link>.</>}</div>}
    </>
  );
}
export const explainError = (e: unknown) => e instanceof ApiError && e.status === 503
  ? t('This needs the explanation agent, which isn’t configured on this server.') : e instanceof Error ? e.message : t('Failed');

function Ask({ stock: s }: { stock: MarketStock }) {
  const userId = useOptionalUserId();
  const [log, setLog] = usePersistedQaLog<RoutedQuestion>(`fm-stock-ask-${userId}-${s.symbol}`);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [log, busy]);
  const ask = async (q: string) => {
    setBusy(true);
    setLog((l) => [...l, { q }]);
    try {
      const a = await api.explain.question(q, [tickerOf(s.symbol)], isArabic(q) ? 'ar' : /[a-z]/i.test(q) ? 'en' : currentLocale());
      setLog((l) => [...l.slice(0, -1), { q, a }]);
    } catch (err) { setLog((l) => [...l.slice(0, -1), { q, err }]); } finally { setBusy(false); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim()) { void ask(text.trim()); setText(''); } };
  return (
    <div className="grid g-side" style={{ alignItems: 'start' }}>
      <section className="card solid chat-panel">
        <div className="row between"><div><h2 className="h2">{t('Ask about {sym}', { sym: s.symbol })}</h2><p className="meta">{t('Stock Q&A · answers only from stored data')}</p></div><span className="pill acc">{t('Data as of {date}', { date: fd(s.last_price_date) })}</span></div>
        <div className="chat" ref={box} style={{ flex: 1 }}>
          <div className="msg">{t('Ask anything about {sym}’s stored technical data. Every answer lists the facts it used.', { sym: s.symbol })}</div>
          {log.map((m, i) => (
            <div key={i} style={{ display: 'contents' }}>
              <div className="msg me">{m.q}</div>
              {m.a && <RoutedAnswer x={m.a} sym={s.symbol} />}
              {m.err !== undefined && <div className="msg">{explainError(m.err)}</div>}
            </div>
          ))}
          {busy && <Typing />}
        </div>
        <div className="chips">{[t('What is {sym}\'s RSI?', { sym: s.symbol }), t('What regime is {sym} in?', { sym: s.symbol }), t('Should I buy {sym}?', { sym: s.symbol })].map((q) => <button key={q} className="chip" disabled={busy} onClick={() => void ask(q)}>{q}</button>)}</div>
        <form className="composer" onSubmit={submit}><input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('Ask a question about {sym}', { sym: s.symbol })} aria-label={t('Question')} maxLength={4000} /><button className="btn primary" disabled={busy}>{t('Ask')}</button></form>
      </section>
      <aside className="stack"><Notice>{t('Stock Q&A describes stored data. It doesn’t recommend. A buy or sell question is answered by pointing you to the recommendation result.')}</Notice></aside>
    </div>
  );
}

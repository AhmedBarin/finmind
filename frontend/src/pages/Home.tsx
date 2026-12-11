import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../api/client';
import { api } from '../api/endpoints';
import { useAlerts, useEvaluations, useMarket, useRules } from '../api/hooks';
import type { Evaluation, MarketStock, NewsArticle } from '../api/types';
import { Chart, RangeButtons, RangeChange, useChartRange } from '../components/Chart';
import { usePageMeta } from '../components/Layout';
import { useOverlays } from '../components/overlays';
import { CountUp, DecisionPill, Empty, ErrorBox, Icon, PageHead, PageSkeleton, Skeleton } from '../components/ui';
import { alertReason, companyName, enumText, HAS_RESULT, RISK, sectorName } from '../lib/domain';
import { daysAgoIso, dcls, f1, f2, fdt, fdy, pct, symbolOf, tickerOf } from '../lib/format';
import { firstName, useSession } from '../lib/session';
import { fwd, intlLocale, t, tn, tx } from '../lib/i18n';
import { useTransitionNavigate } from '../lib/motion';
import { useWatchlist } from '../lib/storage';
import { NewsDirection, useArticleDrawer } from './news/articles';
import { RecCard } from './recs/RecCard';
import { useAlertDrawer } from './alerts/AlertDetail';

function WatchedStocksSection({
  stocks,
  evals,
  onToggleWatch,
  openArticle,
}: {
  stocks: MarketStock[];
  evals?: Record<string, Evaluation>;
  onToggleWatch: (sym: string) => void;
  openArticle: (n: NewsArticle) => void;
}) {
  const go = useTransitionNavigate();
  const [selected, setSelected] = useState<string>('');
  const [watchRange, setWatchRange] = useChartRange();
  const activeStock = stocks.find((s) => s.symbol === selected) ?? stocks[stocks.length - 1]!;
  const sym = activeStock.symbol;
  const tk = tickerOf(sym);
  const prices = useQuery({ queryKey: ['prices', tk], queryFn: () => api.technical.prices(tk, daysAgoIso(400)) });
  const snap = useQuery({ queryKey: ['snapshot', tk], queryFn: () => api.technical.latest(tk), retry: false });
  const stockNews = useQuery({ queryKey: ['news', 'company', sym], queryFn: () => api.news.company(sym), retry: false });

  const watchSeries = useMemo(() => {
    const pts = (prices.data?.prices ?? [])
      .map((p) => [p.date, Number(p.adj_close ?? p.raw_close)] as const)
      .filter((x) => Number.isFinite(x[1]))
      .sort((a, b) => (a[0] < b[0] ? -1 : 1));
    return { dates: pts.map((x) => x[0]), values: pts.map((x) => x[1]) };
  }, [prices.data]);

  const ev = evals?.[sym];
  const ind = (snap.data?.indicators ?? {}) as Record<string, number | null | undefined>;
  const stale = (activeStock.sessions_behind ?? 0) > 0;
  const articles = stockNews.data?.data.articles ?? [];
  const newsNotFound = stockNews.error instanceof ApiError && stockNews.error.status === 404;

  return (
    <section className="section">
      <div className="section-head wrap">
        <div>
          <h2 className="h2">{t('Watched stocks')}</h2>
          <p className="lead">{t('Click the chart to open the stock page.')}</p>
        </div>
        {stocks.length > 1 && (
          <div className="watch-tabs" role="group" aria-label={t('Watched stocks')}>
            {stocks.map((s) => (
              <button
                key={s.symbol}
                type="button"
                className="watch-tab"
                aria-pressed={s.symbol === sym}
                onClick={() => setSelected(s.symbol)}
              >
                <span className="ticker">{s.symbol}</span>
                <span className={`delta ${(s.sessions_behind ?? 0) > 0 ? '' : dcls(s.change_pct)}`}>{pct(s.change_pct)}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      <section className="surface-main stack" style={{ gap: 12 }}>
        <div className="row between wrap" style={{ alignItems: 'flex-start', gap: 12 }}>
          <div>
            <div className="row wrap" style={{ gap: 8, alignItems: 'center' }}>
              <span className="ticker">{sym}</span>
              <span className="meta">{companyName(activeStock)}</span>
              {activeStock.sector && <span className="meta">· {sectorName(activeStock.sector)}</span>}
              {ev && <DecisionPill decision={ev.result.decision} />}
            </div>
            <div className="row wrap" style={{ gap: 12, alignItems: 'baseline', marginTop: 6 }}>
              <span className="big">{f2(activeStock.last_close)} <small>{t('EGP')}</small></span>
              <span className={`delta ${stale ? '' : dcls(activeStock.change_pct)}`}>{pct(activeStock.change_pct)}</span>
              <RangeChange series={watchSeries} range={watchRange} />
            </div>
          </div>
          <div className="row wrap" style={{ gap: 8 }}>
            <RangeButtons value={watchRange} onChange={setWatchRange} />
            <button type="button" className="btn sm on" onClick={() => onToggleWatch(sym)}>
              <Icon name="star" />{t('Watching')}
            </button>
          </div>
        </div>

        <div
          className="chart-link"
          role="link"
          tabIndex={0}
          aria-label={t('Open {sym} stock page', { sym })}
          onClick={() => go(`/markets/${sym}`)}
          onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(`/markets/${sym}`); } }}
        >
          {prices.isPending ? <Skeleton height={240} />
            : prices.error ? <ErrorBox error={prices.error} />
            : <Chart series={watchSeries} range={watchRange} label={t('{sym} closing price', { sym })} tall={false} />}
        </div>

        <div className="watch-metrics">
          <div><div className="lbl">RSI (14)</div><div className="val">{f1(snap.data?.rsi)}</div></div>
          <div><div className="lbl">ADX (14)</div><div className="val">{f1(ind.adx14)}</div></div>
          <div><div className="lbl">SMA 20 / 50</div><div className="val">{f2(snap.data?.sma_20)} / {f2(snap.data?.sma_50)}</div></div>
          <div><div className="lbl">{t('Market regime')}</div><div className="val">{snap.data?.regime ? enumText(snap.data.regime) : '—'}</div></div>
        </div>
      </section>

      <div className="plain">
        <div className="cardhead">
          <div><h3 className="h3">{t('{sym} news', { sym })}</h3></div>
          <Link className="link" to={`/markets/${sym}/news`}>{t('All {sym} news', { sym })} {fwd()}</Link>
        </div>
        <div className="list">
          {stockNews.isPending ? <Skeleton height={120} />
            : stockNews.error && !newsNotFound ? <p className="sub">{t('News isn’t available right now.')}</p>
            : articles.length ? articles.slice(0, 4).map((n) => (
              <div key={n.article_id} className="li clickrow" onClick={() => openArticle(n)}>
                <div>
                  <div className="row" style={{ gap: 10 }}><NewsDirection direction={n.direction} analysisStatus={n.analysis_status} /><span className="ticker">{sym}</span></div>
                  <b style={{ display: 'block', marginTop: 8 }}>{n.title}</b>
                  <div className="meta">{n.source_name} · {fdt(n.published_at)}</div>
                </div>
                <Icon name="arrowR" />
              </div>
            ))
            : <p className="sub">{t('No linked news for {sym} yet.', { sym })}</p>}
        </div>
      </div>
    </section>
  );
}

export function Home() {
  usePageMeta(['Home']);
  const { user, profile } = useSession();
  const market = useMarket();
  const evals = useEvaluations(!!profile);
  const alerts = useAlerts(!!profile);
  const rules = useRules(!!profile);
  const symbols = market.data?.stocks.map((s) => s.symbol) ?? [];
  const news = useQuery({ queryKey: ['news', 'recent', symbols], queryFn: () => api.news.recent(symbols, 24 * 7), enabled: symbols.length > 0 });
  const [range, setRange] = useChartRange();
  const openArticle = useArticleDrawer();
  const openAlert = useAlertDrawer();
  const { toast } = useOverlays();
  const watch = useWatchlist(user?.id ?? 'anon');

  if (market.isPending) return <PageSkeleton />;
  if (market.error) return <ErrorBox error={market.error} onRetry={() => void market.refetch()} />;
  const m = market.data;
  const list = evals.data ? Object.values(evals.data) : [];
  const buys = list.filter((e) => e.result.decision === 'BUY').sort((a, b) => (b.result.setup_score ?? 0) - (a.result.setup_score ?? 0));
  const withResult = list.filter((e) => HAS_RESULT.includes(e.result.decision)).length;
  const alertList = alerts.data ?? [], ruleList = rules.data ?? [];
  const unread = alertList.filter((a) => !a.acknowledged_at).length;
  const activeRules = ruleList.filter((r) => r.is_active).length;
  const fresh = m.stocks.filter((s) => s.sessions_behind === 0).length;
  const hour = new Date().getHours();
  const name = firstName(user);
  const greet = hour < 12 ? t('Good morning, {name}', { name }) : hour < 18 ? t('Good afternoon, {name}', { name }) : t('Good evening, {name}', { name });
  const today = new Date().toLocaleDateString(intlLocale(), { weekday: 'long', day: '2-digit', month: 'long', year: 'numeric' });
  const series = { dates: m.index.dates, values: m.index.values };
  const indexLabel = tx(m.index.label);
  const indexDate = m.index.dates[m.index.dates.length - 1] ?? m.as_of;
  const stockOf = (sym: string) => m.stocks.find((s) => s.symbol === sym);
  const watchedStocks = watch.items.map(stockOf).filter((s): s is MarketStock => !!s);
  const articles = news.data?.data.articles ?? [];

  return (
    <>
      <PageHead eyebrow={t('{today} · data as of {date}', { today, date: fdy(m.as_of) })} title={greet}
        lead={profile ? t('Here is where your universe stands after the latest close.') : t('Finish setting up to see recommendations made for you.')}
        actions={<Link className="btn" to="/assistant"><Icon name="asst" />{t('Ask FinMind')}</Link>} />
      {!profile && (
        <section className="card ink" style={{ padding: 28 }}>
          <div className="stack">
            <div className="eyebrow" style={{ color: 'var(--accent-2)' }}>{t('Setup')}</div>
            <h2 className="h1" style={{ fontSize: 24 }}>{t('Finish your interview to unlock FinMind')}</h2>
            <p className="sub">{t('Your answers are saved. It takes about two more minutes.')}</p>
            <div><Link className="btn lg" style={{ background: 'var(--lime)', color: 'var(--on-lime)', borderColor: 'var(--lime)' }} to="/interview">{t('Continue the interview')} <Icon name="arrowR" /></Link></div>
          </div>
        </section>
      )}
      <section className="surface-main glow" data-anim="hero">
        <div className="row between wrap" style={{ alignItems: 'flex-end', gap: 12, marginBottom: 12 }}>
          <div>
            <div className="meta">{t('{label} · close {date}', { label: indexLabel, date: fdy(indexDate) })}</div>
            <div className="row wrap" style={{ gap: 12, alignItems: 'baseline', marginTop: 6 }}>
              <span className="display"><CountUp value={m.index.values[m.index.values.length - 1]} format={f2} /></span><RangeChange series={series} range={range} />
            </div>
          </div>
          <RangeButtons value={range} onChange={setRange} />
        </div>
        <Chart series={series} range={range} label={indexLabel} tall={false} />
        <div className="meta" style={{ marginTop: 10 }}>
          {m.index.is_official
            ? t('Official EGX30 index from EGX · {fresh} of {count} tracked stocks fresh', { fresh, count: m.count })
            : t('Computed from stored end-of-day closes · {fresh} of {count} tickers fresh · Not the official EGX30 index', { fresh, count: m.count })}
        </div>
      </section>
      {watchedStocks.length > 0 && (
        <WatchedStocksSection
          stocks={watchedStocks}
          evals={evals.data}
          openArticle={openArticle}
          onToggleWatch={(sym) => {
            const added = watch.toggle(sym);
            toast(added ? t('{sym} added to your watchlist on this device', { sym }) : t('{sym} removed from your watchlist', { sym }));
          }}
        />
      )}
      {profile && (
        <div className="stats">
          <Link to="/recommendations"><div className="lbl">{t('Buy setups today')}</div><div className="big"><CountUp value={buys.length} /><small>{t('of {n}', { n: list.length })}</small></div><div className="meta" style={{ marginTop: 6 }}>{t('{with} with a result · {without} blocked or without data', { with: withResult, without: list.length - withResult })}</div></Link>
          <Link to="/alerts"><div className="lbl">{t('Unread alerts')}</div><div className="big"><CountUp value={unread} /><small>{t('of {n}', { n: alertList.length })}</small></div><div className="meta" style={{ marginTop: 6 }}>{tn(activeRules, '{n} active rule', '{n} active rules')}</div></Link>
          <Link to="/profile"><div className="lbl">{t('Your profile')}</div><div className="big">{RISK[profile.risk_profile]}</div><div className="meta" style={{ marginTop: 6 }}>{t('Version {v} · confirmed {date}', { v: profile.profile_version, date: fdy(profile.confirmed_at) })}</div></Link>
        </div>
      )}
      <section className="section">
        <div className="section-head">
          <div><h2 className="h2">{t('Top for you')}</h2><p className="lead">{t('Buy setups that pass every gate for profile v{v}, ranked by setup score.', { v: profile?.profile_version ?? 1 })}</p></div>
          <Link className="btn ghost" to="/recommendations">{t('All recommendations')} <Icon name="arrowR" /></Link>
        </div>
        {!profile ? <div className="card"><Empty icon="lock" title={t('Locked until you confirm your profile')} text={t('Recommendations depend on your risk band and exclusions.')} /></div>
          : evals.error ? <ErrorBox error={evals.error} onRetry={() => void evals.refetch()} />
          : evals.isPending ? <div className="grid g3"><div className="skel" style={{ height: 220 }} /><div className="skel" style={{ height: 220 }} /><div className="skel" style={{ height: 220 }} /></div>
          : (
            <div className="grid g3">
              {buys.slice(0, 3).map((e, i) => <RecCard key={e.recommendation_id} ev={e} stock={stockOf(symbolOf(e.result.ticker))} top={i === 0} />)}
              {buys.length < 3 && (
                <Link className="card lift" to="/recommendations/evaluate" style={{ textDecoration: 'none', display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 12, borderStyle: 'dashed', background: 'transparent', boxShadow: 'none', backdropFilter: 'none' }}>
                  <span className="meta">{tn(buys.length, '{n} buy setup for your profile', '{n} buy setups for your profile')}</span>
                  <b className="h2">{t('Check any other stock')}</b>
                  <span className="sub">{t('Run the same gates on a ticker you’re watching and see exactly where it stops.')}</span>
                  <span className="link">{t('Evaluate a stock')} {fwd()}</span>
                </Link>
              )}
            </div>
          )}
      </section>
      <section className="section"><div className="grid g2">
        <div className="plain">
          <div className="cardhead"><div><h2 className="h2">{t('Latest alerts')}</h2><p className="meta">{t('From your monitoring rules')}</p></div><Link className="link" to="/alerts">{t('Open inbox')} {fwd()}</Link></div>
          <div className="list">
            {!profile ? <p className="sub">{t('Alerts start after you confirm your profile and create a rule.')}</p>
              : alertList.length ? alertList.slice(0, 3).map((a) => (
                <div key={a.id} className="li clickrow" onClick={() => openAlert(a)}>
                  <div>
                    <div className="row" style={{ gap: 10 }}><span className="ticker">{symbolOf(a.ticker)}</span>{!a.acknowledged_at && <span className="pill warn">{t('New')}</span>}</div>
                    <b style={{ display: 'block', marginTop: 6 }}>{alertReason(a.reason)}</b><div className="meta">{fdt(a.created_at)}</div>
                  </div><Icon name="arrowR" />
                </div>
              )) : <p className="sub">{t('No alerts yet.')} <Link className="link" to="/alerts/rules">{t('Create a rule')}</Link> {t('to get one when a condition is met.')}</p>}
          </div>
        </div>
        <div className="plain">
          <div className="cardhead"><div><h2 className="h2">{t('Latest news')}</h2><p className="meta">{t('Linked to EGX30 companies, last 7 days')}</p></div><Link className="link" to="/news">{t('All news')} {fwd()}</Link></div>
          <div className="list">
            {news.error ? <p className="sub">{t('News isn’t available right now.')}</p>
              : news.isPending ? <div className="skel" style={{ height: 120 }} />
              : articles.length ? articles.slice(0, 3).map((n) => (
                <div key={n.article_id} className="li clickrow" onClick={() => openArticle(n)}>
                  <div>
                    <div className="row" style={{ gap: 10 }}><NewsDirection direction={n.direction} analysisStatus={n.analysis_status} />{n.ticker_links.slice(0, 2).map((tk) => <span key={tk} className="ticker">{symbolOf(tk)}</span>)}</div>
                    <b style={{ display: 'block', marginTop: 8 }}>{n.title}</b><div className="meta">{n.source_name} · {fdt(n.published_at)}</div>
                  </div><Icon name="arrowR" />
                </div>
              )) : <p className="sub">{t('No linked articles in the last 7 days.')}</p>}
          </div>
        </div>
      </div></section>
    </>
  );
}

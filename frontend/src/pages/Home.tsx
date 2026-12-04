import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '../api/endpoints';
import { useAlerts, useEvaluations, useMarket, useRules } from '../api/hooks';
import { Chart, RangeButtons, RangeChange, useChartRange } from '../components/Chart';
import { usePageMeta } from '../components/Layout';
import { CountUp, Empty, ErrorBox, Icon, PageHead, PageSkeleton } from '../components/ui';
import { HAS_RESULT, RISK } from '../lib/domain';
import { f2, fdt, fdy, symbolOf } from '../lib/format';
import { firstName, useSession } from '../lib/session';
import { NewsDirection, useArticleDrawer } from './news/articles';
import { RecCard } from './recs/RecCard';
import { useAlertDrawer } from './alerts/AlertDetail';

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
  const greet = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const today = new Date().toLocaleDateString('en-GB', { weekday: 'long', day: '2-digit', month: 'long', year: 'numeric' });
  const series = { dates: m.index.dates, values: m.index.values };
  const stockOf = (sym: string) => m.stocks.find((s) => s.symbol === sym);
  const articles = news.data?.data.articles ?? [];

  return (
    <>
      <PageHead eyebrow={`${today} · data as of ${fdy(m.as_of)}`} title={`${greet}, ${firstName(user)}`}
        lead={profile ? 'Here is where your universe stands after the latest close.' : 'Finish setting up to see recommendations made for you.'}
        actions={<Link className="btn" to="/assistant"><Icon name="asst" />Ask FinMind</Link>} />
      {!profile && (
        <section className="card ink" style={{ padding: 40 }}>
          <div className="stack">
            <div className="eyebrow" style={{ color: 'var(--accent-2)' }}>Setup</div>
            <h2 className="h1" style={{ fontSize: 32 }}>Finish your interview to unlock FinMind</h2>
            <p className="sub">Your answers are saved. It takes about two more minutes.</p>
            <div><Link className="btn lg" style={{ background: 'var(--lime)', color: 'var(--on-lime)', borderColor: 'var(--lime)' }} to="/interview">Continue the interview <Icon name="arrowR" /></Link></div>
          </div>
        </section>
      )}
      <section className="surface-main glow" data-anim="hero">
        <div className="row between wrap" style={{ alignItems: 'flex-end', gap: 20, marginBottom: 20 }}>
          <div>
            <div className="meta">{m.index.label} · close {fdy(m.as_of)}</div>
            <div className="row wrap" style={{ gap: 16, alignItems: 'baseline', marginTop: 10 }}>
              <span className="display"><CountUp value={m.index.values[m.index.values.length - 1]} format={f2} /></span><RangeChange series={series} range={range} />
            </div>
          </div>
          <RangeButtons value={range} onChange={setRange} />
        </div>
        <Chart series={series} range={range} label={m.index.label} />
        <div className="meta" style={{ marginTop: 12 }}>Computed from stored end-of-day closes · {fresh} of {m.count} tickers fresh · Not the official EGX30 index</div>
      </section>
      {profile && (
        <div className="stats">
          <Link to="/recommendations"><div className="lbl">Buy setups today</div><div className="big"><CountUp value={buys.length} /><small>of {list.length}</small></div><div className="meta" style={{ marginTop: 6 }}>{withResult} with a result · {list.length - withResult} blocked or without data</div></Link>
          <Link to="/alerts"><div className="lbl">Unread alerts</div><div className="big"><CountUp value={unread} /><small>of {alertList.length}</small></div><div className="meta" style={{ marginTop: 6 }}>{activeRules} active rule{activeRules === 1 ? '' : 's'}</div></Link>
          <Link to="/profile"><div className="lbl">Your profile</div><div className="big">{RISK[profile.risk_profile]}</div><div className="meta" style={{ marginTop: 6 }}>Version {profile.profile_version} · confirmed {fdy(profile.confirmed_at)}</div></Link>
        </div>
      )}
      <section className="section">
        <div className="section-head">
          <div><h2 className="h2">Top for you</h2><p className="lead">Buy setups that pass every gate for profile v{profile?.profile_version ?? 1}, ranked by setup score.</p></div>
          <Link className="btn ghost" to="/recommendations">All recommendations <Icon name="arrowR" /></Link>
        </div>
        {!profile ? <div className="card"><Empty icon="lock" title="Locked until you confirm your profile" text="Recommendations depend on your risk band and exclusions." /></div>
          : evals.error ? <ErrorBox error={evals.error} onRetry={() => void evals.refetch()} />
          : evals.isPending ? <div className="grid g3"><div className="skel" style={{ height: 220 }} /><div className="skel" style={{ height: 220 }} /><div className="skel" style={{ height: 220 }} /></div>
          : (
            <div className="grid g3">
              {buys.slice(0, 3).map((e, i) => <RecCard key={e.recommendation_id} ev={e} stock={stockOf(symbolOf(e.result.ticker))} top={i === 0} />)}
              {buys.length < 3 && (
                <Link className="card lift" to="/recommendations/evaluate" style={{ textDecoration: 'none', display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 12, borderStyle: 'dashed', background: 'transparent', boxShadow: 'none', backdropFilter: 'none' }}>
                  <span className="meta">{buys.length} buy setup{buys.length === 1 ? '' : 's'} for your profile</span>
                  <b className="h2">Check any other stock</b>
                  <span className="sub">Run the same gates on a ticker you’re watching and see exactly where it stops.</span>
                  <span className="link">Evaluate a stock →</span>
                </Link>
              )}
            </div>
          )}
      </section>
      <section className="section"><div className="grid g2">
        <div className="plain">
          <div className="cardhead"><div><h2 className="h2">Latest alerts</h2><p className="meta">From your monitoring rules</p></div><Link className="link" to="/alerts">Open inbox →</Link></div>
          <div className="list">
            {!profile ? <p className="sub">Alerts start after you confirm your profile and create a rule.</p>
              : alertList.length ? alertList.slice(0, 3).map((a) => (
                <div key={a.id} className="li clickrow" onClick={() => openAlert(a)}>
                  <div>
                    <div className="row" style={{ gap: 10 }}><span className="ticker">{symbolOf(a.ticker)}</span>{!a.acknowledged_at && <span className="pill warn">New</span>}</div>
                    <b style={{ display: 'block', marginTop: 6 }}>{a.reason}</b><div className="meta">{fdt(a.created_at)}</div>
                  </div><Icon name="arrowR" />
                </div>
              )) : <p className="sub">No alerts yet. <Link className="link" to="/alerts/rules">Create a rule</Link> to get one when a condition is met.</p>}
          </div>
        </div>
        <div className="plain">
          <div className="cardhead"><div><h2 className="h2">Latest news</h2><p className="meta">Linked to EGX30 companies, last 7 days</p></div><Link className="link" to="/news">All news →</Link></div>
          <div className="list">
            {news.error ? <p className="sub">News isn’t available right now.</p>
              : news.isPending ? <div className="skel" style={{ height: 120 }} />
              : articles.length ? articles.slice(0, 3).map((n) => (
                <div key={n.article_id} className="li clickrow" onClick={() => openArticle(n)}>
                  <div>
                    <div className="row" style={{ gap: 10 }}><NewsDirection direction={n.direction} />{n.ticker_links.slice(0, 2).map((t) => <span key={t} className="ticker">{symbolOf(t)}</span>)}</div>
                    <b style={{ display: 'block', marginTop: 8 }}>{n.title}</b><div className="meta">{n.source_name} · {fdt(n.published_at)}</div>
                  </div><Icon name="arrowR" />
                </div>
              )) : <p className="sub">No linked articles in the last 7 days.</p>}
          </div>
        </div>
      </div></section>
    </>
  );
}

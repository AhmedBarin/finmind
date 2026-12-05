import { useMutation, useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { useParams } from 'react-router-dom';
import { api } from '../api/endpoints';
import { useMarket } from '../api/hooks';
import { usePageMeta } from '../components/Layout';
import { Empty, ErrorBox, Icon, Notice, PageHead, PageSkeleton, Skeleton, Tabs } from '../components/ui';
import { enumText } from '../lib/domain';
import { t, tn } from '../lib/i18n';
import { NewsRow } from './news/articles';

export function News() {
  const { tab } = useParams();
  usePageMeta(['News', tab === 'search' ? 'Search' : 'Feed']);
  const market = useMarket();
  if (market.isPending) return <PageSkeleton />;
  if (market.error) return <ErrorBox error={market.error} />;
  const symbols = market.data.stocks.map((s) => s.symbol);
  return (
    <>
      <PageHead eyebrow={t('Company-linked EGX news')} title={t('News')} lead={t('Articles linked to EGX30 companies, each labelled with an evidence-backed direction when it has been analysed. Direction is never a buy or sell signal.')} />
      <Tabs items={[{ to: '/news', label: t('Feed') }, { to: '/news/search', label: t('Search') }]} />
      {tab === 'search' ? <Search symbols={symbols} /> : <Feed symbols={symbols} />}
    </>
  );
}
function Feed({ symbols }: { symbols: string[] }) {
  const feed = useQuery({ queryKey: ['news', 'recent', symbols], queryFn: () => api.news.recent(symbols, 24 * 7) });
  const [filter, setFilter] = useState('all');
  if (feed.isPending) return <Skeleton height={320} />;
  if (feed.error) return <ErrorBox error={feed.error} onRetry={() => void feed.refetch()} />;
  const res = feed.data, arts = res.data.articles;
  const shown = arts.filter((n) => filter === 'all' || (n.direction ?? 'unknown') === filter);
  return (
    <>
      <section className="card">
        <div className="row between wrap" style={{ gap: 16, marginBottom: 8 }}>
          <div className="seg" role="group" aria-label={t('Filter by direction')}>
            {([['all', t('All')], ['positive', t('Positive')], ['negative', t('Negative')], ['neutral', t('Neutral')], ['unknown', t('Unknown')]] as const).map(([k, l]) => <button key={k} aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
          </div>
          <div className="row" style={{ gap: 10 }}><span className="meta">{t('Last 7 days')} · {enumText(res.data.coverage_status)}{res.status !== 'ok' && ` · ${enumText(res.status)}`}</span>
            <button className="btn sm" onClick={() => void feed.refetch()} disabled={feed.isFetching}><Icon name="refresh" />{t('Refresh')}</button></div>
        </div>
        {res.warnings.length > 0 && <Notice tone="warn">{res.warnings.join(' ')}</Notice>}
        <div className="list">
          {shown.length ? shown.map((n) => <NewsRow key={n.article_id} n={n} />)
            : <Empty icon="news" title={arts.length ? t('No articles with this direction') : t('No linked articles in the last 7 days')} text={arts.length ? t('Try another filter.') : t('News appears here after the ingestion job links articles to EGX30 companies.')} />}
        </div>
      </section>
    </>
  );
}
function Search({ symbols }: { symbols: string[] }) {
  const [q, setQ] = useState('');
  const [ticker, setTicker] = useState('');
  const [days, setDays] = useState('30');
  const search = useMutation({
    mutationFn: () => {
      const end = new Date(), start = new Date(end.getTime() - Number(days) * 86_400_000);
      return api.news.search({ query: q.trim(), tickers: ticker ? [ticker] : [], start_at: start.toISOString(), end_at: end.toISOString(), limit: 20 });
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); if (q.trim()) search.mutate(); };
  const res = search.data;
  return (
    <>
      <section className="card solid">
        <form className="grid" style={{ gridTemplateColumns: 'minmax(0,2fr) minmax(0,1fr) minmax(0,1fr) auto', gap: 16, alignItems: 'end' }} onSubmit={submit}>
          <div className="field"><label htmlFor="ns-q">{t('Keywords')}</label><input className="input" id="ns-q" required placeholder={t('For example profit, dividend, contract')} value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <div className="field"><label htmlFor="ns-t">{t('Company')}</label><select className="select" id="ns-t" value={ticker} onChange={(e) => setTicker(e.target.value)}><option value="">{t('Any company')}</option>{symbols.map((s) => <option key={s}>{s}</option>)}</select></div>
          <div className="field"><label htmlFor="ns-p">{t('Period')}</label><select className="select" id="ns-p" value={days} onChange={(e) => setDays(e.target.value)}><option value="7">{t('Last 7 days')}</option><option value="30">{t('Last 30 days')}</option><option value="90">{t('Last 90 days')}</option></select></div>
          <button className="btn primary lg" disabled={search.isPending}>{t('Search')}</button>
        </form>
      </section>
      <section className="card">
        {search.isPending ? <Skeleton height={160} />
          : search.error ? <ErrorBox error={search.error} />
          : !res ? <Empty icon="search" title={t('Search permitted news sources')} text={t('Results keep their source, publication date, article ID and company link.')} />
          : res.status === 'unavailable' ? <Notice tone="warn"><b>{t('Unavailable.')}</b> {res.errors.join(' ') || t('This period or source can’t be searched yet.')} {t('This is different from “no results”.')}</Notice>
          : res.data.articles.length ? <><div className="meta" style={{ marginBottom: 8 }}>{tn(res.data.articles.length, '{n} result', '{n} results')}</div><div className="list">{res.data.articles.map((n) => <NewsRow key={n.article_id} n={n} />)}</div></>
          : <Empty icon="news" title={t('No articles found')} text={t('Nothing in permitted sources matches. Missing news is reported as missing, never guessed.')} />}
      </section>
    </>
  );
}


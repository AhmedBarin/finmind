import { useMutation, useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useParams } from 'react-router-dom';
import { ApiError } from '../api/client';
import { api } from '../api/endpoints';
import { useMarket } from '../api/hooks';
import type { NewsAgentResponse } from '../api/types';
import { usePageMeta } from '../components/Layout';
import { Empty, ErrorBox, Icon, Notice, PageHead, PageSkeleton, Skeleton, Tabs, Typing } from '../components/ui';
import { isArabic, sentence } from '../lib/format';
import { NewsRow } from './news/articles';

export function News() {
  const { tab } = useParams();
  usePageMeta(['News', tab === 'search' ? 'Search' : tab === 'ask' ? 'Ask News' : 'Feed']);
  const market = useMarket();
  if (market.isPending) return <PageSkeleton />;
  if (market.error) return <ErrorBox error={market.error} />;
  const symbols = market.data.stocks.map((s) => s.symbol);
  return (
    <>
      <PageHead eyebrow="Company-linked EGX news" title="News" lead="Articles linked to EGX30 companies, each labelled with an evidence-backed direction when it has been analysed. Direction is never a buy or sell signal." />
      <Tabs items={[{ to: '/news', label: 'Feed' }, { to: '/news/search', label: 'Search' }, { to: '/news/ask', label: 'Ask News' }]} />
      {tab === 'search' ? <Search symbols={symbols} /> : tab === 'ask' ? <AskNews /> : <Feed symbols={symbols} />}
    </>
  );
}

function Feed({ symbols }: { symbols: string[] }) {
  const first20 = symbols.slice(0, 20); // the news tool accepts 20 tickers per call
  const feed = useQuery({ queryKey: ['news', 'recent', first20], queryFn: () => api.news.recent(first20, 24 * 7) });
  const [filter, setFilter] = useState('all');
  if (feed.isPending) return <Skeleton height={320} />;
  if (feed.error) return <ErrorBox error={feed.error} onRetry={() => void feed.refetch()} />;
  const res = feed.data, arts = res.data.articles;
  const shown = arts.filter((n) => filter === 'all' || (n.direction ?? 'unknown') === filter);
  return (
    <>
      <section className="card">
        <div className="row between wrap" style={{ gap: 16, marginBottom: 8 }}>
          <div className="seg" role="group" aria-label="Filter by direction">
            {[['all', 'All'], ['positive', 'Positive'], ['negative', 'Negative'], ['neutral', 'Neutral'], ['unknown', 'Unknown']].map(([k, l]) => <button key={k} aria-pressed={filter === k} onClick={() => setFilter(k!)}>{l}</button>)}
          </div>
          <div className="row" style={{ gap: 10 }}><span className="meta">Last 7 days · {sentence(res.data.coverage_status)}{res.status !== 'ok' && ` · ${res.status}`}</span>
            <button className="btn sm" onClick={() => void feed.refetch()} disabled={feed.isFetching}><Icon name="refresh" />Refresh</button></div>
        </div>
        {res.warnings.length > 0 && <Notice tone="warn">{res.warnings.join(' ')}</Notice>}
        <div className="list">
          {shown.length ? shown.map((n) => <NewsRow key={n.article_id} n={n} />)
            : <Empty icon="news" title={arts.length ? 'No articles with this direction' : 'No linked articles in the last 7 days'} text={arts.length ? 'Try another filter.' : 'News appears here after the ingestion job links articles to EGX30 companies.'} />}
        </div>
      </section>
      {symbols.length > 20 && <p className="meta" style={{ marginTop: 8 }}>Showing the first 20 tickers of the universe. Use Search for the rest.</p>}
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
          <div className="field"><label htmlFor="ns-q">Keywords</label><input className="input" id="ns-q" required placeholder="For example profit, dividend, contract" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <div className="field"><label htmlFor="ns-t">Company</label><select className="select" id="ns-t" value={ticker} onChange={(e) => setTicker(e.target.value)}><option value="">Any company</option>{symbols.map((s) => <option key={s}>{s}</option>)}</select></div>
          <div className="field"><label htmlFor="ns-p">Period</label><select className="select" id="ns-p" value={days} onChange={(e) => setDays(e.target.value)}><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option></select></div>
          <button className="btn primary lg" disabled={search.isPending}>Search</button>
        </form>
      </section>
      <section className="card">
        {search.isPending ? <Skeleton height={160} />
          : search.error ? <ErrorBox error={search.error} />
          : !res ? <Empty icon="search" title="Search permitted news sources" text="Results keep their source, publication date, article ID and company link." />
          : res.status === 'unavailable' ? <Notice tone="warn"><b>Unavailable.</b> {res.errors.join(' ') || 'This period or source can’t be searched yet.'} This is different from “no results”.</Notice>
          : res.data.articles.length ? <><div className="meta" style={{ marginBottom: 8 }}>{res.data.articles.length} result{res.data.articles.length > 1 ? 's' : ''}</div><div className="list">{res.data.articles.map((n) => <NewsRow key={n.article_id} n={n} />)}</div></>
          : <Empty icon="news" title="No articles found" text="Nothing in permitted sources matches. Missing news is reported as missing, never guessed." />}
      </section>
    </>
  );
}

const STATUS: Record<string, string> = { ok: 'pos', partial: 'warn', not_found: '', unavailable: 'neg', failed: 'neg' };
function AskNews() {
  const [log, setLog] = useState<{ q: string; a?: NewsAgentResponse; err?: unknown }[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [log, busy]);
  const ask = async (q: string) => {
    setBusy(true);
    setLog((l) => [...l, { q }]);
    try { const a = await api.news.ask(q, isArabic(q) ? 'ar' : 'en'); setLog((l) => [...l.slice(0, -1), { q, a }]); }
    catch (err) { setLog((l) => [...l.slice(0, -1), { q, err }]); } finally { setBusy(false); }
  };
  return (
    <div className="grid g-side" style={{ alignItems: 'start' }}>
      <section className="card solid" style={{ display: 'flex', flexDirection: 'column', gap: 16, minHeight: 520 }}>
        <div><h2 className="h2">Ask the News agent</h2><p className="meta">Answers come only from permitted, linked articles, with citations.</p></div>
        <div className="chat" ref={box} style={{ flex: 1 }}>
          <div className="msg">Ask about any EGX company. I’ll answer from linked articles and cite each one.</div>
          {log.map((m, i) => (
            <div key={i} style={{ display: 'contents' }}>
              <div className="msg me">{m.q}</div>
              {m.a && (
                <div className={`msg${isArabic(m.a.answer) ? ' ar' : ''}`}>
                  <span className={`pill ${STATUS[m.a.status] ?? ''}`} style={{ marginBottom: 8 }}>{sentence(m.a.status)}</span>
                  <div>{m.a.answer}</div>
                  {m.a.citations.length > 0 && <div className="cites">{m.a.citations.map((c, k) => <span key={k}>{String(c.title ?? c.source_name ?? c.article_id ?? 'Source')}</span>)}</div>}
                  {m.a.limitations.length > 0 && <span className="disc">{m.a.limitations.join(' ')}</span>}
                </div>
              )}
              {m.err !== undefined && <div className="msg"><span className="pill neg" style={{ marginBottom: 8 }}>Unavailable</span><div>{m.err instanceof ApiError && m.err.status === 503 ? 'The News agent needs a Groq model (NEWS_ANALYSIS_MODEL, GROQ_API_KEY) on the server.' : m.err instanceof Error ? m.err.message : 'Failed'}</div></div>}
            </div>
          ))}
          {busy && <Typing />}
        </div>
        <div className="chips">{['ما آخر أخبار البنك التجاري الدولي؟', 'Any negative news on SWDY?', 'What happened with Juhayna?'].map((q) => <button key={q} className="chip" disabled={busy} onClick={() => void ask(q)}>{q}</button>)}</div>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); if (text.trim()) { void ask(text.trim()); setText(''); } }}>
          <input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about company news" aria-label="Question" maxLength={4000} /><button className="btn primary" disabled={busy}>Ask</button>
        </form>
      </section>
      <aside className="stack">
        <Notice>The News agent reports what articles say and how confident it is. It never returns a buy or sell decision.</Notice>
        <div className="card tight"><div className="eyebrow">Statuses you may see</div><div className="list" style={{ marginTop: 12 }}>
          {[['pos', 'OK', 'Articles found'], ['warn', 'Partial', 'Some sources didn’t respond'], ['', 'Not found', 'No permitted article exists'], ['neg', 'Unavailable', 'The agent or its model isn’t configured']].map(([c, l, m]) => <div key={l} className="li" style={{ padding: '12px 0' }}><span className={`pill ${c}`}>{l}</span><span className="meta">{m}</span></div>)}
        </div></div>
      </aside>
    </div>
  );
}

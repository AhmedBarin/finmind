/** News article row, direction pill and the article detail drawer. */
import { Link } from 'react-router-dom';
import type { NewsArticle } from '../../api/types';
import { useOverlays } from '../../components/overlays';
import { Icon, Meter, Notice } from '../../components/ui';
import { f0, fdt, sentence, symbolOf } from '../../lib/format';

const DIR: Record<string, [string, string, string]> = {
  positive: ['Positive', 'pos', '▲'], negative: ['Negative', 'neg', '▼'], neutral: ['Neutral', 'warn', '●'], unknown: ['Unknown', '', '?'],
};
export function NewsDirection({ direction, large }: { direction?: string | null; large?: boolean }) {
  const [label, tone, glyph] = DIR[direction ?? 'unknown'] ?? DIR.unknown!;
  return <span className={`pill ${tone}${large ? ' lg' : ''}`}>{glyph} {label}</span>;
}

/** The API reports the latest analysis' review status, or ``not_analyzed``. */
const ANALYSIS_LABEL: Record<string, string> = {
  not_analyzed: 'Not analysed yet', not_required: 'Analysed', pending: 'Analysed · awaiting review',
  approved: 'Analysed · reviewed', corrected: 'Analysed · corrected', rejected: 'Analysis rejected',
};
export const analysisLabel = (status: string) => ANALYSIS_LABEL[status] ?? sentence(status);

function ArticleDetail({ n }: { n: NewsArticle }) {
  return (
    <>
      <div className="stack" style={{ gap: 10 }}>
        <div className="row wrap" style={{ gap: 8 }}>
          <NewsDirection direction={n.direction} large />
          {n.ticker_links.map((t) => <Link key={t} className="pill acc lg" style={{ textDecoration: 'none' }} to={`/markets/${symbolOf(t)}`}>{symbolOf(t)}</Link>)}
          <span className="pill">{analysisLabel(n.analysis_status)}</span>
        </div>
        <h3 className="h2" style={{ marginTop: 8 }}>{n.title}</h3>
        <div className="meta">{n.source_name} · {fdt(n.published_at)} · {n.language}</div>
      </div>
      {n.snippet && <p className="sub">{n.snippet}</p>}
      <section>
        <h3 className="h3" style={{ marginBottom: 12 }}>Evidence quoted</h3>
        {n.evidence.length ? (
          <div className="stack" style={{ gap: 12 }}>
            {n.evidence.map((q, i) => {
              const text = (q.text ?? q.quote ?? q.span ?? JSON.stringify(q)) as string;
              return <blockquote key={i} style={{ margin: 0, padding: '4px 0 4px 16px', borderInlineStart: '3px solid var(--accent-2)', color: 'var(--ink-2)', fontSize: 15.5 }}>{text}</blockquote>;
            })}
          </div>
        ) : <p className="sub">No evidence spans stored for this article yet.</p>}
      </section>
      <dl className="kv">
        <div><dt>Event type</dt><dd>{sentence(n.event_type ?? 'Not classified')}</dd></div>
        <div><dt>Source type</dt><dd>{sentence(n.source_type)}</dd></div>
        <div><dt>Company match</dt><dd>{n.ticker_links.map((t, i) => `${symbolOf(t)} · ${n.link_confidence[i] != null ? Math.round(n.link_confidence[i]! * 100) + '%' : '—'}`).join(', ') || '—'}</dd></div>
        <div><dt>Relevance</dt><dd>{n.relevance_score != null ? `${f0(n.relevance_score * 100)}%` : '—'}</dd></div>
        <div><dt>Content rights</dt><dd>{sentence(n.content_rights)}</dd></div>
        <div><dt>Duplicate</dt><dd>{n.duplicate_content ? 'Yes' : 'No'}</dd></div>
      </dl>
      <a className="btn" href={n.source_url} target="_blank" rel="noopener noreferrer">Open the source <Icon name="arrowR" /></a>
      <Notice>Direction describes what the article says about the company. FinMind doesn’t use it alone to recommend buying or selling.</Notice>
    </>
  );
}

export function useArticleDrawer() {
  const { openDrawer } = useOverlays();
  return (n: NewsArticle) => openDrawer('Article', <ArticleDetail n={n} />);
}

export function NewsRow({ n }: { n: NewsArticle }) {
  const open = useArticleDrawer();
  const rel = n.relevance_score != null ? Math.round(n.relevance_score * 100) : null;
  return (
    <article className="news">
      <div style={{ minWidth: 0 }}>
        <div className="row wrap" style={{ gap: 8 }}>
          <NewsDirection direction={n.direction} />
          {n.ticker_links.slice(0, 3).map((t) => <Link key={t} className="pill acc" style={{ textDecoration: 'none' }} to={`/markets/${symbolOf(t)}`}>{symbolOf(t)}</Link>)}
          {n.event_type && <span className="meta">{sentence(n.event_type)}</span>}
        </div>
        <h3>{n.title}</h3>
        <div className="meta">{n.source_name} · {fdt(n.published_at)}{n.analysis_status === 'not_analyzed' && ' · not analysed yet'}</div>
      </div>
      <div className="side-m">
        <div className="row between"><span className="meta">Relevance</span><b className="num">{rel != null ? `${rel}%` : '—'}</b></div>
        <Meter value={rel} />
        <button className="btn sm" onClick={() => open(n)}>Evidence &amp; details</button>
      </div>
    </article>
  );
}

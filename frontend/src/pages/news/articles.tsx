/** News article row, direction pill and the article detail drawer. */
import { Link } from 'react-router-dom';
import type { NewsArticle } from '../../api/types';
import { useOverlays } from '../../components/overlays';
import { Icon, Meter, Notice } from '../../components/ui';
import { enumText } from '../../lib/domain';
import { f0, fdt, sentence, symbolOf } from '../../lib/format';
import { t, tx } from '../../lib/i18n';

const DIR: Record<string, [string, string, string]> = {
  positive: ['Positive', 'pos', '▲'],
  negative: ['Negative', 'neg', '▼'],
  neutral: ['Neutral', 'warn', '●'],
  unknown: ['Unknown', '', '?'],
  not_analyzed: ['Not analysed', '', '○'],
};
export function NewsDirection({
  direction,
  analysisStatus,
  large,
}: {
  direction?: string | null;
  analysisStatus?: string | null;
  large?: boolean;
}) {
  const key = analysisStatus === 'not_analyzed' || !direction ? 'not_analyzed' : direction;
  const [label, tone, glyph] = DIR[key] ?? DIR.unknown!;
  return <span className={`pill ${tone}${large ? ' lg' : ''}`}>{glyph} {tx(label)}</span>;
}

/** The API reports the latest analysis' review status, or ``not_analyzed``. */
const ANALYSIS_LABEL: Record<string, string> = {
  not_analyzed: 'Not analysed yet', not_required: 'Analysed', pending: 'Analysed · awaiting review',
  approved: 'Analysed · reviewed', corrected: 'Analysed · corrected', rejected: 'Analysis rejected',
};
export const analysisLabel = (status: string) => tx(ANALYSIS_LABEL[status] ?? sentence(status));

function ArticleDetail({ n }: { n: NewsArticle }) {
  return (
    <>
      <div className="stack" style={{ gap: 10 }}>
        <div className="row wrap" style={{ gap: 8 }}>
          <NewsDirection direction={n.direction} analysisStatus={n.analysis_status} large />
          {n.ticker_links.map((tk) => <Link key={tk} className="pill acc lg" style={{ textDecoration: 'none' }} to={`/markets/${symbolOf(tk)}`}>{symbolOf(tk)}</Link>)}
          <span className="pill">{analysisLabel(n.analysis_status)}</span>
        </div>
        <h3 className="h2" style={{ marginTop: 8 }} dir="auto">{n.title}</h3>
        <div className="meta">{n.source_name} · {fdt(n.published_at)} · {n.language === 'ar' ? t('Arabic') : n.language === 'en' ? t('English') : n.language}</div>
      </div>
      {n.snippet && <p className="sub" dir="auto" style={{ whiteSpace: 'pre-line' }}>{n.snippet}</p>}
      <section>
        <h3 className="h3" style={{ marginBottom: 12 }}>{t('Evidence quoted')}</h3>
        {n.evidence.length ? (
          <div className="stack" style={{ gap: 12 }}>
            {n.evidence.map((q, i) => {
              const text = (q.text ?? q.quote ?? q.span ?? JSON.stringify(q)) as string;
              return <blockquote key={i} dir="auto" style={{ margin: 0, paddingBlock: 4, paddingInlineStart: 16, borderInlineStart: '3px solid var(--accent-2)', color: 'var(--ink-2)', fontSize: 15.5 }}>{text}</blockquote>;
            })}
          </div>
        ) : <p className="sub">{t('No evidence spans stored for this article yet.')}</p>}
      </section>
      <dl className="kv">
        <div><dt>{t('Event type')}</dt><dd>{n.event_type ? enumText(n.event_type) : t('Not classified')}</dd></div>
        <div><dt>{t('Source type')}</dt><dd>{enumText(n.source_type)}</dd></div>
        <div><dt>{t('Company match')}</dt><dd>{n.ticker_links.map((tk, i) => `${symbolOf(tk)} · ${n.link_confidence[i] != null ? Math.round(n.link_confidence[i]! * 100) + '%' : '—'}`).join(', ') || '—'}</dd></div>
        <div><dt>{t('Relevance')}</dt><dd>{n.relevance_score != null ? `${f0(n.relevance_score * 100)}%` : '—'}</dd></div>
        <div><dt>{t('Content rights')}</dt><dd>{enumText(n.content_rights)}</dd></div>
        <div><dt>{t('Duplicate')}</dt><dd>{n.duplicate_content ? t('Yes') : t('No')}</dd></div>
      </dl>
      <a className="btn" href={n.source_url} target="_blank" rel="noopener noreferrer">{t('Open the source')} <Icon name="arrowR" /></a>
      <Notice>{t('Direction describes what the article says about the company. FinMind doesn’t use it alone to recommend buying or selling.')}</Notice>
    </>
  );
}

export function useArticleDrawer() {
  const { openDrawer } = useOverlays();
  return (n: NewsArticle) => openDrawer(t('Article'), <ArticleDetail n={n} />);
}

export function NewsRow({ n }: { n: NewsArticle }) {
  const open = useArticleDrawer();
  const rel = n.relevance_score != null ? Math.round(n.relevance_score * 100) : null;
  return (
    <article className="news">
      <div style={{ minWidth: 0 }}>
        <div className="row wrap" style={{ gap: 8 }}>
          <NewsDirection direction={n.direction} analysisStatus={n.analysis_status} />
          {n.ticker_links.slice(0, 3).map((tk) => <Link key={tk} className="pill acc" style={{ textDecoration: 'none' }} to={`/markets/${symbolOf(tk)}`}>{symbolOf(tk)}</Link>)}
          {n.event_type && <span className="meta">{enumText(n.event_type)}</span>}
        </div>
        <h3 dir="auto">{n.title}</h3>
        <div className="meta">{n.source_name} · {fdt(n.published_at)}{n.analysis_status === 'not_analyzed' && ` · ${t('not analysed yet')}`}</div>
      </div>
      <div className="side-m">
        <div className="row between"><span className="meta">{t('Relevance')}</span><b className="num">{rel != null ? `${rel}%` : '—'}</b></div>
        <Meter value={rel} />
        <button className="btn sm" onClick={() => open(n)}>{t('Evidence & details')}</button>
      </div>
    </article>
  );
}

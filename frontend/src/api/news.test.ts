import { analysisLabel } from '../pages/news/articles';
import { api, mergeNewsResponses } from './endpoints';
import type { NewsArticle, NewsToolResponse } from './types';

const article = (id: string, published_at: string, analysis_status = 'not_analyzed'): NewsArticle => ({
  article_id: id, title: id, published_at, source_name: 'S', source_type: 'news_provider', source_url: 'https://x.test',
  language: 'en', content_rights: 'full_text', snippet: null, relevance_score: null, ticker_links: [], link_confidence: [],
  direction: null, event_type: null, analysis_status, evidence: [], duplicate_content: false,
});

const response = (articles: NewsArticle[], status: NewsToolResponse['status'] = 'ok'): NewsToolResponse => ({
  status, data: { articles, coverage_status: articles.length ? 'available' : 'no_relevant_news', freshness_seconds: null },
  warnings: [], errors: [], trace_id: '00000000-0000-4000-a000-000000000001', generated_at: '2026-12-04T00:00:00Z',
});

describe('news feed', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('asks for every EGX30 ticker in chunks of 20, not only the first 20', async () => {
    const bodies: { tickers: string[] }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body)) as { tickers: string[] };
      bodies.push(body);
      const id = body.tickers[0]!;
      return new Response(JSON.stringify(response([article(id, `2026-12-0${bodies.length}T10:00:00Z`)])), { status: 200 });
    }));
    const tickers = Array.from({ length: 30 }, (_, i) => `T${i}`);
    const res = await api.news.recent(tickers, 168);
    expect(bodies.map((b) => b.tickers.length)).toEqual([20, 10]);
    expect(bodies.flatMap((b) => b.tickers)).toEqual(tickers);
    expect(res.data.articles.map((a) => a.article_id)).toEqual(['T20', 'T0']);
  });

  it('merges chunks: unique articles, newest first, limit and worst status', () => {
    const merged = mergeNewsResponses([
      response([article('a', '2026-12-01T00:00:00Z'), article('b', '2026-12-03T00:00:00Z')]),
      response([article('b', '2026-12-03T00:00:00Z'), article('c', '2026-12-02T00:00:00Z')], 'partial'),
    ], 2);
    expect(merged.data.articles.map((a) => a.article_id)).toEqual(['b', 'c']);
    expect(merged.status).toBe('partial');
  });

  it('labels analysed articles by review status instead of always “not analysed”', () => {
    expect(analysisLabel('not_required')).toBe('Analysed');
    expect(analysisLabel('pending')).toBe('Analysed · awaiting review');
    expect(analysisLabel('not_analyzed')).toBe('Not analysed yet');
  });
});

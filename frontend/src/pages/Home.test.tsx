import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { auth } from '../api/client';
import { OverlayProvider } from '../components/overlays';
import { SessionProvider } from '../lib/session';
import { watchlist } from '../lib/storage';
import { Home } from './Home';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

describe('Home watched stocks section', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    auth.set('test-jwt', true);
    watchlist('u1').toggle('COMI');
    if (typeof window.ResizeObserver === 'undefined') {
      vi.stubGlobal(
        'ResizeObserver',
        class {
          observe() {}
          unobserve() {}
          disconnect() {}
        },
      );
    }
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith('/api/v1/auth/me')) {
          return json({ id: 'u1', email: 'u1@finmind.com', full_name: 'Yousef Samir', role: 'user' });
        }
        if (url.endsWith('/api/v1/investor/profile/active')) {
          return json({ detail: 'Not found' }, 404);
        }
        if (url.endsWith('/api/v1/market/overview')) {
          return json({
            as_of: '2026-12-07',
            count: 1,
            market_status: { status: 'Closed', is_open: false, status_date: '2026-12-07' },
            index: {
              label: 'EGX30 index',
              dates: ['2026-12-06', '2026-12-07'],
              values: [158.0, 161.78],
            },
            stocks: [
              {
                ticker: 'COMI.CA',
                symbol: 'COMI',
                name_en: 'Commercial International Bank',
                name_ar: 'البنك التجاري الدولي',
                sector: 'Financials',
                last_close: 95.4,
                change_pct: 1.8,
                last_price_date: '2026-12-07',
                sessions_behind: 0,
                closes: [93.7, 95.4],
              },
            ],
          });
        }
        if (url.includes('/api/v1/technical/COMI.CA/prices')) {
          return json({
            ticker: 'COMI.CA',
            prices: [
              { date: '2026-12-06', raw_close: 93.7, adj_close: 93.7 },
              { date: '2026-12-07', raw_close: 95.4, adj_close: 95.4 },
            ],
          });
        }
        if (url.endsWith('/api/v1/technical/COMI.CA/snapshots/latest')) {
          return json({
            date: '2026-12-07',
            rsi: 62.4,
            sma_20: 92.1,
            sma_50: 88.5,
            regime: 'uptrend',
            indicators: { adx14: 28.5 },
            data_quality_status: 'valid',
            quality_flags: [],
          });
        }
        if (url.endsWith('/news/companies/COMI/news')) {
          return json({
            status: 'ok',
            data: {
              articles: [
                {
                  article_id: 'art-1',
                  title: 'CIB announces quarterly earnings growth',
                  source_name: 'Enterprise',
                  source_url: 'https://example.com/art-1',
                  published_at: '2026-12-07T10:00:00Z',
                  direction: 'positive',
                  ticker_links: ['COMI.CA'],
                  link_confidence: [0.95],
                  relevance_score: 0.9,
                  evidence: [],
                  analysis_status: 'approved',
                  content_rights: 'snippet',
                  duplicate_content: false,
                  source_type: 'news',
                  language: 'en',
                },
              ],
            },
            warnings: [],
            errors: [],
          });
        }
        if (url.endsWith('/news/recent')) {
          return json({ status: 'ok', data: { articles: [] }, warnings: [], errors: [] });
        }
        return json({});
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
    sessionStorage.clear();
    auth.set(null);
  });

  it('shows watched stock indicators and news on Home and opens stock page on chart click', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/']}>
          <SessionProvider>
            <OverlayProvider>
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/markets/:symbol" element={<div>Stock Page COMI</div>} />
              </Routes>
            </OverlayProvider>
          </SessionProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText('Watched stocks')).toBeInTheDocument();
    expect(await screen.findByText('62.4')).toBeInTheDocument();
    expect(await screen.findByText('CIB announces quarterly earnings growth')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('link', { name: 'Open COMI stock page' }));
    expect(await screen.findByText('Stock Page COMI')).toBeInTheDocument();
  });
});

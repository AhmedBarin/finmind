import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { auth } from '../../api/client';
import type { Evaluation, MarketStock } from '../../api/types';
import { OverlayProvider } from '../../components/overlays';
import { watchlist } from '../../lib/storage';
import { RecCard } from './RecCard';

const ev = {
  recommendation_id: 'rec-1',
  created_at: '2026-12-07T12:00:00Z',
  result: {
    ticker: 'COMI.CA',
    decision: 'BUY',
    confidence: 'High',
    setup_score: 82,
    reasons: [],
    what_would_change_it: [],
    data_quality: { price_status: 'valid', flags: [] },
  },
} as unknown as Evaluation;

const stock = {
  ticker: 'COMI.CA',
  symbol: 'COMI',
  name_en: 'Commercial International Bank',
  name_ar: 'البنك التجاري الدولي',
} as unknown as MarketStock;

function renderCard() {
  return render(
    <MemoryRouter initialEntries={['/']}>
      <OverlayProvider>
        <Routes>
          <Route path="/" element={<RecCard ev={ev} stock={stock} top />} />
          <Route path="/recommendations/stock/:symbol" element={<div>Stock Detail COMI</div>} />
        </Routes>
      </OverlayProvider>
    </MemoryRouter>,
  );
}

describe('RecCard interactions', () => {
  beforeEach(() => {
    localStorage.clear();
    auth.set('test-jwt', true);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
    auth.set(null);
  });

  it('navigates to stock detail when clicking the card body', async () => {
    renderCard();
    fireEvent.click(screen.getByText('Commercial International Bank'));
    expect(await screen.findByText('Stock Detail COMI')).toBeInTheDocument();
  });

  it('submits feedback without navigating away when clicking thumbs up', async () => {
    const fetchMock = vi.fn<(input: RequestInfo | URL) => Promise<Response>>(
      async () => new Response(JSON.stringify({ id: 'pref-1' }), { status: 201 }),
    );
    vi.stubGlobal('fetch', fetchMock);
    renderCard();

    fireEvent.click(screen.getByRole('button', { name: 'Useful' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain('/api/v1/investor/feedback');
    expect(screen.queryByText('Stock Detail COMI')).not.toBeInTheDocument();
  });

  it('toggles watchlist without navigating away when clicking Watch', () => {
    renderCard();
    fireEvent.click(screen.getByRole('button', { name: 'Watch' }));
    expect(watchlist('anon').has('COMI')).toBe(true);
    expect(screen.getByRole('button', { name: 'Watching' })).toBeInTheDocument();
    expect(screen.queryByText('Stock Detail COMI')).not.toBeInTheDocument();
  });
});

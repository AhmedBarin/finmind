import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { Profile } from './Profile';

vi.mock('../../components/Layout', () => ({ usePageMeta: () => undefined }));
vi.mock('../../components/overlays', () => ({ useOverlays: () => ({ toast: vi.fn(), confirm: vi.fn() }) }));
vi.mock('../../lib/session', () => ({
  useSession: () => ({
    user: { email: 'investor@example.test', full_name: 'Investor' },
    profile: {
      profile_version: 2, confirmed_at: '2026-12-01T10:00:00Z', risk_profile: 'Moderate',
      investment_goal: 'capital_growth', investment_horizon: 'medium', investment_experience: 'intermediate',
      preferred_sectors: [], excluded_sectors: [], excluded_tickers: [],
    },
    setProfile: vi.fn(),
  }),
}));

describe('Profile history', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows an error when the audit log fails to load, not an empty history', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (
      url.includes('/profile/audit')
        ? new Response(JSON.stringify({ detail: 'Audit log unavailable' }), { status: 500 })
        : new Response('[]', { status: 200 })
    )));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/profile/history']}>
          <Routes><Route path="/profile/:tab" element={<Profile />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('Audit log unavailable');
  });
});

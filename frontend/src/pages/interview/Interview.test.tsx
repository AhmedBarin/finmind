import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { App } from '../../App';
import { auth } from '../../api/client';
import { OverlayProvider } from '../../components/overlays';
import { SessionProvider } from '../../lib/session';
import { restrictionsLabel } from './Interview';

const USER_ID = '00000000-0000-4000-a000-000000000077';

function renderInterview() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/interview']}>
        <SessionProvider>
          <OverlayProvider>
            <App />
          </OverlayProvider>
        </SessionProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const turn = (step: string, missing: string[]) => ({
  session_id: 'ignored',
  agent_message_ar: 'السؤال التالي',
  state: { current_step: step, is_complete: false, is_confirmed: false, missing_dimensions: missing, detected_conflicts: [], safety_cap_applied: false },
  summary_card: null,
});

describe('Interview', () => {
  beforeEach(() => {
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({ matches: false, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
    });
    window.scrollTo = vi.fn();
    Element.prototype.scrollTo = vi.fn();
    localStorage.clear();
    sessionStorage.clear();
    auth.set('test-jwt', true);
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/v1/auth/me')) {
        return new Response(JSON.stringify({ id: USER_ID, email: 'i@finmind.com', full_name: null, auth_provider: 'local', role: 'investor', is_active: true, created_at: '2026-12-01T00:00:00Z' }), { status: 200 });
      }
      if (url.endsWith('/api/v1/investor/profile/active')) return new Response(JSON.stringify({ detail: 'none' }), { status: 404 });
      if (url.endsWith('/api/v1/investor/interview/message') && init?.method === 'POST') {
        return new Response(JSON.stringify(turn('investment_horizon', ['investment_horizon', 'risk_profile', 'investment_experience', 'restrictions'])), { status: 200 });
      }
      if (url.includes('/api/v1/investor/interview/sessions/')) {
        return new Response(JSON.stringify(turn('restrictions', ['restrictions'])), { status: 200 });
      }
      return new Response(JSON.stringify([]), { status: 200 });
    }));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    auth.set(null);
    localStorage.clear();
  });

  it('does not show the resume banner after the first answer of a new interview', async () => {
    renderInterview();
    const input = await screen.findByLabelText('Type your answer');
    fireEvent.change(input, { target: { value: 'هدفي تنمية رأس المال' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await screen.findByText('السؤال التالي');
    expect(screen.queryByText(/You’ve answered/)).not.toBeInTheDocument();
    expect(screen.getByText('1 of 5 topics covered')).toBeInTheDocument();
  });

  it('offers to resume an interview left unfinished, including the restrictions topic', async () => {
    localStorage.setItem(`fm-interview-id-${USER_ID}`, JSON.stringify('11111111-1111-4111-8111-111111111111'));
    localStorage.setItem(`fm-interview-log-${USER_ID}`, JSON.stringify([{ who: 'me', text: 'هدفي تنمية' }]));
    renderInterview();
    expect(await screen.findByText('You’ve answered 4 of 5 topics')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('button', { name: 'لا يوجد أي قيود' })).toBeInTheDocument());
  });

  it('labels restrictions in the profile draft', () => {
    expect(restrictionsLabel({ excluded_sectors: [], excluded_tickers: [], preferred_sectors: [] })).toBe('None');
    expect(restrictionsLabel({ excluded_sectors: ['Banks'], excluded_tickers: ['COMI'], preferred_sectors: ['Real Estate'] })).toBe('2 excluded · 1 preferred');
  });
});

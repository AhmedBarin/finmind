import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { Assistant } from './Assistant';

vi.mock('../components/Layout', () => ({ usePageMeta: () => undefined }));
vi.mock('../lib/session', () => ({ useSession: () => ({ user: undefined }) }));

const reply = {
  thread_id: 'alert-thread', language: 'en', intents: ['alert_explain'], resolved_tickers: ['TMGH'],
  reply: 'RSI crossed below your threshold.', follow_up_suggestions: [], limitations: [],
  disclaimer: null, generated_at: '2026-12-04T10:00:00Z',
};

describe('Assistant alert link', () => {
  afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); sessionStorage.clear(); });

  it('starts its own conversation instead of racing the stored thread', async () => {
    // The stored thread's history used to load at the same time and replace
    // the pending alert question; the answer then overwrote the old thread's
    // last message.
    localStorage.setItem('finmind-copilot-thread:anon', 'old-thread');
    localStorage.setItem('finmind-copilot-log:anon', JSON.stringify([{ q: 'old question', a: reply }]));
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(reply), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    render(<MemoryRouter initialEntries={['/assistant?alert=a1']}><Assistant /></MemoryRouter>);

    expect(await screen.findByText('RSI crossed below your threshold.')).toBeInTheDocument();
    expect(screen.getByText('Explain this alert')).toBeInTheDocument();
    expect(screen.queryByText('old question')).not.toBeInTheDocument();
    const urls = fetchMock.mock.calls.map((c) => String((c as unknown[])[0]));
    expect(urls.some((u) => u.includes('/chat/threads/'))).toBe(false);
    const body = JSON.parse(String(((fetchMock.mock.calls[0] as unknown[])[1] as RequestInit).body));
    expect(body).toEqual({ message: 'Explain this alert', context_hint: { alert_id: 'a1' } });
    expect(localStorage.getItem('finmind-copilot-thread:anon')).toBe('alert-thread');
  });
});

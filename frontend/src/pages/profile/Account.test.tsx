import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { auth } from '../../api/client';
import { AppShell } from '../../components/Layout';
import { OverlayProvider } from '../../components/overlays';
import { SessionProvider } from '../../lib/session';
import { Preferences } from './Preferences';

function mockMedia() {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  });
}

function renderWithShell(initialRoute = '/preferences') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialRoute]}>
        <SessionProvider>
          <OverlayProvider>
            <Routes>
              <Route path="/login" element={<div>Login Page</div>} />
              <Route element={<AppShell />}>
                <Route path="/profile" element={<div>Profile Page</div>} />
                <Route path="/preferences" element={<Preferences />} />
              </Route>
            </Routes>
          </OverlayProvider>
        </SessionProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Account menu and Preferences', () => {
  beforeEach(() => {
    mockMedia();
    window.scrollTo = vi.fn();
    localStorage.clear();
    sessionStorage.clear();
    auth.set('test-jwt', true);
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? 'GET';
        if (url.endsWith('/api/v1/auth/me') && method === 'GET') {
          return new Response(
            JSON.stringify({
              id: '00000000-0000-4000-a000-000000000099',
              email: 'investor@finmind.com',
              full_name: 'Kareem',
              auth_provider: 'local',
              role: 'investor',
              is_active: true,
              created_at: '2026-12-01T00:00:00Z',
            }),
            { status: 200 },
          );
        }
        if (url.endsWith('/api/v1/auth/me') && method === 'PATCH') {
          const body = JSON.parse(String(init?.body ?? '{}'));
          return new Response(
            JSON.stringify({
              id: '00000000-0000-4000-a000-000000000099',
              email: 'investor@finmind.com',
              full_name: body.full_name,
              auth_provider: 'local',
              role: 'investor',
              is_active: true,
              created_at: '2026-12-01T00:00:00Z',
            }),
            { status: 200 },
          );
        }
        if (url.endsWith('/api/v1/auth/me') && method === 'DELETE') {
          return new Response(null, { status: 204 });
        }
        if (url.endsWith('/api/v1/investor/profile/active')) {
          return new Response(JSON.stringify({ detail: 'No active investor profile' }), { status: 404 });
        }
        if (url.endsWith('/api/v1/market/overview')) {
          return new Response(JSON.stringify({ as_of: null, universe: 'EGX30', universe_version: 'v1', count: 0, stocks: [], index: { label: 'EGX30', base: 100, dates: [], values: [] } }), { status: 200 });
        }
        return new Response(JSON.stringify([]), { status: 200 });
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    auth.set(null);
    localStorage.clear();
  });

  it('account menu links navigate to Profile and Preferences and Sign out clears token', async () => {
    renderWithShell('/preferences');
    await screen.findByDisplayValue('Kareem');

    fireEvent.click(screen.getByRole('button', { name: 'Account menu' }));
    const menu = document.querySelector('.menu') as HTMLElement;
    expect(menu).toBeVisible();
    fireEvent.click(within(menu).getByRole('link', { name: 'Profile' }));
    expect(await screen.findByText('Profile Page')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Account menu' }));
    fireEvent.click(within(menu).getByRole('button', { name: 'Sign out' }));
    await waitFor(() => expect(auth.token).toBeNull());
  });

  it('the name at the foot of the sidebar opens the same account menu', async () => {
    renderWithShell('/preferences');
    await screen.findByDisplayValue('Kareem');

    const foot = screen.getByRole('button', { name: /Kareem/ });
    expect(foot).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(foot);
    expect(foot).toHaveAttribute('aria-expanded', 'true');
    const menu = document.querySelector('.side-menu') as HTMLElement;
    expect(within(menu).getByRole('link', { name: 'Preferences' })).toBeInTheDocument();
    fireEvent.click(within(menu).getByRole('link', { name: 'Profile' }));
    expect(await screen.findByText('Profile Page')).toBeInTheDocument();
    expect(document.querySelector('.side-menu')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /Kareem/ }));
    fireEvent.click(within(document.querySelector('.side-menu') as HTMLElement).getByRole('button', { name: 'Sign out' }));
    await waitFor(() => expect(auth.token).toBeNull());
  });

  it('updates name and deletes account after confirmation', async () => {
    renderWithShell('/preferences');
    const nameInput = await screen.findByDisplayValue('Kareem');
    fireEvent.change(nameInput, { target: { value: 'Kareem Updated' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save name' }));
    await waitFor(() => expect(screen.getByText('Account name saved.')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: 'Delete account' }));
    expect(await screen.findByText('Delete your account?')).toBeInTheDocument();
    const modalConfirm = document.getElementById('modal-ok')!;
    fireEvent.click(modalConfirm);

    await waitFor(() => expect(auth.token).toBeNull());
    expect(screen.getByText('Your account has been deleted.')).toBeInTheDocument();
  });
});

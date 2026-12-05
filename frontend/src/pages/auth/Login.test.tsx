import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { OverlayProvider } from '../../components/overlays';
import { returnTo } from '../../lib/returnTo';
import { SessionProvider } from '../../lib/session';
import { Login } from './Login';

function renderLogin() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <SessionProvider><OverlayProvider><Login /></OverlayProvider></SessionProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Login', () => {
  beforeEach(() => vi.stubGlobal('fetch', vi.fn()));
  afterEach(() => vi.unstubAllGlobals());

  it('validates before calling the API', () => {
    renderLogin();
    fireEvent.submit(screen.getByLabelText('Email').closest('form')!);
    expect(screen.getByText(/Enter an email address/)).toBeInTheDocument();
    expect(screen.getByText(/at least 8 characters/)).toBeInTheDocument();
    // Only the sign-in providers lookup; no login request.
    expect(vi.mocked(fetch).mock.calls.map((c) => String(c[0]))).not.toContainEqual(expect.stringContaining('/auth/login'));
  });

  it('shows the name field when creating an account', () => {
    renderLogin();
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }));
    expect(screen.getByLabelText('Full name')).toBeInTheDocument();
  });

  it('shows a clear message for wrong credentials', async () => {
    vi.mocked(fetch).mockImplementation(async () => new Response(JSON.stringify({ detail: 'Invalid email or password' }), { status: 401 }));
    renderLogin();
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } });
    fireEvent.submit(screen.getByLabelText('Email').closest('form')!);
    expect(await screen.findByRole('alert')).toHaveTextContent('don’t match an account');
  });

  it('returns to the page the session expired on after signing in again', async () => {
    // It always went to Home, losing deep links such as an alert explanation.
    vi.mocked(fetch).mockImplementation(async (input) => {
      const url = String(input);
      const body = url.includes('/auth/login') ? { access_token: 't', token_type: 'bearer' }
        : url.includes('/auth/me') ? { id: 'u1', email: 'a@b.co', role: 'investor' }
        : url.includes('/profile/active') ? { profile_version: 1 }
        : { google: false };
      return new Response(JSON.stringify(body), { status: 200 });
    });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[{ pathname: '/login', state: { from: '/assistant?alert=a1' } }]}>
          <SessionProvider><OverlayProvider>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route path="/assistant" element={<div>Assistant page</div>} />
              <Route path="/" element={<div>Home page</div>} />
            </Routes>
          </OverlayProvider></SessionProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } });
    fireEvent.submit(screen.getByLabelText('Email').closest('form')!);
    expect(await screen.findByText('Assistant page')).toBeInTheDocument();
  });

  it('ignores return paths that leave the app', () => {
    expect(returnTo({ from: '//evil.example/x' })).toBeNull();
    expect(returnTo({ from: 'https://evil.example' })).toBeNull();
    expect(returnTo({ from: '/login' })).toBeNull();
    expect(returnTo({ from: '/alerts?tab=1' })).toBe('/alerts?tab=1');
    expect(returnTo(null)).toBeNull();
  });

  it('hides Continue with Google when the server has not configured it', async () => {
    // It used to show the button and then tell end users to edit .env.
    vi.mocked(fetch).mockImplementation(async () => new Response(JSON.stringify({ google: false }), { status: 200 }));
    renderLogin();
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/v1/auth/providers', expect.anything()));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByRole('button', { name: /Continue with Google/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/GOOGLE_CLIENT_ID|\.env/)).not.toBeInTheDocument();
  });

  it('shows Continue with Google when the server has it configured', async () => {
    vi.mocked(fetch).mockImplementation(async () => new Response(JSON.stringify({ google: true }), { status: 200 }));
    renderLogin();
    expect(await screen.findByRole('button', { name: /Continue with Google/i })).toBeInTheDocument();
  });
});

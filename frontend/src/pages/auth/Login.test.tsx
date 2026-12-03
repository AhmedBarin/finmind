import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { OverlayProvider } from '../../components/overlays';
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
    expect(fetch).not.toHaveBeenCalled();
  });

  it('shows the name field when creating an account', () => {
    renderLogin();
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }));
    expect(screen.getByLabelText('Full name')).toBeInTheDocument();
  });

  it('shows a clear message for wrong credentials', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ detail: 'Invalid email or password' }), { status: 401 }));
    renderLogin();
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } });
    fireEvent.submit(screen.getByLabelText('Email').closest('form')!);
    expect(await screen.findByRole('alert')).toHaveTextContent('don’t match an account');
  });

  it('shows Continue with Google button and explains when server config is missing', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ google: false }), { status: 200 }));
    renderLogin();
    fireEvent.click(screen.getByRole('button', { name: /Continue with Google/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('GOOGLE_CLIENT_ID');
  });
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { ApiError } from './api/client';
import { App } from './App';
import { OverlayProvider } from './components/overlays';
import { LocaleProvider } from './lib/i18n';
import { SessionProvider } from './lib/session';
import './styles/app.css';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Retry network blips, never client errors (401/404/422/503 are answers).
      retry: (count, err) => count < 2 && (!(err instanceof ApiError) || err.status === 0 || err.status >= 500 && err.status !== 503),
      refetchOnWindowFocus: false,
    },
  },
});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      {/* Synchronous route updates so view transitions can capture the new page. */}
      <BrowserRouter basename="/app" useTransitions={false}>
        <SessionProvider>
          <LocaleProvider>
            <OverlayProvider>
              <App />
            </OverlayProvider>
          </LocaleProvider>
        </SessionProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);

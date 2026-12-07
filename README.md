# FinMind

FinMind is an async FastAPI and PostgreSQL system for investors on the Egyptian
Exchange. It has an Arabic investor interview, a technical engine, a rule-based
recommendation engine, a news agent, an explanation agent and a monitoring
service.

## Run locally

```bash
uv sync
cp .env.example .env          # set DATABASE_URL and JWT_SECRET_KEY at minimum
uv run alembic upgrade head
uv run python -m app.companies.seed
uv run python -m app.dev_server
```

The Mubasher news source and the browser end-to-end tests drive Chromium
through Playwright, which `uv sync` doesn't download. Install it once with
`uv run playwright install chromium`. Without it the news pipeline skips
Mubasher and logs the failure.

Open <http://127.0.0.1:8000/>. It redirects to the web app at `/app/`. The API
docs are at `/docs`.

## Web app

The UI is a React + TypeScript app in `frontend/`, built with Vite. It uses
React Router and TanStack Query, and its API types are generated from the
FastAPI OpenAPI schema.

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173/app/ (proxies the API to :8000)
npm run build      # writes frontend/dist, which FastAPI serves at /app/
```

With a build in place, `uv run python -m app.dev_server` serves the whole app at
<http://127.0.0.1:8000/>. Set `FRONTEND_DIST` to serve a build from somewhere
else.

| Path | Purpose |
| --- | --- |
| `src/api/` | `client.ts` (auth header, errors), `endpoints.ts` (every route), `hooks.ts` (TanStack Query), `schema.d.ts` (generated) |
| `src/lib/` | Formatting, domain rules mirrored from the backend (decisions, gates, sectors), session, theme |
| `src/components/` | Layout shell, chart, overlays (toast, drawer, confirm), palette, small UI parts |
| `src/pages/` | One folder or file per area: auth, interview, home, recs, markets, news, assistant, alerts, profile, admin |
| `src/styles/app.css` | Design system from the approved mockup |

After changing API contracts, regenerate the types:

```bash
uv run python scripts/export_openapi.py
cd frontend && npm run api:types
```

Checks: `npm run typecheck`, `npm run lint`, `npm test`. CI runs all three plus
the build (`.github/workflows/frontend.yml`).

Sign-in uses the real JWT auth (`/api/v1/auth`). The Admin area is shown to
users whose `role` is `admin`. To make a user an admin, run
`uv run python scripts/set_user_role.py someone@example.com admin`.

Features that need an LLM degrade cleanly without one. The explanation agent,
Stock Q&A and Ask News need `GROQ_API_KEY`, and Ask News also needs
`NEWS_ANALYSIS_MODEL`. The interview falls back to the keyword extractor, and
its quick replies are worded so that extractor understands them.

### Endpoints added for the UI

- `GET /api/v1/market/overview`: latest close, change, freshness and newest
  snapshot for every EGX30 ticker, plus an equal-weight index of the universe.
  The index is computed from stored closes and is not the official EGX30 index.
- `POST /api/v1/recommendations/batch`: evaluates many tickers (by default
  EGX30) in one call. An identical earlier result reuses its audit row, so
  reopening the screen doesn't grow the log.

### Demo data

To try the UI without fetching real prices, seed synthetic prices into an
empty database. They pass through the real ingestion, snapshot and
liquidity-ranking pipeline:

```bash
uv run python scripts/seed_demo_market_data.py --yes
```

Rows are stored with `source='demo-synthetic'`. The script refuses to run if
real price rows exist. JUFO is left stale on purpose to show stale-data
handling.

The backend refreshes EGX30 prices Sunday–Thursday at 15:45 Cairo time while
it is running. Today's close is fetched from TradingView first (with Official
EGX BFF as immediate fallback), then the last 7 days are checked against Yahoo
Finance for missing sessions and split/dividend adjustments, and EODHD
(`EODHD_API_TOKEN` in `.env`) fills any remaining gaps—such as `VLMR.CA` which
is unavailable on Yahoo. If TradingView, EGX BFF, and EODHD all agree there was
no session on a weekday, the date is recorded as an auto-detected EGX closure.
If a ticker has no saved prices, the scraper loads its full available history.
Monitoring rules are evaluated at 16:30 Cairo time (Sunday–Thursday), so alerts
use that day's prices.

To manually backfill maximum available history for all EGX30 tickers, run from
the repository root:

```bash
uv run python scripts/backfill_market_data.py
```

The command prints per-ticker row counts and fails when a provider returns no
data. EODHD fallback requires `EODHD_API_TOKEN` in `.env` for tickers Yahoo
cannot serve, including VLMR.CA.

By default, recommendations require valid technical snapshots. For local
exploration only, set `ALLOW_NON_VALID_RECOMMENDATION_DATA=true` in `.env` to
evaluate flagged, stale, or short-history snapshots too. The response keeps
reporting data quality, and missing required scores prevent a BUY result.
Restart the backend after changing this setting.

## Tests

```bash
uv run pytest -q
```

The browser end-to-end tests run only when pointed at a running, seeded server
that serves the built frontend:

```bash
FINMIND_E2E_URL=http://127.0.0.1:8000 uv run pytest tests/e2e -q
# optional: PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome
```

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

Open <http://127.0.0.1:8000/>. It redirects to the web app at `/app/`. The API
docs are at `/docs`.

## Web app

The UI lives in `src/app/web/`. It is plain HTML, CSS and JavaScript with no build
step, served by FastAPI from the same origin as the API.

| File | Purpose |
| --- | --- |
| `index.html` | App shell |
| `css/app.css` | Design system (from the approved mockup) |
| `js/api.js` | API client: auth header, errors, every endpoint path |
| `js/core.js` | Helpers, icons, chart, drawer, modal, palette, theme |
| `js/store.js` | Session state, cached loaders, domain labels (decisions, gates, sectors) |
| `js/views/*.js` | One file per area: auth, interview, home, recs, markets, news, assistant, alerts, profile, admin |
| `js/main.js` | Navigation and the hash router |

Sign-in uses the real JWT auth (`/api/v1/auth`). The Admin area is shown to
users whose `role` is `admin`.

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

## Tests

```bash
uv run pytest -q
```

The browser end-to-end tests run only when pointed at a running, seeded server:

```bash
FINMIND_E2E_URL=http://127.0.0.1:8000 uv run pytest tests/e2e -q
# optional: PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome
```

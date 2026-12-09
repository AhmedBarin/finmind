# FinMind

**Profile-first stock analysis for investors on the Egyptian Exchange (EGX).**

FinMind interviews each investor in Arabic, builds a versioned investment
profile, and checks every EGX30 stock against fixed technical and suitability
rules before it scores anything. Every result is explained in plain language
and cites the data snapshot, data date and profile version it came from.

> FinMind provides information, not personal investment advice.

---

## Contents

- [How it works](#how-it-works)
- [Features](#features)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Market data](#market-data)
- [Project structure](#project-structure)
- [Testing and CI](#testing-and-ci)
- [Operations](#operations)

## How it works

```text
 Arabic interview ─► Investor profile ─► Rule gates ─► Score ─► Explanation
   (Investor Agent)     (versioned)      data quality    technical   cites snapshot,
                                         liquidity       families    data date and
                                         risk band                   profile version
```

1. **Profile first.** A short conversational interview in Arabic captures goals,
   horizon, risk tolerance and restrictions. Answers are extracted by an LLM,
   with a keyword extractor as a fallback, and saved as a versioned profile.
2. **Rules, not hunches.** The deterministic recommendation engine applies
   suitability filters (data quality, liquidity rank, volatility cap, the
   investor's risk band) before any technical score counts. Missing or stale
   inputs block a BUY rather than being assumed to pass.
3. **Explained.** An explanation agent turns each decision into a grounded,
   readable answer and links it to the exact snapshot it used.

## Features

| Area | What it does |
| --- | --- |
| **Investor interview** | Conversational Arabic interview (LangGraph, Postgres checkpointing) that produces a versioned investment profile. |
| **Technical engine** | Trend, momentum, volume, volatility, moving-average and support/resistance indicators; family scores, a setup score, market regime and liquidity ranking, saved as auditable snapshots. |
| **Recommendation engine** | Deterministic gates and decisions (`BUY`, `WATCH`, `AVOID`, `EXCLUDED`, `NO_RECOMMENDATION`) with stated reasons; batch evaluation across EGX30 with audit reuse. |
| **Explanation agent** | LLM explanations of recommendations and monitoring alerts, plus read-only Stock Q&A grounded in stored data. |
| **News agent** | Scrapes Mubasher, Daily News Egypt, Arab Finance and official EGX/FRA sources, analyses articles with an LLM and indexes them in a Chroma vector store for retrieval ("Ask News"). |
| **Monitoring** | Rule-based alerts for moving-average crosses, RSI levels, score changes and volatility, evaluated after each trading session. |
| **Assistant** | A chat router that resolves tickers and routes questions to the right agent. |
| **Web app** | Bilingual (English / Arabic, full right-to-left) React app with light and dark themes: markets, recommendations, news, assistant, alerts, profile and admin. |
| **Accounts** | JWT authentication, optional Google sign-in, and an admin role. |

## Architecture

```text
┌──────────────────────────┐      ┌───────────────────────────────────────────┐
│  React web app (Vite)    │ HTTP │  FastAPI (async)                          │
│  frontend/               ├─────►│  /api/v1/auth, investor, technical,       │
│  served at /app/         │      │  recommendations, explanations, news,     │
└──────────────────────────┘      │  monitoring, market, chat                 │
                                  │                                           │
                                  │  APScheduler jobs (Cairo time)            │
                                  │   15:45 Sun–Thu  market data refresh      │
                                  │   16:30 Sun–Thu  monitoring rules         │
                                  │   19:00 daily    news pipeline            │
                                  └───────┬───────────────┬───────────────┬───┘
                                          │               │               │
                                  ┌───────▼──────┐ ┌──────▼─────┐ ┌───────▼────────┐
                                  │ PostgreSQL   │ │ Chroma     │ │ LLM providers  │
                                  │ (SQLAlchemy, │ │ (news      │ │ Groq · Gemini  │
                                  │  Alembic)    │ │  vectors)  │ │ local Ollama   │
                                  └──────────────┘ └────────────┘ └────────────────┘
```

**LLM routing.** Live user chats use Groq and background news analysis uses
Gemini, each falling back to the other. A local OpenAI-compatible server
(for example Ollama) can act as a further fallback when a provider is rate
limited or unreachable. Features that need an LLM degrade cleanly without one.

## Tech stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2 (async) with asyncpg,
  Alembic, Pydantic Settings, APScheduler
- **AI:** LangChain, LangGraph (Postgres checkpointer), Groq, Gemini, Chroma,
  optional Ollama
- **Data:** pandas, NumPy, TradingView, EGX feed, yfinance, EODHD, Playwright and Beautiful Soup for scraping
- **Frontend:** React, TypeScript, Vite, React Router, TanStack Query, API
  types generated from the OpenAPI schema
- **Tooling:** uv, pytest, Vitest, ESLint, Docker Compose, GitHub Actions

## Getting started

### Option 1: Docker Compose

Runs PostgreSQL, the backend (migrations run on start) and the web app behind
nginx.

```bash
cp .env.example .env     # set JWT_SECRET_KEY, plus any LLM keys you have
docker compose up --build
```

| Service | URL |
| --- | --- |
| Web app | <http://localhost:8080> |
| API and docs | <http://localhost:8000/docs> |
| PostgreSQL | `localhost:5433` (user `postgres`, database `finmind`) |

On a brand-new empty database, seed EGX30 companies (or load demo prices below) after startup:

```bash
docker compose exec backend python -m app.companies.seed
```

### Option 2: Local development

Prerequisites: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js and a
running PostgreSQL.

```bash
uv sync
cp .env.example .env              # set DATABASE_URL and JWT_SECRET_KEY at minimum
uv run alembic upgrade head
uv run python -m app.companies.seed
uv run python -m app.dev_server   # http://127.0.0.1:8000
```

In a second terminal, start the web app:

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173/app/ (proxies the API to :8000)
```

`npm run build` writes `frontend/dist`, which FastAPI serves at `/app/`, so
`uv run python -m app.dev_server` then serves the whole app at
<http://127.0.0.1:8000/>. Set `FRONTEND_DIST` to serve a build from elsewhere.

The Mubasher news source and the browser end-to-end tests drive Chromium
through Playwright, which `uv sync` doesn't download. Install it once:

```bash
uv run playwright install chromium
```

Without it the news pipeline skips Mubasher and logs the failure.

### Try it without real prices

Seed synthetic prices into an empty database. They pass through the real
ingestion, snapshot and liquidity-ranking pipeline:

```bash
uv run python scripts/seed_demo_market_data.py --yes
```

Rows are stored with `source='demo-synthetic'`, and the script refuses to run
if real price rows exist. JUFO is left stale on purpose to show stale-data
handling.

### Make an admin

```bash
uv run python scripts/set_user_role.py someone@example.com admin
```

## Configuration

All settings are read from `.env`; see [`.env.example`](.env.example) for the
full list with comments.

| Variable | Required | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Yes | Async PostgreSQL URL (`postgresql+asyncpg://…`). |
| `JWT_SECRET_KEY` | Yes | At least 32 random characters. |
| `TEST_DATABASE_URL` | For tests | Separate database for pytest. |
| `GROQ_API_KEY` | For AI features | Live chats, explanations, Stock Q&A, interview extraction (`GROQ_DEFAULT_MODEL`, Gemini is the fallback). |
| `GEMINI_API_KEY` | For AI features | Background news analysis (`GEMINI_NEWS_MODEL`) and chat fallback (`GEMINI_MODEL`). |
| `GEMINI_NEWS_MODEL` / `NEWS_ANALYSIS_MODEL` | Optional | Models used to analyse news (Gemini primary, Groq fallback). |
| `EODHD_API_TOKEN` | Optional | Price fallback for tickers Yahoo can't serve (e.g. `VLMR.CA`). |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` / `GOOGLE_REDIRECT_URI` | Optional | Enables "Continue with Google". |
| `LOCAL_LLM_BASE_URL` / `LOCAL_LLM_MODEL` | Optional | Local OpenAI-compatible fallback model; `LLM_FORCE_LOCAL=true` skips Groq. |
| `ALLOW_NON_VALID_RECOMMENDATION_DATA` | Local only | Evaluate flagged, stale or short-history snapshots. Missing required scores still prevent a BUY. |

Without an LLM key the explanation agent, Stock Q&A and Ask News are
unavailable, and the interview falls back to the keyword extractor (its quick
replies are worded so the extractor understands them).

## Market data

While the backend runs, it refreshes EGX30 prices **Sunday–Thursday at 15:45
Cairo time**:

1. Today's close comes from TradingView, with the official EGX feed as an
   immediate fallback.
2. The last 7 days are checked against Yahoo Finance for missing sessions and
   split or dividend adjustments.
3. EODHD fills any remaining gaps.

If TradingView, the EGX feed and EODHD all agree there was no session on a
weekday, the date is recorded as an auto-detected EGX closure. A ticker with
no saved prices loads its full available history. Monitoring rules run at
**16:30**, so alerts use that day's prices.

To backfill the maximum available history for all EGX30 tickers:

```bash
uv run python scripts/backfill_market_data.py
```

It prints per-ticker row counts and fails when a provider returns no data.

`GET /api/v1/market/overview` returns the latest close, change, freshness and
newest snapshot for every EGX30 ticker, plus an equal-weight index of the
universe. That index is computed from stored closes and is **not** the
official EGX30 index.

## Project structure

```text
finmind/
├── src/app/
│   ├── auth/                 JWT and Google sign-in, roles
│   ├── investor/             Arabic interview agent and investment profiles
│   ├── market_data/          Price providers, ingestion, scheduler, calendar
│   ├── technical_analysis/   Indicators, scoring, regime, risk, snapshots
│   ├── recommendation/       Deterministic gates and decisions
│   ├── explanation/          Explanation agent and Stock Q&A
│   ├── news/                 Sources, processing, vector store, scheduler
│   ├── agents/news_agent/    News question answering
│   ├── monitoring/           Alert rules, evaluators, scheduler
│   ├── orchestration/        Assistant chat router and ticker resolver
│   ├── market/               Market overview for the web app
│   ├── companies/            EGX company reference data and seed
│   ├── core/                 Settings, dependencies, LLM provider routing
│   ├── db/                   Engine and session setup
│   └── main.py               FastAPI application
├── frontend/                 React + TypeScript web app (Vite)
│   └── src/
│       ├── api/              Client, endpoints, query hooks, generated schema
│       ├── components/       Layout shell, charts, overlays, UI parts
│       ├── pages/            Auth, interview, home, recs, markets, news,
│       │                     assistant, alerts, profile, admin
│       ├── i18n/             Arabic translations
│       └── styles/           Design system
├── alembic/                  Database migrations
├── scripts/                  Seeding, backfill, OpenAPI export, admin tools
├── tests/                    Backend unit, integration and end-to-end tests
├── docs/                     Specification, implementation plan, user stories
├── Dockerfile                Backend image
└── docker-compose.yml        Database, backend and web app
```

## Testing and CI

```bash
# Backend
uv run pytest -q

# Frontend
cd frontend
npm run typecheck
npm run lint
npm test
```

Browser end-to-end tests run only when pointed at a running, seeded server
that serves the built frontend:

```bash
FINMIND_E2E_URL=http://127.0.0.1:8000 uv run pytest tests/e2e -q
# optional: PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome
```

GitHub Actions runs the backend suite (`.github/workflows/backend.yml`) and
the frontend type check, lint, tests and build
(`.github/workflows/frontend.yml`).

## Operations

**API types.** After changing API contracts, regenerate the frontend types:

```bash
uv run python scripts/export_openapi.py
cd frontend && npm run api:types
```

**Batch recommendations.** `POST /api/v1/recommendations/batch` evaluates many
tickers (EGX30 by default) in one call. An identical earlier result reuses its
audit row, so reopening the screen doesn't grow the log.

**Health checks.** `/health` reports liveness and `/health/ready` readiness;
the Docker images use both.

---

FinMind is a decision-support tool. It does not place trades, and nothing it
shows is personal investment advice.

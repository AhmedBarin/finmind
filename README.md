# FinMind

**Profile-first stock intelligence and decision support for investors on the Egyptian Exchange (EGX).**

FinMind interviews each investor in Arabic, builds a versioned investment profile, and evaluates every EGX30 stock against deterministic data-quality, liquidity, and risk rules before scoring technical setups. Every recommendation and Q&A response is grounded in stored snapshots and cites the exact data date and profile version it used.

> **Disclaimer:** FinMind is a decision-support tool. It does not place trades, and nothing it displays constitutes personal investment advice.

---

## Table of Contents

- [How It Works](#how-it-works)
- [Core Features](#core-features)
- [Architecture & AI Routing](#architecture--ai-routing)
- [Tech Stack](#tech-stack)
- [Getting Started](#getting-started)
- [Configuration Reference](#configuration-reference)
- [Market Data & Schedules](#market-data--schedules)
- [Project Structure](#project-structure)
- [Testing & CI](#testing--ci)
- [Operations & API Utilities](#operations--api-utilities)

---

## How It Works

```text
Arabic Interview ──► Investor Profile ──► Suitability Gates ──► Technical Score ──► Grounded Explanation
 (Investor Agent)      (versioned)         • Data quality         4 indicator          Cites snapshot,
                                           • Liquidity rank       families &           data date, and
                                           • Risk band            market regime        profile version
```

1. **Profile first.** A conversational Arabic interview captures investment horizon, goals, risk tolerance, and sector restrictions. Answers are parsed by an LLM (with a deterministic keyword extractor fallback) and saved as a versioned investor profile.
2. **Rules before scores.** The recommendation engine enforces hard suitability gates (data freshness/quality, liquidity rank, volatility cap, and investor risk band) before any technical setup score counts. Missing or stale inputs block a `BUY` instead of passing optimistically.
3. **Explained & auditable.** An explanation agent translates deterministic decisions, alerts, and stock comparisons into clear language tied directly to the underlying database snapshot and profile version.

---

## Core Features

| Area | Capabilities |
| --- | --- |
| **Investor Interview** | Conversational Arabic onboarding powered by LangGraph with PostgreSQL checkpointing to produce versioned profiles. |
| **Technical Engine** | Computes trend, momentum, volume, volatility, moving-average, and support/resistance indicators, family scores, market regime, and EGX30 liquidity rankings as auditable snapshots. |
| **Recommendation Engine** | Deterministic suitability gates and decisions (`BUY`, `WATCH`, `AVOID`, `EXCLUDED`, `NO_RECOMMENDATION`) with explicit reasons and batch evaluation audit reuse. |
| **Explanation & Stock Q&A** | Grounded Arabic/English explanations for recommendations and alerts, plus read-only per-stock Q&A backed by stored market and technical data. |
| **News Intelligence** | Scrapes Mubasher, Daily News Egypt, Arab Finance, and official EGX/FRA disclosures; analyzes sentiment/impact with LLMs and indexes articles in ChromaDB for *"Ask News"*. |
| **Monitoring & Alerts** | Configurable rule-based alerts (RSI thresholds, price/MA crosses, score changes, volatility spikes) evaluated automatically after market close. |
| **Unified Assistant** | Intent & ticker router that dispatches investor questions across profile, recommendation, technical, and news tools. |
| **Web Application** | Bilingual (`EN` / `AR` with full RTL) React + TypeScript interface with light/dark themes: Markets, Recommendations, News, Assistant, Alerts, Profile, and Admin. |
| **Authentication** | JWT authentication, persistent sessions, optional Google OAuth 2.0 sign-in, and role-based admin controls. |

---

## Architecture & AI Routing

```text
┌────────────────────────────┐   HTTP   ┌─────────────────────────────────────────────┐
│  React Web App (Vite)      ├─────────►│  FastAPI Backend (Async)                    │
│  frontend/                 │          │  /api/v1/{auth,investor,technical,          │
│  Served at /app/           │          │   recommendations,explanations,news,        │
└────────────────────────────┘          │   monitoring,market,chat}                   │
                                        │                                             │
                                        │  APScheduler Jobs (Africa/Cairo)            │
                                        │   • 15:45 Sun–Thu  Market data ingestion    │
                                        │   • 16:30 Sun–Thu  Monitoring rules check   │
                                        │   • 19:00 Daily    News scrape & analysis   │
                                        └───────┬───────────────┬───────────────┬─────┘
                                                │               │               │
                                        ┌───────▼──────┐ ┌──────▼─────┐ ┌───────▼──────────┐
                                        │ PostgreSQL   │ │ ChromaDB   │ │ LLM Providers    │
                                        │ SQLAlchemy + │ │ Vector     │ │ Cerebras · Groq  │
                                        │ Alembic      │ │ News Store │ │ NVIDIA · Gemini  │
                                        └──────────────┘ └────────────┘ └──────────────────┘
```

### Multi-Provider LLM Routing

| Workload | Primary & Failover Chain | Notes |
| --- | --- | --- |
| **Live user chats, Stock Q&A, Explanations & Interview** | Cerebras (`gpt-oss-120b`) -> Groq (`openai/gpt-oss-120b`) -> NVIDIA NIM (`nvidia/nemotron-3.5-super-vl-120b-a12b`) -> Gemini (`gemini-3.5-flash-lite`) -> Optional local Ollama | Optimized for low-latency interactive responses with automatic failover on `429`/errors. |
| **Background news analysis & signal extraction** | Gemini (`gemini-3.5-flash-lite`) -> NVIDIA NIM (`nvidia/nemotron-3-ultra-550b-a55b`) -> Cerebras (`gpt-oss-120b`) -> Groq (`openai/gpt-oss-120b`) -> Optional local Ollama | Isolates background batch quota from live users. |

Features that use an LLM degrade gracefully without API keys (e.g., the investor interview falls back to its built-in Arabic keyword extractor).

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2 (async) + `asyncpg`, Alembic, Pydantic Settings, APScheduler |
| **AI & Retrieval** | LangChain, LangGraph (PostgreSQL checkpointer), Cerebras, Groq, NVIDIA NIM, Google Gemini, ChromaDB (`ONNXMiniLM`), optional Ollama |
| **Market & News Data** | `pandas`, `NumPy`, TradingView, official EGX feed, `yfinance`, EODHD, Playwright, Beautiful Soup |
| **Frontend** | React 19, TypeScript, Vite, React Router, TanStack Query, OpenAPI-generated types (`openapi-typescript`) |
| **DevOps & Quality** | `uv`, `pytest`, Vitest, ESLint, Docker, Docker Compose, GitHub Actions |

---

## Getting Started

### Option A: Docker Compose (Recommended)

Runs PostgreSQL 16, the FastAPI backend (automatically executing `alembic upgrade head` on startup), and the Nginx-served React frontend:

```bash
cp .env.example .env     # Configure JWT_SECRET_KEY and your LLM API keys
docker compose up --build
```

| Service | Address |
| --- | --- |
| **Web App** | <http://localhost:8080> |
| **API & Swagger Docs** | <http://localhost:8000/docs> |
| **PostgreSQL** | `localhost:5433` (user `postgres`, database `finmind`) |

On a brand-new empty database, seed EGX30 company metadata (or load demo prices below) after the containers are up:

```bash
docker compose exec backend python -m app.companies.seed
```

---

### Option B: Local Development

**Prerequisites:** Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22+, and a running PostgreSQL instance.

1. **Backend setup:**

   ```bash
   uv sync
   cp .env.example .env              # Set DATABASE_URL and JWT_SECRET_KEY at minimum
   uv run alembic upgrade head
   uv run python -m app.companies.seed
   uv run python -m app.dev_server   # Starts API at http://127.0.0.1:8000
   ```

2. **Frontend setup (in a second terminal):**

   ```bash
   cd frontend
   npm install
   npm run dev        # Starts Vite at http://localhost:5173/app/ (proxies /api to :8000)
   ```

   > Running `npm run build` outputs to `frontend/dist`, allowing `uv run python -m app.dev_server` to serve both backend and UI together at <http://127.0.0.1:8000/>. Set `FRONTEND_DIST` to serve from a custom directory.

3. **Playwright browser (required for Mubasher scraping & E2E tests):**

   ```bash
   uv run playwright install chromium
   ```

   > Without Chromium installed, the news pipeline logs the failure on Mubasher and continues with the remaining sources.

---

### Helpful Setup Utilities

- **Seed synthetic market prices** (only runs on an empty price table; leaves `JUFO` stale intentionally to demonstrate stale-data gates):

  ```bash
  uv run python scripts/seed_demo_market_data.py --yes
  ```

- **Grant admin role to a user:**

  ```bash
  uv run python scripts/set_user_role.py someone@example.com admin
  ```

- **Backfill full EGX30 price history:**

  ```bash
  uv run python scripts/backfill_market_data.py
  ```

---

## Configuration Reference

All settings are loaded from `.env`. See [`.env.example`](.env.example) for the full documented template.

### Core & Security

| Variable | Required | Description |
| --- | --- | --- |
| `DATABASE_URL` | **Yes** | Async PostgreSQL connection string (`postgresql+asyncpg://...`). |
| `JWT_SECRET_KEY` | **Yes** | Signing key (at least 32 random characters). |
| `TEST_DATABASE_URL` | For tests | Isolated PostgreSQL database used exclusively by `pytest`. |

### AI Providers & Routing

| Variable | Required | Description |
| --- | --- | --- |
| `CEREBRAS_API_KEY` | For AI features | Primary provider for live chats, Stock Q&A, explanations, and interview extraction (`CEREBRAS_MODEL=gpt-oss-120b`). |
| `GROQ_API_KEY` | For AI features | Second interactive provider and final cloud fallback (`GROQ_DEFAULT_MODEL=openai/gpt-oss-120b`). |
| `NVIDIA_API_KEY` | For AI features | Third interactive provider (`NVIDIA_MODEL=nvidia/nemotron-3.5-super-vl-120b-a12b`) and second news provider (`NVIDIA_NEWS_MODEL=nvidia/nemotron-3-ultra-550b-a55b`). |
| `GEMINI_API_KEY` | For AI features | Primary provider for background news analysis (`GEMINI_NEWS_MODEL=gemini-3.5-flash-lite`) and interactive fallback (`GEMINI_MODEL=gemini-3.5-flash-lite`). |
| `NEWS_ANALYSIS_MODEL` | Optional | Groq fallback model for background news analysis (defaults to `GROQ_DEFAULT_MODEL`, e.g., `openai/gpt-oss-120b`). |
| `LOCAL_LLM_BASE_URL` / `LOCAL_LLM_MODEL` | Optional | Local OpenAI-compatible fallback server (e.g., Ollama); set `LLM_FORCE_LOCAL=true` to bypass cloud providers. |

### Market Data, News & Authentication

| Variable | Required | Description |
| --- | --- | --- |
| `EODHD_API_TOKEN` | Optional | Price-provider fallback for tickers unavailable on Yahoo Finance (e.g., `VLMR.CA`). |
| `NEWS_AGENT_API_TOKEN` | Optional | Bearer token protecting internal news analysis/indexing endpoints. |
| `NEWS_ANALYSIS_BATCH_LIMIT` / `NEWS_ANALYSIS_DELAY_SECONDS` | Optional | Batch size per scheduled news run (default `100`) and pacing pause in seconds between articles (default `2.0`). |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` / `GOOGLE_REDIRECT_URI` | Optional | Enables **"Continue with Google"** OAuth sign-in. |
| `ALLOW_NON_VALID_RECOMMENDATION_DATA` | Local only | Evaluates flagged, stale, or short-history snapshots (missing required scores still block `BUY`). |

---

## Market Data & Schedules

While running, APScheduler executes automated jobs on **Cairo time (`Africa/Cairo`)**:

| Schedule | Job | Behavior |
| --- | --- | --- |
| **15:45 Sun–Thu** | Market Data Ingestion | Fetches daily closes via **TradingView** -> official **EGX feed** fallback, verifies the past 7 days against **Yahoo Finance** (splits/dividends/gaps), and fills remaining gaps with **EODHD**. Records auto-detected EGX holidays when all primary providers confirm no trading session. |
| **16:30 Sun–Thu** | Monitoring Evaluation | Evaluates user alert rules immediately after daily prices and snapshots settle. |
| **19:00 Daily** | News Pipeline | Ingests Mubasher, Daily News Egypt, Arab Finance, EGX disclosures, and FRA news; analyzes pending articles; updates company signals and ChromaDB vectors. |

> **Note:** `GET /api/v1/market/overview` returns latest closes, daily changes, freshness status, and newest snapshots across the EGX30 universe, alongside an equal-weight universe index computed from stored closes (this is **not** the official EGX30 index).

---

## Project Structure

```text
finmind/
├── src/app/
│   ├── auth/                 # JWT auth, Google OAuth 2.0, roles
│   ├── investor/             # Arabic interview graph & versioned profiles
│   ├── market_data/          # Multi-provider ingestion, quality checks, calendar, scheduler
│   ├── technical_analysis/   # Indicators, family scores, regime, risk, snapshots
│   ├── recommendation/       # Deterministic gates, scoring, batch evaluation & audit
│   ├── explanation/          # Grounded explanation graph & read-only Stock Q&A
│   ├── news/                 # Source adapters, LLM analysis, signals, ChromaDB, scheduler
│   ├── agents/news_agent/    # Tool-calling "Ask News" agent
│   ├── monitoring/           # Alert rules, evaluators, cooldowns, scheduler
│   ├── orchestration/        # Unified assistant router & ticker resolver
│   ├── market/               # Market overview endpoints for the web app
│   ├── companies/            # EGX30 company reference data & seeding
│   ├── core/                 # Settings, DI, 4-provider LLM fallback routing
│   └── main.py               # FastAPI app & lifespan initialization
├── frontend/
│   └── src/
│       ├── api/              # HTTP client, TanStack Query hooks, generated OpenAPI types
│       ├── components/       # Navigation shell, charts, overlays, UI primitives
│       ├── pages/            # Auth, welcome, interview, home, recs, markets, news, assistant, alerts, profile, admin
│       ├── i18n/             # Bilingual localization (English / Arabic RTL)
│       └── styles/           # Editorial design tokens, light/dark themes & motion
├── alembic/                  # Database schema migrations
├── scripts/                  # Seeding, backfill, OpenAPI export, admin CLI tools
├── tests/                    # Backend unit, integration, and Playwright E2E tests
├── docs/                     # Product specs, implementation plan, user stories
├── Dockerfile                # Production backend image
└── docker-compose.yml        # Local stack (PostgreSQL + Backend + Nginx Frontend)
```

---

## Testing & CI

### Backend Suite

```bash
uv run pytest -q
```

### Frontend Checks

```bash
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

### Browser End-to-End Tests

Runs against a live, seeded server serving the built frontend:

```bash
FINMIND_E2E_URL=http://127.0.0.1:8000 uv run pytest tests/e2e -q
# Optional: PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome
```

Continuous integration runs automatically via GitHub Actions on [`.github/workflows/backend.yml`](.github/workflows/backend.yml) and [`.github/workflows/frontend.yml`](.github/workflows/frontend.yml).

---

## Operations & API Utilities

- **Regenerate frontend API types** after modifying FastAPI schemas:

  ```bash
  uv run python scripts/export_openapi.py
  cd frontend && npm run api:types
  ```

- **Batch recommendations:** `POST /api/v1/recommendations/batch` evaluates EGX30 tickers in one call and reuses identical prior audit rows so reloading the screen does not inflate the audit log.
- **Health probes:** `/health` reports process liveness and `/health/ready` verifies readiness (used by Docker Compose and container health checks).

# FinMind stabilization plan: phased bug hunt and fixes

## Context
The team merged 34 commits (PRs #38–#58): auth, Google sign-in, the React UI, the Explanation agent, the unified chat orchestrator, and fixes to recommendations and market data. Since the UI landed, the project has had many bugs. Latest `main` builds and passes 585 backend unit tests. But we've only confirmed that pieces work alone, not that the app works for a real user. Known problems so far:
- `pytest tests` fails during collection. `tests/orchestration/unit/test_router.py` has the same filename as `tests/recommendation/unit/test_router.py`, and the test folders have no `__init__.py`.
- Tests need `DATABASE_URL` set even for unit tests, so ~25 files fail to load on a fresh clone.
- `tests/market_data/unit/test_jobs.py::test_full_egx30_job_ranks_after_all_ticker_snapshots` fails. Its fake session has no `.scalar`, which the new `get_latest_stock_price` call in `src/app/market_data/jobs.py` needs.
- 48 tests that need a database haven't been run against a real Postgres.
- Local `.env` has no `JWT_SECRET_KEY` or `GROQ_API_KEY`, so the app may not even start locally.
- 18 Alembic migrations were heavily rewritten in `07a0159`, and nobody has checked that they apply to an empty database.

**Goal:** go through the project one area at a time. Find bugs by reading the code, running tests, and actually using each feature in the browser. Fix each bug with a test that catches it, so that by the end the whole user journey works.

**Working setup (decided):** branch `fix/stabilization`, created from `origin/main` at `4567b97` (local work is stashed as `stash@{0}`). Throwaway Postgres in Docker. The user adds `GROQ_API_KEY` to `.env`. Commit per phase, **no push**. Commits carry no Claude attribution, per memory.

## Same process for every phase
1. **Read**: review that area's backend and frontend code for logic errors, missing error handling, auth or ownership gaps, and mismatches with what the frontend expects.
2. **Test**: run that area's tests (unit and database-backed) against Docker Postgres.
3. **Use it**: run the app and walk through the area's screens in the browser pane (Vite dev server proxying to FastAPI). Check the console, network errors and server logs.
4. **Log**: add each finding to `docs/stabilization/findings.md` with phase, severity, symptom, root cause, and status.
5. **Fix**: fix the root cause, add a test that would have caught it, and rerun the full backend and frontend suites.
6. **Commit**: commit the phase (several commits if the fixes are unrelated), then stop for your review before the next phase.

Your own unmerged branch `fix/backend-completion` (7 commits) and `stash@{0}` are a source of fixes. In the matching phase, check each piece and bring it over only if main still needs it.

---

## Phase 0: Baseline and test setup
- Start Postgres 16 in Docker (e.g. `finmind-pg`, port 5433). Point `.env` and a `TEST_DATABASE_URL` at it. Add the missing keys (`JWT_SECRET_KEY`, `GROQ_API_KEY`, `NEWS_ANALYSIS_MODEL`) based on `.env.example`.
- Migrations: confirm there's one head (`alembic heads`). Run `upgrade head` on an empty database, then `downgrade base`, then upgrade again. Check that the ORM models match the migrated schema (an `alembic check` / autogenerate dry run should show no differences).
- Fix test collection: add `__init__.py` packages or set `--import-mode=importlib` in `[tool.pytest.ini_options]` in `pyproject.toml`. Have `tests/conftest.py` set a placeholder `DATABASE_URL` before `app` is imported. Set `asyncio_default_fixture_loop_scope`.
- Fix the fake session in the `test_jobs` test.
- Add a `.claude/launch.json` for the backend (`uv run uvicorn app.main:app`) and the frontend (`npm run dev`) so the app can be run in the browser pane.
- **Exit criteria:** a plain `uv run pytest` passes fully against Docker Postgres. The frontend `typecheck`, `lint`, `test` and `build` all pass. The app starts, `/health` is OK, and `/app/` loads.

## Phase 1: Core infrastructure
Files: `src/app/main.py` (lifespan, the 3 schedulers, static `/app` serving), `src/app/core/` (config, security, dependencies), `src/app/db/`, `src/app/api/` (middleware, rate limiting).
- Startup and shutdown should survive a missing key or an unreachable database or Groq: no crash on boot, and no scheduler left running at shutdown. Schedulers mustn't run twice when uvicorn reloads.
- Database session handling: commit/rollback, and no connections left open by background jobs.
- Rate limiter: where it's applied, what it keys on, and that it's safe behind a proxy.
- The `/app` single-page-app fallback should serve deep links like `/app/recs/123` correctly.
- Error response format: check all routers return errors in the same shape (compare with `fix/backend-completion` commit `731de94`).

## Phase 2: Authentication and accounts
Files: `src/app/auth/`, `src/app/core/security.py`, `src/app/monitoring/dependencies.py` (`get_current_user_id`), `frontend/src/pages/auth/`, `frontend/src/api/client.ts`.
- Register, log in, and use `/me` (get, update, delete). Deleting an account must also delete the user's data in every table: investor, recommendations, rules, alerts, chat threads.
- Google OAuth: state nonce cookie, `next` redirect safety, account linking. When Google isn't configured, the UI should fall back cleanly.
- Every non-public route requires auth, and each user only sees their own data. Script a check across all routes listed in `openapi.json`.
- Frontend: where the token is stored, behaviour on a 401 or expiry (log out and redirect), the sign-out bug Kareem fixed, and protected-route guards.

## Phase 3: Market data and technical analysis
Files: `src/app/market_data/` (fetchers, fallback to EODHD, jobs, scheduler, calendar), `scripts/backfill_market_data.py`, `src/app/technical_analysis/` (indicators, scoring, liquidity ranker, snapshot router), `src/app/market/`, `frontend/src/pages/markets/`.
- Backfill a few EGX30 tickers for real. Check Yahoo's `.CA` symbol handling, empty responses, and the new behaviour where a ticker with no stored prices loads its full history.
- Indicator and score maths on edge cases: short history, NaN or zero volume, and gaps from market holidays.
- Snapshot versioning by input hash and data-quality status.
- Market overview page and price charts: empty, loading and error states.

## Phase 4: Investor profile agent
Files: `src/app/investor/` (graph, extraction, assessment, memory, router), `frontend/src/pages/interview/`, `frontend/src/pages/profile/`.
- The full Arabic interview from start to confirmed profile. Resuming a session. Confirming twice (should return a 409 conflict). Editing constraints. Profile history and audit log.
- Reconcile the Groq extractors: keep Kareem's `GroqArabicExtractor` and add only what still has value from `stash@{0}` and commit `7933df3` (the provider switch, the restrictions question, the tests).
- Falling back to keyword rules when the LLM fails. Make sure raw messages are never logged.

## Phase 5: Recommendations
Files: `src/app/recommendation/` (inputs, decision, results, repository, router), `frontend/src/pages/recs/`.
- With a confirmed profile and real snapshots: single, batch, history, and detail views. Check the gate logic from `fb25871` against the spec in `docs/`. Compare with your own commits `e4be061` and `7a4d259` (rejecting malformed tickers with a 422).
- No profile, stale data, excluded sectors: each should give the right decision and a clear message in the UI.

## Phase 6: News pipeline and agent
Files: `src/app/news/` (sources, ingestion, analysis, signals, linking, tool_repository, router), `src/app/agents/news_agent/`, Chroma retrieval, `frontend/src/pages/news/`, `frontend/src/pages/News.tsx`.
- Ingest from each source and link articles to companies. Run analysis with Groq, aggregate signals, and index into Chroma.
- Endpoints: `/news/ask`, `/news/search`, `/news/recent`, company news. Check dates and citations.
- Note that the news router uses the `/news` prefix while everything else uses `/api/v1`. Decide whether that's intentional and keep the Vite proxy in step.
- Compare with your own commit `9ecac80` (full pipeline, read routes).

## Phase 7: Monitoring and alerts
Files: `src/app/monitoring/` (rules, evaluators, runner, dedup, scheduler, routers), `frontend/src/pages/alerts/`.
- Create, edit and delete rules. Run a cycle by hand. Check that duplicate alerts are suppressed, users can't see each other's alerts, and acknowledging works. Check the advisory lock that stops two cycles running at once.
- Compare with your own commit `377ddef` (immutable rule parameters, validation, severity).

## Phase 8: Explanation agent and unified chat
Files: `src/app/explanation/`, `src/app/orchestration/` (router_llm, service, ticker_resolver), `frontend/src/pages/Assistant.tsx`.
- Each intent the chat routes to (news, recommendation, stock Q&A, alert, follow-up) in Arabic and English. Ticker resolution, thread memory, a missing or other user's thread (should return 404), and the 503 when memory is unavailable.
- Answers must stick to supplied facts (no invented numbers) and include the disclaimer. `service.py` is 750 lines; review it for unhandled errors.

## Phase 9: Frontend-wide checks
Files: `frontend/src/api/` (client, endpoints, types, `schema.d.ts`), `frontend/src/components/`, `frontend/src/lib/`.
- Regenerate `openapi.json` with `scripts/export_openapi.py` and the types with `npm run api:types`. Fix every place where the frontend's types or paths no longer match the backend.
- Error, loading and empty states on every page. React Query cache invalidation after changes. Arabic right-to-left layout and number formatting. Admin page access control.

## Phase 10: End-to-end check and regression
- Walk the full journey in the browser: sign up → interview → confirm profile → markets → recommendations and their explanations → news → create an alert rule → monitoring cycle → chat → delete account.
- Run `tests/e2e/test_web_ui.py`. Then the full backend suite against Docker Postgres, all frontend checks, and a final update to the findings log with a summary.

---

## Verification (each phase)
- `uv run pytest` (full suite, Docker Postgres) and `npm run typecheck && npm run lint && npm test && npm run build` in `frontend/`.
- A live walk-through of that phase's screens in the browser pane, with no console errors, no unexpected 4xx/5xx responses, and clean server logs. Screenshot or network evidence goes into the phase summary.
- Every fixed bug has a new test that would have caught it, and the findings log shows its status.

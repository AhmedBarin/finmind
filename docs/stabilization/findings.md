# Stabilization findings log

Severity: **high** = broken feature, data risk or security; **medium** = wrong behaviour or a gap in the test setup; **low** = polish.
Status: **fixed** (with the commit), **open** (phase it's planned for), **wontfix** (with the reason).

## Phase 0: Baseline and test setup

| ID | Severity | Finding | Root cause | Status |
|----|----------|---------|------------|--------|
| P0-1 | high | `pytest tests` failed during collection, so no tests ran | 5 test filenames are used more than once (`test_router.py`, `test_api.py`, `test_contracts.py`, `test_graph.py`, `test_memory.py`) and the folders have no `__init__.py` | fixed: `--import-mode=importlib` in `pyproject.toml` |
| P0-2 | high | Database tests ran against the developer's `DATABASE_URL`, which could pollute or delete dev data | Tests use the app engine directly, with no separate test database | fixed: `tests/conftest.py` always uses `TEST_DATABASE_URL`, with a placeholder when it's missing |
| P0-3 | medium | ~25 test files failed to load on a fresh clone with no `.env` | `Settings` requires `DATABASE_URL` when `app` is imported | fixed: same conftest change |
| P0-4 | medium | `test_full_egx30_job_ranks_after_all_ticker_snapshots` failed | Test not updated for `fb25871` (new `get_latest_stock_price` lookup, new `include_non_valid` argument) | fixed: test updated, plus a new test that a ticker with no stored prices loads its full history |
| P0-5 | medium | `alembic check` found 3 differences between the models and the migrated schema | `Alert.uq_alert_daily` used `date_trunc` (not allowed in a Postgres index on a time-zone-aware column; the migration uses `CAST(... AT TIME ZONE 'UTC' AS date)`); `ix_egx_calendar_coverage_range` was missing from the model; redundant `unique=True` on the `MonitoringRuleState` primary key | fixed: models changed to match the migrations; `alembic check` is clean |
| P0-6 | low | `scripts/test_explanation_live.py` (a live script) was collected as a test | No `testpaths` setting | fixed: `testpaths = ["tests"]` |
| P0-7 | low | pytest-asyncio deprecation warning on every run | `asyncio_default_fixture_loop_scope` not set | fixed |

Checked in Phase 0: migrations go up, down to base, and up again on an empty Postgres 16 with one head. 656 backend tests pass (2 e2e tests skip because they need `FINMIND_E2E_URL`). The frontend type-check, lint, tests (16) and build pass. The app starts without `GROQ_API_KEY`; `/health`, `/app/` and its deep links work, and protected routes return 401.

## Phase 1: Core infrastructure

| ID | Severity | Finding | Root cause | Status |
|----|----------|---------|------------|--------|
| P1-1 | high | A rejected request echoed the submitted values back, e.g. a too-short password in the 422 from `/api/v1/auth/register` (`"input":"Sh0rt!"`); the same applies to investor-profile fields | FastAPI's default validation handler includes `input` in each error | fixed: one error handler lists only `loc`, `msg`, `type` |
| P1-2 | medium | Error responses had different shapes: `{"detail"}` for HTTP and validation errors, `{"detail","trace_id"}` for 500s, and no `X-Trace-ID` header on 500s | Only unhandled errors had a custom handler | fixed: every error is `{"detail", "error": {"code","message"}, "trace_id"}`; `detail` is unchanged, so the web app keeps working |
| P1-3 | medium | Monitoring ran at 15:30 Cairo time, the same minute as the market-data refresh, so alerts could be evaluated against the previous day's prices | Both cron jobs used 15:30 | fixed: monitoring runs at 16:30 (Sun–Thu) |
| P1-4 | medium | If a later startup step failed, schedulers that had already started were left running | Scheduler `stop_*` calls only ran in the `finally` around `yield` | fixed: each start registers its stop on the lifespan exit stack |
| P1-5 | low | Any client `X-Trace-ID` (any length or characters) was copied into logs and response headers | No validation | fixed: only `[A-Za-z0-9._-]{1,64}` is kept, anything else gets a new UUID |
| P1-6 | low | The per-IP rate limiter never forgot a client, so its table grew with every new IP | Empty entries were never removed | fixed: idle entries are swept once 10,000 clients are tracked |
| O-1 | medium | No backend CI | | fixed: `.github/workflows/backend.yml` runs migrations up/down/up, `alembic check` and pytest against Postgres 16 |
| O-2 | medium | `/health` didn't check the database | | fixed: new `/health/ready` checks the database (503 when it's down) and reports scheduler and AI setup; `/health` stays a liveness check |
| O-3 | medium | Tests loaded the real `.env` (root settings and `tests/investor/conftest.py` via `load_dotenv`) | | fixed: tests set `FINMIND_ENV_FILE=""` and clear external-service keys; the investor `load_dotenv` is removed |

Reviewed and fine: the `/app` SPA fallback (deep links, `..` traversal and missing assets are already covered by `tests/test_web_app.py`); DB sessions are closed by `async with` in both session dependencies; schedulers guard against double start, and uvicorn reload starts a new process.

Noted, not changed: the rate limiter keys on `request.client.host`, which is correct behind a proxy only if uvicorn runs with `--proxy-headers` and trusted `--forwarded-allow-ips`; it's per process, so several workers each keep their own count.

Checked in Phase 1: 668 backend tests pass (2 e2e skips). Live: `/health/ready` is 200 with the database up and all three schedulers running, a short password gets a 422 without being echoed, `/app/recs/123` serves the app, and the console and server logs are clean.

## Open items for later phases

| ID | Severity | Finding | Phase |
|----|----------|---------|-------|
| O-4 | low | The news router is mounted at `/news` while every other router uses `/api/v1/...` | 6 |
| O-5 | low | The login page hero shows hard-coded tickers and prices (COMI 124.25, etc.); confirm it's meant as decoration | 9 |
| O-6 | low | `/favicon.ico` returns 404 | 9 |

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

## Phase 2: Authentication and accounts

| ID | Severity | Finding | Root cause | Status |
|----|----------|---------|------------|--------|
| P2-1 | high | The monitoring admin routes had no authentication: anyone could start a monitoring run (`POST /api/v1/monitoring/admin/run` → 202) and list run history | The admin router had no auth dependency (found by calling every route in `openapi.json` without credentials) | fixed: `require_admin` (signed in, `role = admin`); 401 when signed out, 403 for investors. `scripts/set_user_role.py` grants the role |
| P2-2 | high | A deleted (or deactivated) account's token kept working until it expired: it could list and create monitoring rules, leaving rows with no owner that the scheduler would still evaluate | `get_current_user_id` trusted the token's `sub` without checking the user still exists | fixed: token users must exist and be active (401 otherwise); `/me` now returns 401 instead of 404 for a deleted account, so the web app signs out |
| P2-3 | high | Deleting an account left the user's chat history and interview transcripts in the LangGraph checkpoint tables | Only `explanation:<user>:` threads were deleted; chat threads are `chat:<user>:` and interview threads are keyed by session ID only | fixed: also deletes `chat:` threads and interview threads whose stored state has the user's ID; checked live (8 checkpoint rows → 0) |
| P2-4 | medium | Signing up with a password over 72 bytes (e.g. 37+ Arabic characters) returned 500, and logging in with one crashed too | bcrypt 5 raises on input over 72 bytes; the schema allowed 128 characters | fixed: sign-up returns 422 with a clear message; login treats it as a wrong password |
| P2-5 | medium | Emails were case-sensitive: `Ali@x.com` and `ali@x.com` could both register, and signing in with different capitals failed | Emails were stored and matched exactly as typed (Google sign-in already lower-cased) | fixed: emails are lower-cased on sign-up and login; login also finds older mixed-case rows |
| P2-6 | low | A full name over 100 characters at sign-up returned 500 | No length limit in the schema; the column is 100 characters | fixed: 422 |
| P2-7 | low | Two simultaneous sign-ups with the same email could return 500 | The unique-constraint error wasn't handled | fixed: 409 |
| P2-8 | low | A signed token without a `sub` (e.g. the Google sign-in state token) sent to `/me` returned 500 | `UUID(payload["sub"])` errors weren't handled | fixed: 401 |

Reviewed and fine: Google sign-in (state nonce in an HttpOnly cookie, `next` limited to `/app` paths, verified email required, linking drops an unverified local password); the web app signs out on any 401 and clears its cache; the token is kept in local or session storage depending on "Keep me signed in".

Checked in Phase 2: 679 backend tests pass (2 e2e skips). Every route in `openapi.json` called without credentials: only auth, health and (before the fix) monitoring admin answered without 401. Live in the browser: create account, sign out, sign in with different capitals, delete account; the old token then gets 401 on `/me` and on monitoring, and the app returns to the login page.

## Open items for later phases

| ID | Severity | Finding | Phase |
|----|----------|---------|-------|
| O-4 | low | The news router is mounted at `/news` while every other router uses `/api/v1/...` | 6 |
| O-5 | low | The login page hero shows hard-coded tickers and prices (COMI 124.25, etc.); confirm it's meant as decoration | 9 |
| O-6 | low | `/favicon.ico` returns 404 | 9 |
| O-7 | low | News routes (`require_news_agent_auth`) accept any valid token without checking the account still exists | 6 |
| O-8 | low | When Google sign-in isn't configured, the login page tells end users to edit `.env` and restart the backend | 9 |

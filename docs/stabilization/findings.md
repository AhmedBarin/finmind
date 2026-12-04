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

## Open items for later phases

| ID | Severity | Finding | Phase |
|----|----------|---------|-------|
| O-1 | medium | No backend CI workflow; only `.github/workflows/frontend.yml` exists | 1 |
| O-2 | medium | `/health` returns ok without checking the database | 1 |
| O-3 | medium | Tests load the real `.env`, so a developer's `GROQ_API_KEY` etc. could reach tests that assume no keys | 1 |
| O-4 | low | The news router is mounted at `/news` while every other router uses `/api/v1/...` | 6 |
| O-5 | low | The login page hero shows hard-coded tickers and prices (COMI 124.25, etc.); confirm it's meant as decoration | 9 |
| O-6 | low | `/favicon.ico` returns 404 | 9 |

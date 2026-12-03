import httpx
import pytest

import app.main as main
from app.main import app


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>FinMind Workspace</title>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    monkeypatch.setattr(main, "_FRONTEND_DIST", tmp_path)
    return tmp_path


async def _get(path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path)


@pytest.mark.asyncio
async def test_root_redirects_to_web_app() -> None:
    response = await _get("/")
    assert response.status_code == 307
    assert response.headers["location"] == "/app/"


@pytest.mark.asyncio
async def test_serves_index_assets_and_spa_fallback(dist) -> None:
    assert "FinMind Workspace" in (await _get("/app/")).text
    assert (await _get("/app/assets/app.js")).text == "console.log(1)"
    # Client-side routes fall back to index.html.
    deep = await _get("/app/markets/COMI/snapshots")
    assert deep.status_code == 200 and "FinMind Workspace" in deep.text
    assert (await _get("/app/assets/missing.js")).status_code == 404


@pytest.mark.asyncio
async def test_does_not_serve_files_outside_dist(dist) -> None:
    (dist.parent / "secret.txt").write_text("nope")
    response = await _get("/app/..%2Fsecret.txt")
    assert "nope" not in response.text


@pytest.mark.asyncio
async def test_explains_when_frontend_is_not_built(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main, "_FRONTEND_DIST", tmp_path / "missing")
    response = await _get("/app/")
    assert response.status_code == 503
    assert "npm run build" in response.text

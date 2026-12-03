import httpx
import pytest

from app.main import app


@pytest.mark.asyncio
async def test_root_redirects_to_web_app() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/")
    assert response.status_code == 307
    assert response.headers["location"] == "/app/"


@pytest.mark.asyncio
async def test_web_app_serves_index_and_scripts() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        index = await client.get("/app/")
        script = await client.get("/app/js/main.js")
    assert index.status_code == 200
    assert "FinMind Workspace" in index.text
    assert script.status_code == 200

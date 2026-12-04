import logging
import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from app.api.error_handlers import safe_unhandled_error
from app.api.middleware import TraceIdMiddleware
from app.auth.router import router as auth_router
from app.core.config import settings
from app.core.dependencies import get_news_retrieval_tools
from app.core.security import jwt_secret_problem
from app.db.session import engine
from app.explanation.evidence import NewsToolsEvidenceBackend
from app.explanation.llm import GroqStructuredLLMClient
from app.explanation.router import router as explanation_router
from app.explanation.service import PreparedExplanationService
from app.investor.checkpointer import open_postgres_checkpointer
from app.investor.graph import build_interview_graph
from app.investor.llm_extraction import build_default_extractor
from app.investor.router import router as investor_router
from app.market.router import router as market_router
from app.market_data.scheduler import (
    start_market_data_scheduler,
    stop_market_data_scheduler,
)
from app.monitoring.routers import monitoring_router
from app.orchestration.router import router as chat_router
from app.orchestration.service import UnifiedCopilotService
from app.monitoring.scheduler import (
    start_monitoring_scheduler,
    stop_monitoring_scheduler,
)
from app.news.router import router as news_router
from app.news.scheduler import start_scheduler, stop_scheduler
from app.recommendation.router import router as recommendation_router
from app.technical_analysis.router import router as technical_router
from app.technical_analysis.config import EGX30_TICKERS

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    jwt_problem = jwt_secret_problem()
    if jwt_problem is not None:
        raise RuntimeError(f"Refusing to start: {jwt_problem}")
    async with AsyncExitStack() as stack:
        checkpointer = await stack.enter_async_context(
            open_postgres_checkpointer(settings.database_url, setup=True)
        )
        app.state.investor_graph = build_interview_graph(
            checkpointer=checkpointer,
            extractor=build_default_extractor(
                groq_api_key=settings.groq_api_key,
                groq_model=settings.groq_default_model,
                ollama_base_url=settings.ollama_base_url,
                model=settings.investor_llm_model,
                timeout_seconds=settings.investor_llm_timeout_seconds,
                think=settings.investor_llm_think,
                num_ctx=settings.investor_llm_num_ctx,
            ),
        )
        app.state.orchestrator_checkpointer = checkpointer
        if (
            settings.groq_api_key is not None
            and settings.groq_api_key.get_secret_value().strip()
        ):
            app.state.explanation_core_service = PreparedExplanationService(
                llm=GroqStructuredLLMClient.from_settings(settings),
                evidence_retriever=NewsToolsEvidenceBackend(get_news_retrieval_tools()),
                checkpointer=checkpointer,
            )
        else:
            logger.warning("Explanation service disabled: GROQ_API_KEY is not set")
            app.state.explanation_core_service = None
        app.state.chat_orchestrator = UnifiedCopilotService(
            checkpointer=checkpointer,
            explanation_service=app.state.explanation_core_service,
        )
        start_scheduler()
        start_monitoring_scheduler()
        start_market_data_scheduler(EGX30_TICKERS)
        try:
            yield
        finally:
            stop_market_data_scheduler()
            stop_monitoring_scheduler()
            stop_scheduler()
            await engine.dispose()


app = FastAPI(
    title="FinMind API",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TraceIdMiddleware)
app.add_exception_handler(Exception, safe_unhandled_error)

app.include_router(auth_router)
app.include_router(news_router)
app.include_router(
    monitoring_router,
    prefix="/api/v1/monitoring",
    tags=["monitoring"],
)
app.include_router(technical_router)
app.include_router(investor_router)
app.include_router(recommendation_router)
app.include_router(explanation_router)
app.include_router(chat_router)
app.include_router(market_router)


# React web app (frontend/). Build it with `npm run build` in frontend/; set
# FRONTEND_DIST to serve a build from elsewhere.
_FRONTEND_DIST = Path(
    os.environ.get("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend" / "dist")
)
_FRONTEND_MISSING = HTMLResponse(
    "<h1>FinMind web app is not built</h1>"
    "<p>Run <code>npm install &amp;&amp; npm run build</code> in <code>frontend/</code>, "
    "or <code>npm run dev</code> there for development.</p>",
    status_code=503,
)


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    """Open the FinMind web app."""
    return RedirectResponse(url="/app/")


@app.get("/app", include_in_schema=False)
@app.get("/app/{path:path}", include_in_schema=False)
async def web_app(path: str = "") -> Response:
    """Serve the built single-page app; unknown paths fall back to index.html."""
    root_dir = _FRONTEND_DIST.resolve()
    index = root_dir / "index.html"
    if not index.is_file():
        return _FRONTEND_MISSING
    candidate = (root_dir / path).resolve()
    if path and candidate.is_file() and candidate.is_relative_to(root_dir):
        return FileResponse(candidate)
    if path.startswith("assets/"):
        return Response(status_code=404)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


_INVESTOR_CHAT_PAGE = Path(__file__).parent / "investor" / "static" / "chat.html"


@app.get("/investor/chat", include_in_schema=False)
async def investor_chat_page() -> FileResponse:
    """Developer chat page for trying the Investor Agent interview."""
    return FileResponse(_INVESTOR_CHAT_PAGE, media_type="text/html")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

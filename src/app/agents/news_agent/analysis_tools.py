"""Agent-facing wrapper around the existing validated LLM analysis service."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.news_agent.analysis_schemas import (
    AnalysisTaskMode,
    StructuredAnalysisData,
    StructuredAnalysisItem,
    StructuredAnalysisRequest,
    StructuredAnalysisResponse,
)
from app.news.analysis_service import NewsAnalysisService
from app.news.groq_client import GroqAnalysisError
from app.news.models import NewsAnalysis, NewsArticle
from app.news.schemas import NewsAnalysisRead


class NewsAnalysisTools:
    def __init__(self, service: NewsAnalysisService) -> None:
        self.service = service

    async def structured_news_analysis(
        self,
        session: AsyncSession,
        request: StructuredAnalysisRequest,
    ) -> StructuredAnalysisResponse:
        items: list[StructuredAnalysisItem] = []
        limitations: list[str] = []
        succeeded = 0
        if request.permitted_text is not None:
            try:
                result = await self.service.model_client.analyze(
                    article_fields={"permitted_text": request.permitted_text},
                    language="unknown",
                    company_context=None,
                    published_at=None,
                )
                items.append(
                    StructuredAnalysisItem(
                        article_id=None, status="ok", analysis=result
                    )
                )
                succeeded = 1
            except (ValueError, GroqAnalysisError) as exc:
                items.append(
                    StructuredAnalysisItem(
                        article_id=None, status="failed", error=str(exc)
                    )
                )
        for article_id in request.article_ids:
            try:
                result = await self.service.analyze_article(
                    session, article_id=article_id, company_id=request.company_id
                )
                items.append(
                    StructuredAnalysisItem(
                        article_id=article_id,
                        status="ok",
                        analysis=NewsAnalysisRead.model_validate(result),
                    )
                )
                succeeded += 1
            except LookupError as exc:
                items.append(
                    StructuredAnalysisItem(
                        article_id=article_id, status="not_found", error=str(exc)
                    )
                )
            except ValueError as exc:
                items.append(
                    StructuredAnalysisItem(
                        article_id=article_id, status="invalid_request", error=str(exc)
                    )
                )
            except GroqAnalysisError as exc:
                items.append(
                    StructuredAnalysisItem(
                        article_id=article_id, status="unavailable", error=str(exc)
                    )
                )

        if request.task_mode != "classify":
            limitations.append(
                "The current persisted contract returns one validated evidence-backed analysis; "
                f"task mode '{request.task_mode.value}' does not change the classification schema."
            )
        if succeeded:
            await session.commit()
        statuses = {item.status for item in items}
        overall = (
            "ok" if succeeded == len(items) else "partial" if succeeded else "failed"
        )
        return StructuredAnalysisResponse(
            status=overall,
            data=StructuredAnalysisData(
                task_mode=request.task_mode, items=items, limitations=limitations
            ),
            warnings=limitations,
            errors=[item.error for item in items if item.error],
            trace_id=uuid4(),
            generated_at=datetime.now(UTC).isoformat(),
        )


async def read_stored_analysis(
    session: AsyncSession, article_id: UUID
) -> StructuredAnalysisResponse:
    """The agent's analysis tool: stored analyses only, never a new Groq call.

    The daily pipeline analyses new articles. Letting the agent analyse on
    demand meant any signed-in user's question could spend the shared Groq
    quota and overwrite stored analyses, which the analysis routes reserve for
    admins.
    """
    if await session.get(NewsArticle, article_id) is None:
        items = [
            StructuredAnalysisItem(
                article_id=article_id, status="not_found", error="News article not found"
            )
        ]
    else:
        rows = await session.scalars(
            select(NewsAnalysis)
            .where(NewsAnalysis.article_id == article_id)
            .order_by(NewsAnalysis.analyzed_at.desc(), NewsAnalysis.created_at.desc())
        )
        latest: dict[UUID | None, NewsAnalysis] = {}
        for row in rows:
            latest.setdefault(row.company_id, row)
        items = [
            StructuredAnalysisItem(
                article_id=article_id,
                status="ok",
                analysis=NewsAnalysisRead.model_validate(row),
            )
            for row in latest.values()
        ] or [
            StructuredAnalysisItem(
                article_id=article_id,
                status="not_analyzed",
                error="This article has not been analysed yet.",
            )
        ]
    ok = any(item.status == "ok" for item in items)
    return StructuredAnalysisResponse(
        status="ok" if ok else items[0].status,
        data=StructuredAnalysisData(task_mode=AnalysisTaskMode.CLASSIFY, items=items),
        errors=[item.error for item in items if item.error],
        trace_id=uuid4(),
        generated_at=datetime.now(UTC).isoformat(),
    )

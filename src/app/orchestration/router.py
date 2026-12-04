from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.middleware import check_news_agent_rate_limit
from app.core.dependencies import get_db_session
from app.monitoring.dependencies import get_current_user_id
from app.orchestration.schemas import ChatHistoryResponse, ChatRequest, ChatResponse, ChatTurn
from app.orchestration.service import ConversationMemoryUnavailable, UnifiedCopilotService


router = APIRouter(
    prefix="/api/v1/chat",
    tags=["copilot"],
    dependencies=[Depends(check_news_agent_rate_limit)],
)
UserId = Annotated[UUID, Depends(get_current_user_id)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


def get_orchestrator(request: Request) -> UnifiedCopilotService:
    service = getattr(request.app.state, "chat_orchestrator", None)
    if service is None:
        service = UnifiedCopilotService(checkpointer=getattr(request.app.state, "orchestrator_checkpointer", None))
        request.app.state.chat_orchestrator = service
    return service


@router.post("", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    user_id: UserId,
    session: SessionDep,
    service: UnifiedCopilotService = Depends(get_orchestrator),
) -> ChatResponse:
    try:
        return await service.chat(body, user_id=user_id, session=session)
    except ConversationMemoryUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/threads/{thread_id}", response_model=ChatHistoryResponse)
async def chat_history(
    thread_id: str,
    user_id: UserId,
    service: UnifiedCopilotService = Depends(get_orchestrator),
) -> ChatHistoryResponse:
    turns = await service.history(user_id=user_id, thread_id=thread_id)
    if not turns:
        raise HTTPException(status_code=404, detail="Chat thread not found")
    return ChatHistoryResponse(thread_id=thread_id, turns=turns)


"""Phase 4 regression: a double-clicked confirm must not 500 or make two versions.

Both requests read the session as unconfirmed, then both inserted an active
profile; the second hit ``uq_user_active_profile`` and returned 500.
"""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select

from app.db.session import SessionLocal, engine
from app.investor import service
from app.investor.checkpointer import create_memory_checkpointer
from app.investor.graph import build_interview_graph, run_interview_turn
from app.investor.models import InvestorProfile, ProfileAuditLog
from app.investor.schemas import SessionConfirmRequest

_ANSWERS = [
    "هدفي تنمية رأس المال",
    "متوسط الأجل",
    "الأموال فائضة وأتحمل تقلبات معقولة",
    "خبرتي متوسطة",
    "لا يوجد",
]


async def _confirm(graph, user_id: UUID, session_id: UUID):
    async with SessionLocal() as db:
        try:
            return await service.confirm_session_profile(
                graph, db, user_id=user_id,
                request=SessionConfirmRequest(session_id=session_id),
            )
        except service.InvestorServiceError as exc:
            return exc


@pytest.mark.asyncio
async def test_concurrent_confirms_create_one_profile_and_one_409() -> None:
    graph = build_interview_graph(checkpointer=create_memory_checkpointer())
    user_id, session_id = uuid4(), uuid4()
    for answer in _ANSWERS:
        turn = await run_interview_turn(
            graph, user_id=user_id, session_id=session_id, message=answer
        )
    assert turn.summary_card is not None

    try:
        results = await asyncio.gather(
            *(_confirm(graph, user_id, session_id) for _ in range(3))
        )
        errors = [r for r in results if isinstance(r, Exception)]
        successes = [r for r in results if not isinstance(r, Exception)]
        assert len(successes) == 1
        assert len(errors) == 2
        assert all(isinstance(e, service.SessionAlreadyConfirmedError) for e in errors)

        async with SessionLocal() as db:
            versions = (
                await db.execute(
                    select(InvestorProfile.profile_version).where(
                        InvestorProfile.user_id == user_id
                    )
                )
            ).scalars().all()
        assert versions == [1]
    finally:
        async with SessionLocal() as db:
            await db.execute(delete(ProfileAuditLog).where(ProfileAuditLog.user_id == user_id))
            await db.execute(delete(InvestorProfile).where(InvestorProfile.user_id == user_id))
            await db.commit()
        await engine.dispose()

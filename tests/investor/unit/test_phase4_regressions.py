"""Phase 4 regressions: sector validation, confirm rollback, risk prompt."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.companies.catalog import EGX_COMPANY_SECTORS
from app.investor import repository, service
from app.investor.checkpointer import create_memory_checkpointer
from app.investor.extraction import SECTOR_KEYWORDS
from app.investor.graph import build_interview_graph, get_session_values, run_interview_turn
from app.investor.llm_extraction import INVESTOR_AGENT_SYSTEM_PROMPT_AR
from app.investor.schemas import (
    CANONICAL_SECTORS,
    ConstraintsUpdateRequest,
    ProfileOverrides,
    SessionConfirmRequest,
)


def test_sector_vocabularies_agree() -> None:
    assert set(SECTOR_KEYWORDS) == set(CANONICAL_SECTORS)
    assert set(EGX_COMPANY_SECTORS.values()) <= set(CANONICAL_SECTORS)


@pytest.mark.parametrize("model", [ConstraintsUpdateRequest, ProfileOverrides])
def test_unknown_sector_is_rejected(model) -> None:
    with pytest.raises(ValidationError, match="Unknown sector"):
        model(preferred_sectors=["Bank"])
    with pytest.raises(ValidationError, match="Unknown sector"):
        model(excluded_sectors=["NotASector"])


@pytest.mark.parametrize("model", [ConstraintsUpdateRequest, ProfileOverrides])
def test_sector_case_is_canonicalised(model) -> None:
    parsed = model(excluded_sectors=[" banks ", "BANKS", "real estate"])
    assert parsed.excluded_sectors == ["Banks", "Real Estate"]


@pytest.mark.asyncio
async def test_failed_commit_reopens_the_session_for_another_confirm(monkeypatch) -> None:
    graph = build_interview_graph(checkpointer=create_memory_checkpointer())
    user_id, session_id = uuid4(), uuid4()
    for answer in [
        "هدفي تنمية رأس المال", "متوسط الأجل",
        "الأموال فائضة وأتحمل تقلبات معقولة", "خبرتي متوسطة", "لا يوجد",
    ]:
        await run_interview_turn(graph, user_id=user_id, session_id=session_id, message=answer)

    profile = AsyncMock()
    monkeypatch.setattr(repository, "confirm_and_activate_profile", AsyncMock(return_value=profile))
    monkeypatch.setattr(service.InvestorProfilePayload, "model_validate", lambda _p: AsyncMock())
    db = AsyncMock()
    db.commit.side_effect = RuntimeError("connection lost")

    with pytest.raises(RuntimeError):
        await service.confirm_session_profile(
            graph, db, user_id=user_id, request=SessionConfirmRequest(session_id=session_id)
        )
    values = await get_session_values(graph, session_id)
    assert values["is_confirmed"] is False
    assert values["summary_card_ar"] is not None


def test_risk_prompt_treats_holding_as_moderate_and_prefers_lower_level() -> None:
    # Groq read "I'll wait, I won't sell" as aggressive and "spare money" as a
    # large surplus, raising the profile one level (Phase 4 live walk-through).
    assert "الانتظار وعدم البيع وحده يعني moderate" in INVESTOR_AGENT_SYSTEM_PROMPT_AR
    assert "اختر المستوى الأقل" in INVESTOR_AGENT_SYSTEM_PROMPT_AR

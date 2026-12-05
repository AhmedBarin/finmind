"""Who may call the news routes.

``require_news_agent_auth`` accepts the shared service token or any signed
FinMind JWT. These dependencies add the account checks on top of it:

* :func:`require_news_caller` - the service token, or a JWT whose account still
  exists and is active (a deleted account's token stops working).
* :func:`require_news_operator` - the service token or an admin account. Used
  by routes that run Groq analysis and write to the database.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.security import require_news_agent_auth
from app.db.session import get_session
from app.monitoring.dependencies import ADMIN_ROLE, require_active_user

NEWS_SERVICE_CLIENT = "news-agent-client"


def _user_id(caller: str) -> UUID:
    try:
        return UUID(str(caller))
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid token payload") from exc


async def require_news_caller(
    caller: str = Depends(require_news_agent_auth),
    session: AsyncSession = Depends(get_session),
) -> str:
    if caller == NEWS_SERVICE_CLIENT:
        return caller
    await require_active_user(session, _user_id(caller))
    return caller


async def require_news_operator(
    caller: str = Depends(require_news_caller),
    session: AsyncSession = Depends(get_session),
) -> str:
    if caller == NEWS_SERVICE_CLIENT:
        return caller
    user = await session.get(User, _user_id(caller))
    if user is None or user.role != ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Admin access required")
    return caller

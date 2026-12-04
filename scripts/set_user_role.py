"""Set a FinMind user's role, e.g. to open the Admin area.

Usage, from the repository root::

    uv run python scripts/set_user_role.py someone@example.com admin
    uv run python scripts/set_user_role.py someone@example.com investor
"""

from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import func, select

from app.auth.models import User
from app.db.session import SessionLocal, engine

ROLES = ("investor", "admin")


async def set_role(email: str, role: str) -> int:
    async with SessionLocal() as session:
        user = (
            await session.execute(
                select(User).where(func.lower(User.email) == email.strip().lower())
            )
        ).scalars().first()
        if user is None:
            print(f"No user with email {email}")
            return 1
        user.role = role
        await session.commit()
        print(f"{user.email} is now {role}")
    await engine.dispose()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("email")
    parser.add_argument("role", choices=ROLES)
    args = parser.parse_args()
    return asyncio.run(set_role(args.email, args.role))


if __name__ == "__main__":
    raise SystemExit(main())

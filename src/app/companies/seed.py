import asyncio
from datetime import UTC, datetime

from sqlalchemy import select

from app.companies.catalog import (
    EGX_COMPANY_ALIAS_TEXTS,
    EGX_COMPANY_ARABIC_NAMES,
    EGX_COMPANY_SECTORS,
    all_seed_companies,
)
from app.companies.models import Company, CompanyAlias
from app.db.session import SessionLocal, engine
from app.news.linking import normalize_company_text


async def seed_companies() -> tuple[int, int]:
    """Create or update EGX companies (name and sector) and their aliases."""
    companies_added = 0
    aliases_added = 0

    async with SessionLocal() as session, session.begin():
        for ticker, name_en in all_seed_companies().items():
            sector = EGX_COMPANY_SECTORS.get(ticker)
            company = await session.scalar(
                select(Company).where(
                    Company.exchange == "EGX",
                    Company.ticker == ticker,
                )
            )

            if company is None:
                company = Company(
                    exchange="EGX",
                    ticker=ticker,
                    name_en=name_en,
                    name_ar=EGX_COMPANY_ARABIC_NAMES.get(ticker),
                    sector=sector,
                    is_active=True,
                )
                session.add(company)
                await session.flush()
                companies_added += 1
            else:
                if company.name_en != name_en:
                    company.name_en = name_en
                if sector is not None and company.sector != sector:
                    company.sector = sector
                arabic_name = EGX_COMPANY_ARABIC_NAMES.get(ticker)
                if arabic_name and company.name_ar != arabic_name:
                    company.name_ar = arabic_name

            aliases = [
                (ticker, "und", "ticker"),
                (name_en, "en", "short_name"),
            ]
            if ticker in EGX_COMPANY_ARABIC_NAMES:
                aliases.append((EGX_COMPANY_ARABIC_NAMES[ticker], "ar", "legal_name"))
            aliases.extend(
                (alias, "ar", "other")
                for alias in EGX_COMPANY_ALIAS_TEXTS.get(ticker, ())
            )

            for alias_text, language, alias_type in aliases:
                alias_normalized = normalize_company_text(alias_text)

                existing_alias = await session.scalar(
                    select(CompanyAlias).where(
                        CompanyAlias.company_id == company.id,
                        CompanyAlias.alias_normalized == alias_normalized,
                    )
                )

                if existing_alias is not None:
                    continue

                session.add(
                    CompanyAlias(
                        company_id=company.id,
                        alias_text=alias_text,
                        alias_normalized=alias_normalized,
                        language=language,
                        alias_type=alias_type,
                        verification_status="verified",
                        verified_at=datetime.now(UTC),
                    )
                )
                aliases_added += 1

    return companies_added, aliases_added


async def main() -> None:
    try:
        companies_added, aliases_added = await seed_companies()
        print(f"New companies added: {companies_added}")
        print(f"New aliases added: {aliases_added}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

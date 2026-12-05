from __future__ import annotations

import re
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies.catalog import (
    EGX_COMPANY_ALIAS_TEXTS,
    EGX_COMPANY_ARABIC_NAMES,
    all_seed_companies,
)
from app.companies.models import Company, CompanyAlias
from app.news.linking import normalize_company_text


def to_base_ticker(ticker: str) -> str:
    """Return canonical EGX base ticker without ``.CA`` (e.g. ``COMI``)."""
    return ticker.strip().upper().removesuffix(".CA")


def to_market_ticker(ticker: str) -> str:
    """Return EGX market-data ticker with ``.CA`` (e.g. ``COMI.CA``)."""
    base = to_base_ticker(ticker)
    return f"{base}.CA" if base else ""


@lru_cache(maxsize=1)
def _catalog_lookup() -> tuple[dict[str, str], list[tuple[str, str]]]:
    """Build exact normalized lookup and (normalized_alias, base_ticker) pairs."""
    exact: dict[str, str] = {}
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def register(alias: str | None, ticker: str) -> None:
        if not alias:
            return
        norm = normalize_company_text(alias)
        if not norm:
            return
        exact.setdefault(norm, ticker)
        key = (norm, ticker)
        if key not in seen:
            seen.add(key)
            pairs.append(key)

    for ticker, name_en in all_seed_companies().items():
        base = to_base_ticker(ticker)
        register(base, base)
        register(f"{base}.CA", base)
        register(name_en, base)
        register(EGX_COMPANY_ARABIC_NAMES.get(base), base)
        for alias in EGX_COMPANY_ALIAS_TEXTS.get(base, ()):
            register(alias, base)

    # Longest aliases first so specific names win before shorter tokens.
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    return exact, pairs


def canonicalize_ticker(value: str) -> str | None:
    """Map a ticker or known company alias (e.g. ``CIB``, ``TMG``, ``COMI.CA``) to its canonical base ticker."""
    if not value or not value.strip():
        return None
    exact, _ = _catalog_lookup()
    cleaned = to_base_ticker(value)
    if cleaned in all_seed_companies():
        return cleaned
    norm = normalize_company_text(value)
    if norm in exact:
        return exact[norm]
    return None


# Aliases that are also everyday English words: Telecom Egypt's brand WE and
# Eastern Company's ticker EAST. They count only when written in capitals, so
# "what do we know" or "the Middle East" doesn't pick a stock.
_COMMON_WORD_ALIASES = frozenset({"we", "east"})


def _alias_matches_text(alias_norm: str, normalized_text: str, raw_text: str | None = None) -> bool:
    if not alias_norm or not normalized_text:
        return False
    if alias_norm in _COMMON_WORD_ALIASES:
        return raw_text is not None and re.search(
            rf"(?<![A-Za-z0-9]){alias_norm.upper()}(?![A-Za-z0-9])", raw_text
        ) is not None
    # For short ASCII tokens (like "we", "cib", "tmg"), require word boundaries
    # so they don't match inside unrelated English words.
    if alias_norm.isascii() and len(alias_norm) <= 4:
        return re.search(rf"(?<![a-z0-9]){re.escape(alias_norm)}(?![a-z0-9])", normalized_text) is not None
    return alias_norm in normalized_text


class TickerResolver:
    """Resolve English/Arabic aliases against the canonical company tables + static catalog."""

    async def resolve(
        self,
        session: AsyncSession | None,
        text: str,
        *,
        active_tickers: list[str] | None = None,
    ) -> list[str]:
        normalized = normalize_company_text(text)
        candidates = {
            to_base_ticker(value)
            for value in re.findall(r"[A-Za-z][A-Za-z0-9.]{1,15}", text)
            if to_base_ticker(value).casefold() not in _COMMON_WORD_ALIASES
            or value.removesuffix(".CA").isupper()
        }
        found: list[str] = []

        if session is not None:
            try:
                rows = await session.execute(
                    select(Company.ticker, Company.name_en, Company.name_ar, CompanyAlias.alias_text)
                    .join(CompanyAlias, CompanyAlias.company_id == Company.id, isouter=True)
                    .where(Company.is_active.is_(True))
                )
                for ticker, name_en, name_ar, alias in rows.all():
                    base = to_base_ticker(ticker)
                    values = [base, name_en, name_ar, alias]
                    if base in candidates or any(
                        value and _alias_matches_text(normalize_company_text(str(value)), normalized, text)
                        for value in values
                    ):
                        if base not in found:
                            found.append(base)
            except Exception:
                # Fall through to the static EGX catalog if DB query is unavailable in unit tests.
                pass

        # Static catalog fallback guarantees Arabic & English aliases (e.g. CIB, TMG,
        # البنك التجاري الدولي, السويدي, جهينة) always resolve even before re-seeding DB.
        _, pairs = _catalog_lookup()
        for alias_norm, base in pairs:
            if base in found:
                continue
            if base in candidates or _alias_matches_text(alias_norm, normalized, text):
                found.append(base)

        if not found and active_tickers:
            # Pronouns, Arabic demonstratives, and follow-up style requests refer to active stock(s).
            # Whole words only, so "ده" doesn't match inside "هدف". The copula
            # هو/هي ("ايه هو الماكد؟" = "what is MACD?") is left out so a general
            # question doesn't inherit the last stock.
            if re.search(
                r"(?<!\w)(?:it|this|that|he|she|simpler|simple|more|detail|explain|"
                r"السهم|ده|دي|اخباره|أخباره|اخبارها|أخبارها|آخره|اخره|اشرحلي|اشرح|مبسط|اكتر|أكتر|الخبر)(?!\w)",
                normalized,
            ):
                found = [
                    canonical
                    for raw in active_tickers[:5]
                    if (canonical := canonicalize_ticker(raw) or to_base_ticker(raw))
                ]
        return found[:5]

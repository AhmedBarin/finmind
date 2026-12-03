from app.companies.catalog import (
    EGX30_EXTRA_COMPANIES,
    EGX_COMPANIES,
    EGX_COMPANY_SECTORS,
    all_seed_companies,
)
from app.investor.extraction import SECTOR_KEYWORDS
from app.technical_analysis.config import EGX30_TICKERS


def test_every_egx30_ticker_is_seeded_as_a_company() -> None:
    seeded = all_seed_companies()
    missing = [t for t in EGX30_TICKERS if t.removesuffix(".CA") not in seeded]
    assert missing == []


def test_every_seeded_company_has_a_canonical_sector() -> None:
    # The Recommendation Engine returns NO_RECOMMENDATION for a company
    # without a sector whenever the profile uses sector settings.
    for ticker in all_seed_companies():
        assert EGX_COMPANY_SECTORS.get(ticker) in SECTOR_KEYWORDS, ticker


def test_extra_companies_do_not_widen_news_crawling() -> None:
    assert not set(EGX30_EXTRA_COMPANIES) & set(EGX_COMPANIES)

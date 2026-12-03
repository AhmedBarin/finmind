"""Static EGX company reference data used to seed the ``companies`` table.

``EGX_COMPANIES`` is also the ticker list the news sources crawl, so adding a
company there widens news ingestion. Companies that only need to exist for the
EGX30 market universe (prices, snapshots, recommendations) go in
``EGX30_EXTRA_COMPANIES`` instead.
"""

EGX_COMPANIES: dict[str, str] = {
    "COMI": "CIB",
    "SWDY": "Elsewedy Electric",
    "ETEL": "Telecom Egypt",
    "TMGH": "Talaat Moustafa",
    "FWRY": "Fawry",
    "EAST": "Eastern Company",
    "EFID": "Edita Food Industries",
    "HRHO": "EFG Holding",
    "ORAS": "Orascom Construction",
    "ORHD": "Orascom Development",
    "ABUK": "Abu Qir Fertilizers",
    "MFPC": "MOPCO",
    "EGAL": "Egypt Aluminium",
    "SKPC": "SIDPEC",
    "AMOC": "Alexandria Mineral Oils",
    "JUFO": "Juhayna",
    "PHDC": "Palm Hills",
    "MASR": "Madinet Masr",
    "TAQA": "Taqa Arabia",
    "GBCO": "GB Corp",
}

# EGX30 constituents (see technical_analysis.config.EGX30_TICKERS) that are not
# in EGX_COMPANIES. They are seeded as companies but are not crawled for news.
EGX30_EXTRA_COMPANIES: dict[str, str] = {
    "CCAP": "Qalaa Holdings",
    "EFIH": "e-Finance",
    "EMFD": "Emaar Misr",
    "BTFH": "Beltone Holding",
    "MCQE": "Misr Cement Qena",
    "ADIB": "Abu Dhabi Islamic Bank Egypt",
    "HELI": "Heliopolis Housing",
    "CLHO": "Cleopatra Hospitals",
    "ISPH": "Ibnsina Pharma",
    "RMDA": "Rameda Pharma",
    "RAYA": "Raya Holding",
    "ALCN": "Alexandria Container and Cargo Handling",
    "VLMR": "Valmore Holding",
}

# Sector per ticker. Values must be canonical names from
# app.investor.extraction.SECTOR_KEYWORDS so profile sector exclusions and
# preferences match (the Recommendation Engine compares them case-insensitively
# and returns NO_RECOMMENDATION when a sector is missing).
EGX_COMPANY_SECTORS: dict[str, str] = {
    "COMI": "Banks",
    "ADIB": "Banks",
    "SWDY": "Industrial Goods",
    "ETEL": "Telecommunications",
    "TMGH": "Real Estate",
    "PHDC": "Real Estate",
    "ORHD": "Real Estate",
    "MASR": "Real Estate",
    "EMFD": "Real Estate",
    "HELI": "Real Estate",
    "FWRY": "Technology",
    "EFIH": "Technology",
    "RAYA": "Technology",
    "EAST": "Tobacco",
    "EFID": "Food & Beverages",
    "JUFO": "Food & Beverages",
    "HRHO": "Non-Bank Financial Services",
    "CCAP": "Non-Bank Financial Services",
    "BTFH": "Non-Bank Financial Services",
    "VLMR": "Non-Bank Financial Services",
    "ORAS": "Construction & Building Materials",
    "MCQE": "Construction & Building Materials",
    "ABUK": "Chemicals & Fertilizers",
    "MFPC": "Chemicals & Fertilizers",
    "SKPC": "Chemicals & Fertilizers",
    "EGAL": "Basic Resources",
    "AMOC": "Energy",
    "TAQA": "Energy",
    "GBCO": "Industrial Goods",
    "ALCN": "Industrial Goods",
    "CLHO": "Healthcare & Pharmaceuticals",
    "ISPH": "Healthcare & Pharmaceuticals",
    "RMDA": "Healthcare & Pharmaceuticals",
}


def all_seed_companies() -> dict[str, str]:
    """Every company the seed should create: news companies plus EGX30 extras."""
    return {**EGX_COMPANIES, **EGX30_EXTRA_COMPANIES}

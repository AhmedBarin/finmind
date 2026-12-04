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

# Arabic display names and common Egyptian-market spellings used for entity
# linking and natural-language company resolution.  Keep this separate from
# the English canonical name so the ticker catalogue remains backwards
# compatible.
EGX_COMPANY_ARABIC_NAMES: dict[str, str] = {
    "COMI": "البنك التجاري الدولي",
    "SWDY": "السويدي إليكتريك",
    "ETEL": "المصرية للاتصالات",
    "TMGH": "مجموعة طلعت مصطفى",
    "FWRY": "فوري",
    "EAST": "الشرقية للدخان",
    "EFID": "إيديتا للصناعات الغذائية",
    "HRHO": "إي إف جي القابضة",
    "ORAS": "أوراسكوم للإنشاءات",
    "ORHD": "أوراسكوم للتنمية",
    "ABUK": "أبو قير للأسمدة",
    "MFPC": "موبكو",
    "EGAL": "مصر للألومنيوم",
    "SKPC": "سيدي كرير للبتروكيماويات",
    "AMOC": "أموك",
    "JUFO": "جهينة",
    "PHDC": "بالم هيلز",
    "MASR": "مدينة مصر",
    "TAQA": "طاقة عربية",
    "GBCO": "جي بي أوتو",
    "CCAP": "القلعة القابضة",
    "EFIH": "إي فاينانس",
    "EMFD": "إعمار مصر",
    "BTFH": "بلتون القابضة",
    "MCQE": "مصر للأسمنت قنا",
    "ADIB": "مصرف أبو ظبي الإسلامي مصر",
    "HELI": "مصر الجديدة للإسكان",
    "CLHO": "كليوباترا",
    "ISPH": "ابن سينا فارما",
    "RMDA": "راميدا",
    "RAYA": "راية القابضة",
    "ALCN": "الإسكندرية لتداول الحاويات",
    "VLMR": "فاليو",
}

EGX_COMPANY_ALIAS_TEXTS: dict[str, tuple[str, ...]] = {
    "COMI": ("التجاري الدولي", "CIB", "CIB مصر", "سي آي بي", "البنك التجاري الدولي مصر"),
    "SWDY": ("السويدي", "السويدى", "السويدي اليكتريك", "Elsewedy"),
    "TMGH": ("TMG", "TMG Holding", "طلعت مصطفى", "طلعت مصطفي"),
    "HRHO": ("هيرميس", "EFG", "EFG هيرميس", "إي اف جي"),
    "ETEL": ("اتصالات مصر", "تي إي داتا", "WE"),
    "JUFO": ("جهينه",),
    "PHDC": ("بالم هيلز للتعمير",),
    "EFID": ("إيديتا", "ايديتا", "Edita"),
    "ABUK": ("ابوقير للأسمدة", "أبو قير", "ابوقير"),
    "FWRY": ("فورى",),
    "EAST": ("الشرقية",),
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

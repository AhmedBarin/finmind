"""EGX ticker normalisation shared by modules that read prices and snapshots.

Prices and technical snapshots are stored with the Yahoo ``.CA`` suffix
(``COMI.CA``). Users, chat and explanations often send the bare symbol
(``COMI``), so lookups go through :func:`normalize_egx_ticker`.
"""

from __future__ import annotations

import re

_TICKER_RE = re.compile(r"[A-Z0-9]{1,15}(\.[A-Z]{1,4})?")
EGX_SUFFIX = ".CA"


def normalize_egx_ticker(value: str) -> str:
    """Return ``VALUE.CA`` for a bare EGX symbol and keep an explicit suffix.

    Raises ``ValueError`` for empty or malformed input.
    """
    ticker = (value or "").strip().upper()
    if not _TICKER_RE.fullmatch(ticker):
        raise ValueError(f"invalid ticker: {value!r}")
    return ticker if "." in ticker else f"{ticker}{EGX_SUFFIX}"

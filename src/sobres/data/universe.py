"""Universe members (market cap and sector) behind a port (0018, design 6, OD13).

``UniverseSource`` answers "what were these names' market cap and sector". The keyless
adapter here reads yfinance fundamentals, which are *current only*: every member it
returns carries ``cap_as_of="today"`` and ``sector_as_of="today"``, so a replay that
uses it is flagged ``cap-as-of-today`` / ``sector-as-of-today`` in its result. A
filings-backed point-in-time adapter is one more class behind the same port.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any, Protocol

from sobres.core.errors import RateLimitedError
from sobres.core.options.models import UniverseMember

# yfinance names sectors the Morningstar way; the study's sector names are GICS.
GICS_BY_YFINANCE: dict[str, str] = {
    "Technology": "Information Technology",
    "Healthcare": "Health Care",
    "Financial Services": "Financials",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Basic Materials": "Materials",
    "Communication Services": "Communication Services",
    "Energy": "Energy",
    "Industrials": "Industrials",
    "Real Estate": "Real Estate",
    "Utilities": "Utilities",
}
GICS_SECTORS: tuple[str, ...] = tuple(sorted(set(GICS_BY_YFINANCE.values())))
"""The eleven GICS sectors ``--diversifier-sector`` may name."""


class UniverseSource(Protocol):
    name: str

    def members(
        self, tickers: Sequence[str], as_of: date
    ) -> tuple[list[UniverseMember], list[str]]:
        """Members for ``tickers`` and the tickers the source has no cap or sector for."""
        ...


class FundamentalsUniverseSource:
    """Current market cap and sector from the price provider's fundamentals, flagged."""

    name = "yfinance-fundamentals"

    def __init__(self, prices: Any) -> None:
        self._prices = prices
        self.last_refusal: RateLimitedError | None = None
        self.refused: dict[str, str] = {}
        """Tickers the price provider rate-limited, with the last error, after ``members``."""

    def members(
        self, tickers: Sequence[str], as_of: date
    ) -> tuple[list[UniverseMember], list[str]]:
        found: list[UniverseMember] = []
        missing: list[str] = []
        self.refused = {}
        for ticker in tickers:
            try:
                info = self._prices.get_fundamentals(ticker)
            except RateLimitedError as exc:
                self.last_refusal = exc
                self.refused[ticker] = str(exc)
                missing.append(ticker)
                continue
            if info is None or info.market_cap is None or not info.sector:
                missing.append(ticker)
                continue
            found.append(
                UniverseMember(
                    ticker,
                    GICS_BY_YFINANCE.get(info.sector, info.sector),
                    float(info.market_cap),
                    cap_as_of="today",
                    sector_as_of="today",
                    source=self.name,
                )
            )
        return found, missing

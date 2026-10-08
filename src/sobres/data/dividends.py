"""The ex-dividend port (0028 design 6): ``DividendSource`` and the document it reads.

A source answers with a :class:`~sobres.core.options.scan_report.DividendSchedule`: past
ex-dates (``history``) and announced ones (``declared``). The yfinance adapter
(``YFinanceProvider.ex_dividends``) is keyless; the synthetic options world serves the
same port offline. A read that fails raises ``ProviderError``; the caller turns that into
``Dividend Data Unavailable``, never into "no dividend".
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Protocol

from sobres.core.errors import ProviderError
from sobres.core.options.models import DividendSchedule


class DividendSource(Protocol):
    name: str

    def ex_dividends(self, ticker: str, start: date, end: date) -> DividendSchedule:
        """Ex-dates for ``ticker``: past ones in ``[start, end]``, declared ones from ``start``."""
        ...


def schedule_from(document: Mapping[str, Any], start: date, end: date) -> DividendSchedule:
    """A schedule from ``{"history": [ISO dates], "declared": [ISO dates]}``."""
    try:
        history = sorted({date.fromisoformat(str(d)) for d in document.get("history") or []})
        declared = sorted({date.fromisoformat(str(d)) for d in document.get("declared") or []})
    except ValueError as exc:
        raise ProviderError(
            f"unreadable ex-dividend dates: {exc}",
            provider=str(document.get("provider", "dividends")),
            hint="retry with --refresh",
        ) from exc
    return DividendSchedule(
        declared=tuple(d for d in declared if d >= start),
        history=tuple(d for d in history if start <= d <= end),
        as_of=end,
    )

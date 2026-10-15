"""In-memory options and earnings adapters: they prove the conformance suite runs.

They serve one recorded-style chain (three XYZ contracts on 2026-10-20 and one
earnings event with a revised date) through the owned ports. A real adapter is
one more entry in ``test_options_providers.py``. Synthetic data, not a vendor's.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sobres.core.options.models import EarningsEventVersion, OptionContract, OptionQuote
from sobres.data.options.base import (
    Checkpoint,
    EarningsCapabilities,
    EodQuotes,
    OptionsCapabilities,
    Provenance,
    QuoteBatch,
    QuoteObservation,
    RequestBudget,
    content_hash,
    within_bounds,
)

UNDERLYING = "XYZ"
AS_OF = date(2026, 10, 20)
CLOSE = datetime(2026, 10, 20, 20, 0, tzinfo=UTC)
FETCHED = datetime(2026, 10, 21, 1, 0, tzinfo=UTC)

NY = ZoneInfo("America/New_York")
INTRADAY_QUOTES: dict[str, list[tuple[datetime, float, float]]] = {
    "XYZ261120C105": [
        (datetime(2026, 10, 20, 11, 52, tzinfo=NY), 1.00, 1.04),
        (datetime(2026, 10, 20, 12, 3, tzinfo=NY), 1.10, 1.14),
    ],
}
"""Synthetic NBBO quotes by time of day (0031 MX17); the same as ``massive/intraday.json``."""
INTRADAY_TRADES: dict[str, list[tuple[datetime, float]]] = {
    "XYZ261120C105": [(datetime(2026, 10, 20, 11, 58, tzinfo=NY), 1.06)],
    "XYZ261120P095": [(datetime(2026, 10, 20, 11, 20, tzinfo=NY), 2.30)],
}

CONTRACTS = (
    OptionContract("XYZ261120C105", UNDERLYING, date(2026, 11, 20), "C", 105.0),
    OptionContract("XYZ261120P095", UNDERLYING, date(2026, 11, 20), "P", 95.0),
    OptionContract("XYZ261218C110", UNDERLYING, date(2026, 12, 18), "C", 110.0),
)


class FakeOptionsSource:
    def __init__(
        self,
        *,
        eod_quotes: EodQuotes = "native",
        open_interest: bool = True,
        intraday: bool = True,
        name: str = "fake-options",
    ) -> None:
        self.name = name
        self.requests = 0
        self._caps = OptionsCapabilities(
            name=name,
            eod_quotes=eod_quotes,
            open_interest=open_interest,
            intraday=intraday,
            unavailable=() if open_interest else ("open_interest",),
        )
        self._cost = 3 if eod_quotes == "aggregated" else 1

    @property
    def capabilities(self) -> OptionsCapabilities:
        return self._caps

    def contracts(
        self,
        underlying_id: str,
        as_of: date,
        *,
        expiry_from: date | None = None,
        expiry_to: date | None = None,
        strike_min: float | None = None,
        strike_max: float | None = None,
    ) -> list[OptionContract]:
        self._caps.require("contracts")
        return within_bounds(
            (c for c in CONTRACTS if c.underlying_id == underlying_id),
            expiry_from=expiry_from,
            expiry_to=expiry_to,
            strike_min=strike_min,
            strike_max=strike_max,
        )

    def eod_quotes(
        self, contract_ids: Sequence[str], session: date, budget: RequestBudget
    ) -> QuoteBatch:
        self._caps.require("eod_quotes")
        done: list[QuoteObservation] = []
        spent = 0
        for index, cid in enumerate(contract_ids):
            if not budget.can_spend(self._cost):
                return QuoteBatch(
                    tuple(done),
                    spent,
                    Checkpoint(
                        covered=tuple(contract_ids[:index]),
                        remaining=tuple(contract_ids[index:]),
                        reason=budget.exhausted_reason,
                    ),
                )
            budget.spend(self._cost)
            spent += self._cost
            bid = 1.0 + index
            quote = OptionQuote(
                cid, session, bid, bid + 0.05, 10, 12, 101.3, CLOSE, FETCHED, source=self.name
            )
            digest = content_hash(cid, session, bid, quote.ask, CLOSE)
            prov = Provenance(self.name, "options-quotes", "fake-plan", FETCHED, digest)
            done.append(QuoteObservation(quote, prov, requests_spent=self._cost))
        return QuoteBatch(tuple(done), spent)

    def open_interest(self, contract_ids: Sequence[str], session: date) -> dict[str, int]:
        self._caps.require("open_interest")
        return {cid: 500 + i for i, cid in enumerate(contract_ids)}

    def quote_at(
        self, contract_ids: Sequence[str], at: datetime, budget: RequestBudget
    ) -> QuoteBatch:
        self._caps.require("intraday")
        done: list[QuoteObservation] = []
        session = at.astimezone(NY).date()
        for cid in contract_ids:
            budget.spend(1)
            self.requests += 1
            quotes = [q for q in INTRADAY_QUOTES.get(cid, []) if q[0] <= at]
            trades = [t for t in INTRADAY_TRADES.get(cid, []) if t[0] <= at]
            if quotes:
                when, bid, ask = max(quotes)
                kind = "nbbo"
            elif trades:
                when, bid = max(trades)
                ask, kind = bid, "last_trade"
            else:
                continue
            quote = OptionQuote(
                cid, session, bid, ask, 1, 1, 101.0, when, FETCHED, source=self.name
            )
            prov = Provenance(
                self.name, "options-quotes", "synthetic", FETCHED, content_hash(cid, when)
            )
            done.append(QuoteObservation(quote, prov, requests_spent=1, source=kind))  # type: ignore[arg-type]
        return QuoteBatch(tuple(done), len(contract_ids))


class FakeEarningsSource:
    name = "fake-earnings"

    @property
    def capabilities(self) -> EarningsCapabilities:
        return EarningsCapabilities(name=self.name)

    def events(
        self, start: date, end: date, *, tickers: Sequence[str] | None = None
    ) -> list[EarningsEventVersion]:
        if tickers is not None and UNDERLYING not in tickers:
            return []
        first = EarningsEventVersion(
            UNDERLYING,
            "2026Q3",
            1,
            datetime(2026, 10, 27, 20, 30, tzinfo=UTC),
            "AMC",
            "estimated",
            "https://example.test/ir",
            datetime(2026, 9, 1, tzinfo=UTC),
            datetime(2026, 9, 2, tzinfo=UTC),
            datetime(2026, 9, 2, tzinfo=UTC),
        )
        second = replace(
            first,
            version=2,
            release_at=datetime(2026, 10, 28, 20, 30, tzinfo=UTC),
            status="confirmed",
            published_at=datetime(2026, 10, 1, tzinfo=UTC),
            observed_at=datetime(2026, 10, 2, tzinfo=UTC),
            available_at=datetime(2026, 10, 2, tzinfo=UTC),
        )
        return [v for v in (first, second) if start <= v.release_at.date() <= end]

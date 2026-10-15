"""The options and earnings ports: what "a supported vendor" means, in Sobres' own types.

Options and earnings data enter the system only through ``OptionsDataSource`` and
``EarningsCalendarSource`` (0018, OD9). A vendor's field names, units, symbology,
pagination and exceptions stop at its adapter; callers see the owned models from
``sobres.core.options.models`` plus the provenance wrappers below.

Capabilities are declared, not discovered by failing. An input a vendor cannot
supply is listed as unavailable and its method raises ``CapabilityUnavailableError``;
it is never rebuilt from other fields (OD9, OD10). A vendor that can only supply
tick-level quotes declares ``eod_quotes="aggregated"`` and every observation it
returns carries the requests spent and the timestamp of the last quote used (OD12).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, Protocol

from sobres.core.errors import ConfigurationError, ProviderError
from sobres.core.options.models import EarningsEventVersion, OptionContract, OptionQuote

EodQuotes = Literal["native", "aggregated", "unavailable"]
EOD_QUOTE_MODES: tuple[str, ...] = ("native", "aggregated", "unavailable")

OPTIONS_INPUTS: tuple[str, ...] = ("contracts", "eod_quotes", "greeks", "open_interest")
"""The inputs an options adapter may or may not supply, by capability name."""


class CapabilityUnavailableError(ProviderError):
    """The adapter declared this input unavailable; nothing is emulated in its place."""

    def __init__(self, provider: str, capability: str, *, reason: str = "") -> None:
        detail = f": {reason}" if reason else ""
        super().__init__(
            f"{capability} is not available from this provider{detail}",
            provider=provider,
            hint="choose an adapter that declares it, or import licensed data",
        )
        self.capability = capability


class EntitlementError(ConfigurationError):
    """The key authenticates but the account is not entitled to this dataset (OD10)."""

    def __init__(self, provider: str, dataset: str, *, hint: str) -> None:
        super().__init__(f"{provider}: not entitled to {dataset}", hint=hint)
        self.provider = provider
        self.dataset = dataset


@dataclass(frozen=True)
class OptionsCapabilities:
    name: str
    eod_quotes: EodQuotes
    contracts: bool = True
    greeks: bool = True
    open_interest: bool = True
    intraday: bool = False
    """``quote_at`` can answer for a time of day: NBBO, else the last trade (0031 MX17)."""
    unavailable: tuple[str, ...] = ()
    """Inputs the vendor cannot supply, surfaced to the user rather than emulated."""

    def __post_init__(self) -> None:
        if self.eod_quotes not in EOD_QUOTE_MODES:
            raise ValueError(f"eod_quotes must be one of {EOD_QUOTE_MODES}")

    def supports(self, capability: str) -> bool:
        if capability == "eod_quotes":
            return self.eod_quotes != "unavailable"
        return bool(getattr(self, capability)) and capability not in self.unavailable

    def require(self, capability: str) -> None:
        if not self.supports(capability):
            raise CapabilityUnavailableError(self.name, capability)


@dataclass(frozen=True)
class EarningsCapabilities:
    name: str
    revisions: bool = True
    """Every revision of an event is retained with its ``last_updated`` vintage."""
    point_in_time: bool = True
    """Versions carry the time they could first have been known (OD2)."""


@dataclass(frozen=True)
class Provenance:
    """Where an observation came from and how to detect a change in it (OD3)."""

    provider: str
    dataset: str
    entitlement: str
    """The plan or add-on that licensed the read, e.g. ``options-advanced``."""
    fetched_at: datetime
    content_hash: str


QuoteSource = Literal["nbbo", "last_trade"]


@dataclass(frozen=True)
class QuoteObservation:
    quote: OptionQuote
    provenance: Provenance
    requests_spent: int = 0
    """Requests this observation cost. Zero for a bulk file; >0 when aggregated (OD12)."""
    source: QuoteSource = "nbbo"
    """What the price is (0031 MX17): an NBBO quote, or a last trade at bid = ask = price."""


@dataclass(frozen=True)
class Checkpoint:
    """Where a budget-limited run stopped, so it can resume without gaps (OD12)."""

    covered: tuple[str, ...]
    remaining: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class QuoteBatch:
    observations: tuple[QuoteObservation, ...]
    requests_spent: int
    checkpoint: Checkpoint | None = None
    """Set when the request budget ran out; never silently missing sessions."""

    @property
    def complete(self) -> bool:
        return self.checkpoint is None


@dataclass
class RequestBudget:
    """A bounded number of provider requests for one run. ``limit=None`` is unbounded."""

    limit: int | None = None
    spent: int = field(default=0)

    def can_spend(self, n: int = 1) -> bool:
        return self.limit is None or self.spent + n <= self.limit

    def spend(self, n: int = 1) -> None:
        self.spent += n

    @property
    def exhausted_reason(self) -> str:
        return f"request budget of {self.limit} exhausted after {self.spent} requests"


def within_bounds(
    contracts: Iterable[OptionContract],
    *,
    expiry_from: date | None = None,
    expiry_to: date | None = None,
    strike_min: float | None = None,
    strike_max: float | None = None,
) -> list[OptionContract]:
    """The contracts inside the inclusive bounds, for sources that filter in memory."""
    return [
        c
        for c in contracts
        if (expiry_from is None or c.expiry >= expiry_from)
        and (expiry_to is None or c.expiry <= expiry_to)
        and (strike_min is None or c.strike >= strike_min)
        and (strike_max is None or c.strike <= strike_max)
    ]


class OptionsDataSource(Protocol):
    name: str

    @property
    def capabilities(self) -> OptionsCapabilities: ...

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
        """Contracts listed for the underlying on ``as_of``, in owned form.

        Each bound is inclusive and optional; ``None`` leaves that side open. A source
        applies them at the vendor where it can, so a large chain is never read whole.
        """
        ...

    def eod_quotes(
        self, contract_ids: Sequence[str], session: date, budget: RequestBudget
    ) -> QuoteBatch:
        """Close NBBO per contract for ``session``, stopping at a checkpoint on budget."""
        ...

    def open_interest(self, contract_ids: Sequence[str], session: date) -> dict[str, int]: ...

    def quote_at(
        self, contract_ids: Sequence[str], at: datetime, budget: RequestBudget
    ) -> QuoteBatch:
        """Per contract, the NBBO at or before ``at``, else the last trade at or before it
        (0031 MX17). A contract with neither yields no observation, never a zero. A source
        without the ``intraday`` capability raises before any request."""
        ...


class EarningsCalendarSource(Protocol):
    name: str

    @property
    def capabilities(self) -> EarningsCapabilities: ...

    def events(
        self, start: date, end: date, *, tickers: Sequence[str] | None = None
    ) -> list[EarningsEventVersion]:
        """Every retained version of events with a release date in ``[start, end]``.

        Restricted to ``tickers`` when given. A source that cannot filter server-side
        filters its own result; the contract is the same either way (0023).
        """
        ...


def content_hash(*parts: object) -> str:
    """SHA-256 of the normalized fields of an observation; equal data, equal hash."""
    text = "\x1f".join(repr(p) for p in parts)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

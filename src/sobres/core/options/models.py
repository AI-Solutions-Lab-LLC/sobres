"""Owned models for the options research change (0018, design section 1).

Plain frozen dataclasses. Every timestamp is timezone-aware; a naive one is a
usage error, because a replay that guesses a zone is a lookahead bug waiting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from sobres.core.errors import UsageError

Session = Literal["BMO", "AMC"]
ConfirmationStatus = Literal["confirmed", "estimated", "unknown"]
Right = Literal["C", "P"]
AsOf = Literal["point-in-time", "today"]


def _aware(name: str, value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise UsageError(f"{name} must be timezone-aware")


@dataclass(frozen=True)
class EarningsEventVersion:
    """One version of an earnings release; revisions are kept, never overwritten.

    ``available_at`` is when the version could first have been known. Replay
    uses only versions available at its cutoff (OD2).
    """

    security_id: str
    fiscal_quarter: str
    version: int
    release_at: datetime
    session: Session
    status: ConfirmationStatus
    source_url: str
    published_at: datetime
    observed_at: datetime
    available_at: datetime
    time_uncertain: bool = False

    def __post_init__(self) -> None:
        for name in ("release_at", "published_at", "observed_at", "available_at"):
            _aware(name, getattr(self, name))
        if self.version < 1:
            raise UsageError("event version starts at 1")


@dataclass(frozen=True)
class OptionContract:
    vendor_id: str
    underlying_id: str
    expiry: date
    right: Right
    strike: float
    multiplier: int | None = 100
    deliverable: str = "100 shares"
    exercise_style: str = "american"
    settlement: str = "physical"
    currency: str = "USD"
    corporate_action_version: int = 0


@dataclass(frozen=True)
class OptionQuote:
    contract_id: str
    session: date
    bid: float
    ask: float
    bid_size: int
    ask_size: int
    underlying_price: float
    quoted_at: datetime
    ingested_at: datetime
    delta: float | None = None
    iv: float | None = None
    source: str = ""

    def __post_init__(self) -> None:
        _aware("quoted_at", self.quoted_at)
        _aware("ingested_at", self.ingested_at)


@dataclass(frozen=True)
class IvObservation:
    security_id: str
    session: date
    iv: float
    tenor_days: int
    source: str


@dataclass(frozen=True)
class UniverseMember:
    """A name at a signal cutoff with the provenance of its cap and sector."""

    security_id: str
    sector: str
    market_cap: float
    cap_as_of: AsOf = "point-in-time"
    sector_as_of: AsOf = "point-in-time"
    source: str = ""
    exchange: str | None = None
    """The listing-venue code the source reported, for display; ``None`` when it had none."""
    us_listed: bool | None = None
    """Whether the primary listing is a US exchange; ``None`` when the source cannot say."""


@dataclass(frozen=True)
class FeatureSnapshot:
    security_id: str
    session: date
    available_at: datetime
    values: dict[str, float | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _aware("available_at", self.available_at)


@dataclass(frozen=True)
class StrategyVersion:
    name: str
    version: int
    parameters: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ScoreVersion:
    version: int
    weights: dict[str, float]
    normalization: str


@dataclass(frozen=True)
class SweepManifest:
    strategy: StrategyVersion
    data_checksums: dict[str, str]
    calendar_version: str
    revision_cutoff: datetime
    seed: int

    def __post_init__(self) -> None:
        _aware("revision_cutoff", self.revision_cutoff)


@dataclass(frozen=True)
class RecommendationRevision:
    security_id: str
    fiscal_quarter: str
    revision: int
    strategy: StrategyVersion
    created_at: datetime
    reason: str

    def __post_init__(self) -> None:
        _aware("created_at", self.created_at)


@dataclass(frozen=True)
class PaperPosition:
    contract_id: str
    contracts: int
    entry_session: date
    entry_price: float
    exit_session: date | None = None
    exit_price: float | None = None


@dataclass(frozen=True)
class DividendSchedule:
    """Ex-dividend dates for one name (0028 design 6).

    ``declared``: announced ex-dates. ``history``: past ex-dates, oldest first.
    """

    declared: tuple[date, ...] = ()
    history: tuple[date, ...] = ()
    as_of: date | None = None

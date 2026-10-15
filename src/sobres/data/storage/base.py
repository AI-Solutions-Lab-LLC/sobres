"""Repository protocols, phrased in domain terms, and the backend registry.

A port phrased as SQL is a SQL port. These protocols speak observations, date
ranges, series keys and key/value rows — never statements — so a DuckDB or
PostgreSQL adapter is a new file under ``adapters/`` plus one entry in the
conformance suite's fixture list, and nothing above the port changes.

``SOBRES_DB_URL`` selects the adapter; the default is
``sqlite:///<user-data-dir>/sobres.db``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

import pandas as pd

from sobres.core.errors import ConfigurationError

# --------------------------------------------------------------------------- #
# Domain values
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, order=True)
class SeriesKey:
    """Identity of one cached series."""

    provider: str
    dataset: str
    symbol: str


@dataclass(frozen=True, order=True)
class DateRange:
    """Inclusive date range."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"DateRange end {self.end} precedes start {self.start}")

    def contains(self, other: DateRange) -> bool:
        return self.start <= other.start and other.end <= self.end

    def overlaps(self, other: DateRange) -> bool:
        return self.start <= other.end and other.start <= self.end


@dataclass(frozen=True)
class Observation:
    """One value of one series on one date. Identity is the first four fields."""

    provider: str
    dataset: str
    symbol: str
    date: date
    value: float

    @property
    def key(self) -> SeriesKey:
        return SeriesKey(self.provider, self.dataset, self.symbol)


@dataclass(frozen=True)
class ObservationQuery:
    provider: str
    dataset: str
    symbols: Sequence[str]
    start: date
    end: date


@dataclass(frozen=True)
class FetchRecord:
    """Which range of a series was actually requested from the provider, and when.

    Presence of rows cannot distinguish "no data on these dates" from "never
    asked"; this record can. ``ttl_seconds`` is stored per entry so a changed
    default never invalidates what is already on disk.
    """

    key: SeriesKey
    range: DateRange
    fetched_at: datetime
    ttl_seconds: int

    def expires_at(self) -> datetime:
        from datetime import timedelta

        return self.fetched_at + timedelta(seconds=self.ttl_seconds)


@dataclass(frozen=True)
class CacheStats:
    entries: int
    series: int
    oldest_fetch: datetime | None
    size_bytes: int


@dataclass(frozen=True)
class StorageInfo:
    backend: str
    location: str
    schema_version: int
    size_bytes: int
    table_rows: dict[str, int]


@dataclass(frozen=True)
class PortfolioRecord:
    """A saved, named ticker list with optional weights (an unweighted universe)."""

    name: str
    tickers: tuple[str, ...]
    weights: tuple[float, ...] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def holdings(self) -> int:
        return len(self.tickers)


@dataclass(frozen=True)
class WatchlistRecord:
    name: str
    symbols: tuple[str, ...]
    updated_at: datetime | None = None


@dataclass(frozen=True)
class GoalRecord:
    """A saved goal: its kind (retire, house, goal…), parameters and assumptions."""

    name: str
    kind: str
    params: dict[str, Any]
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class RunRecord:
    """One recorded analysis: resolved parameters, provenance and result."""

    id: str
    command: str
    params: dict[str, Any]
    result: dict[str, Any]
    summary: str
    estimators: dict[str, Any] = field(default_factory=dict)
    window: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None


# ------------------------------------------------------------------ 0016 trading


INTENT_STATES: tuple[str, ...] = ("confirmed", "submitted", "reconciled", "failed")


@dataclass(frozen=True)
class TradeIntent:
    """What the operator confirmed, persisted before any order leaves the process."""

    id: str
    kind: str
    """``rebalance`` (from a portfolio) or ``close`` (one position)."""
    broker: str
    account_id: str
    environment: str
    plan_hash: str
    plan: dict[str, Any]
    portfolio: str | None = None
    run_id: str | None = None
    state: str = "confirmed"
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class TradeOrder:
    """One order of an intent: the internal id is the client order id sent to the broker."""

    id: str
    intent_id: str
    symbol: str
    side: str
    quantity: float
    status: str = "new"
    broker_order_id: str | None = None
    filled_quantity: float = 0.0
    filled_avg_price: float | None = None
    submitted_at: datetime | None = None
    updated_at: datetime | None = None
    raw: dict[str, Any] | None = None


@dataclass(frozen=True)
class TradeFill:
    id: str
    """Application-generated from the broker order id, symbol, side, quantity, price and time."""
    broker_order_id: str
    symbol: str
    side: str
    quantity: float
    price: float
    filled_at: datetime
    source: str = "broker"
    order_id: str | None = None
    """The internal order this fill belongs to; None for a fill no Sobres order explains."""


JobState = str  # queued | running | succeeded | failed | cancelled
JOB_STATES: tuple[str, ...] = ("queued", "running", "succeeded", "failed", "cancelled")
TERMINAL_JOB_STATES: frozenset[str] = frozenset({"succeeded", "failed", "cancelled"})


@dataclass(frozen=True)
class JobRecord:
    """A unit of long-running work persisted so it survives a restart (0004 runs them)."""

    id: str
    command: str
    params: dict[str, Any]
    state: JobState = "queued"
    progress: float = 0.0
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    run_id: str | None = None
    trace_context: dict[str, Any] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    finished_at: datetime | None = None


# ------------------------------------------------------------ 0018 options

MODEL_KINDS: tuple[str, ...] = ("strategy", "score")
MODEL_STATES: tuple[str, ...] = ("draft", "evaluated", "rejected", "promoted", "retired")
MODEL_ACTIONS: tuple[str, ...] = ("promote", "rollback", "threshold")
RECOMMENDATION_STATUSES: tuple[str, ...] = (
    "candidate",
    "published",
    "revised",
    "invalidated",
    "expired",
)
ACTIONABLE_STATUSES: frozenset[str] = frozenset({"published", "revised"})
CONTRACT_MULTIPLIER = 100
"""Shares per standard equity option contract."""


@dataclass(frozen=True)
class ModelVersionRecord:
    """One immutable strategy or score version and its lifecycle state.

    ``spec`` never changes after the first save; only ``state`` and ``evidence``
    do, through the model repository's own methods.
    """

    kind: str
    name: str
    version: int
    spec: dict[str, Any]
    state: str = "draft"
    evidence: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class ModelEventRecord:
    """One logical model-change event: an owner promotion, rollback or threshold set."""

    id: str
    action: str
    kind: str
    name: str
    version: int
    actor: str
    reason: str
    detail: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None


@dataclass(frozen=True)
class ThresholdRecord:
    """The persisted ``--threshold`` for one score version."""

    score_version: int
    threshold: float
    actor: str
    reason: str
    updated_at: datetime | None = None


@dataclass(frozen=True)
class RecommendationRevisionRecord:
    """One revision of the recommendation for an event; history is never rewritten."""

    security_id: str
    fiscal_quarter: str
    revision: int
    status: str
    payload: dict[str, Any]
    artifact_id: str
    checksum: str
    reason: str = ""
    expires_at: datetime | None = None
    created_at: datetime | None = None

    def actionable_at(self, now: datetime) -> bool:
        """Published or revised, and not past its expiry."""
        if self.status not in ACTIONABLE_STATUSES:
            return False
        return self.expires_at is None or self.expires_at > now


@dataclass(frozen=True)
class PaperPositionRecord:
    """A paper position the user marked themselves. Never a broker claim."""

    id: str
    security_id: str
    fiscal_quarter: str
    contract_id: str
    contracts: int
    entry_session: date
    entry_price: float
    exit_deadline: date
    commission: float = 0.0
    """Total commission over both legs, in dollars."""
    exit_session: date | None = None
    exit_price: float | None = None
    state: str = "open"
    actor: str = ""
    note: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None
    iv_at_purchase: float | None = None
    """Implied vol of the entry price at the entry session, saved at record (0029)."""
    target_iv: float | None = None
    """IV at purchase plus the event's median prior ramp, saved at record (0029)."""
    iv_note: str | None = None
    """Why an IV could not be saved (``Dividend``, ``Insufficient History``, ...)."""
    target_price: float | None = None
    """0028's Target Call Price of the contract, fixed at entry (0031 D7)."""
    strategy: str | None = None
    """The strategy whose rules manage the position, e.g. ``max-itm-call`` (0031)."""

    def status(self, as_of: date) -> str:
        """``closed``, ``overdue`` (open past its deadline) or ``open``."""
        if self.state == "closed":
            return "closed"
        return "overdue" if as_of > self.exit_deadline else "open"

    @property
    def committed(self) -> float:
        """Dollars the entry committed: debit at the entry price plus commission."""
        return self.contracts * self.entry_price * CONTRACT_MULTIPLIER + self.commission

    @property
    def realized_pnl(self) -> float | None:
        """Net dollars once closed; None while open."""
        if self.exit_price is None:
            return None
        gross = (self.exit_price - self.entry_price) * self.contracts * CONTRACT_MULTIPLIER
        return gross - self.commission


# --------------------------------------------------------------------- 0030 backtests


@dataclass(frozen=True)
class BacktestStrategyRecord:
    """A named strategy as stored in ``backtesting_strategies``: file, hash, parameters."""

    id: str
    name: str
    version: int
    kind: str
    instrument: str
    title: str
    description: str
    spec_text: str
    spec_sha256: str
    params: tuple[tuple[str, str], ...]
    """Up to ten ``(name, as-is value)`` pairs, stored as ``param_N_name`` / ``param_N_value``."""
    param_space: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    retired_at: datetime | None = None


@dataclass(frozen=True)
class BacktestRunRecord:
    id: str
    strategy_id: str
    status: str
    started_at: datetime
    window_start: date
    window_end: date
    seed: int
    optimizer: str
    objective: str
    n_trials: int
    data_fingerprint: str
    sobres_version: str
    git_sha: str
    selection_seasons: tuple[str, ...] = ()
    holdout_seasons: tuple[str, ...] = ()
    universe: dict[str, Any] = field(default_factory=dict)
    flags: tuple[str, ...] = ()
    summary: dict[str, Any] = field(default_factory=dict)
    finished_at: datetime | None = None
    report_path: str | None = None
    report_sha256: str | None = None
    holdout_opened_at: datetime | None = None
    holdout_trial_id: str | None = None
    holdout_contaminated: bool = False


TRIAL_METRICS: tuple[str, ...] = (
    "mean_return", "sd_return", "p05", "p25", "p50", "p75", "p95", "ci_low", "ci_high",
    "p_value", "win_rate", "sharpe", "max_drawdown", "cvar05", "expected_pnl", "objective",
)  # fmt: skip


@dataclass(frozen=True)
class BacktestTrialRecord:
    id: str
    run_id: str
    number: int
    split: str
    state: str
    params: tuple[tuple[str, str], ...]
    n_events: int
    n_trades: int
    values: dict[str, float | None] = field(default_factory=dict)
    """The ``TRIAL_METRICS`` columns; a missing key is stored as NULL."""
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BacktestTradeRecord:
    id: str
    trial_id: str
    event_id: str
    ticker: str
    release_date: date
    season: str
    leg: str
    contract: str
    cutoff_date: date
    status: str
    fees: float = 0.0
    entry_date: date | None = None
    exit_date: date | None = None
    entry_price: float | None = None
    exit_price: float | None = None
    net_pnl: float | None = None
    return_on_debit: float | None = None
    exit_rule: str | None = None
    reason: str | None = None
    bs_target_price: float | None = None
    sector: str | None = None
    debit: float | None = None


@dataclass(frozen=True)
class LeaseRecord:
    """A worker's time-limited claim on a job."""

    job_id: str
    owner: str
    acquired_at: datetime
    expires_at: datetime
    heartbeat_at: datetime


# --------------------------------------------------------------------------- #
# Repository protocols
# --------------------------------------------------------------------------- #


class ObservationStore(Protocol):
    """The observation cache, in domain terms."""

    def upsert_observations(self, rows: Sequence[Observation]) -> int:
        """Insert or overwrite by ``(provider, dataset, symbol, date)``; returns the row count."""
        ...

    def read_observations(self, query: ObservationQuery) -> pd.DataFrame:
        """A date-indexed frame with one column per requested symbol (NaN where absent)."""
        ...

    def record_fetch(self, record: FetchRecord) -> None: ...

    def fetched_ranges(self, key: SeriesKey) -> list[FetchRecord]: ...

    def put_series_meta(self, key: SeriesKey, meta: dict[str, Any]) -> None: ...

    def get_series_meta(self, key: SeriesKey) -> dict[str, Any] | None: ...

    def clear_observations(self, provider: str | None = None) -> int:
        """Remove cached observations (and their fetch log). Returns rows removed."""
        ...

    def cache_stats(self) -> CacheStats: ...


class KeyValueStore(Protocol):
    """Config-ish rows: small JSON values by key."""

    def get(self, key: str) -> Any | None: ...

    def set(self, key: str, value: Any) -> None: ...

    def delete(self, key: str) -> bool: ...

    def items(self) -> dict[str, Any]: ...


class PortfolioRepository(Protocol):
    def save(self, portfolio: PortfolioRecord, *, force: bool = False) -> PortfolioRecord:
        """Persist; ``StorageConflictError`` on an existing name unless ``force``."""
        ...

    def get(self, name: str) -> PortfolioRecord | None: ...

    def list(self) -> list[PortfolioRecord]: ...

    def delete(self, name: str) -> bool: ...


class WatchlistRepository(Protocol):
    def add(self, name: str, symbols: Sequence[str]) -> WatchlistRecord:
        """Add symbols, creating the list if absent; a present symbol is a no-op."""
        ...

    def remove(self, name: str, symbols: Sequence[str]) -> WatchlistRecord | None: ...

    def get(self, name: str) -> WatchlistRecord | None: ...

    def list(self) -> list[WatchlistRecord]: ...

    def delete(self, name: str) -> bool: ...


class GoalRepository(Protocol):
    def save(self, goal: GoalRecord, *, force: bool = False) -> GoalRecord: ...

    def get(self, name: str) -> GoalRecord | None: ...

    def list(self) -> list[GoalRecord]: ...

    def delete(self, name: str) -> bool: ...


class RunRepository(Protocol):
    def record(self, run: RunRecord) -> RunRecord: ...

    def get(self, run_id: str) -> RunRecord | None: ...

    def list(self, limit: int = 20, command: str | None = None) -> list[RunRecord]:
        """Newest first."""
        ...

    def delete(self, run_id: str) -> bool: ...


class JobRepository(Protocol):
    def create(self, job: JobRecord) -> JobRecord: ...

    def update(self, job_id: str, **changes: Any) -> JobRecord:
        """Merge ``changes`` (state, progress, result, error…) into the record."""
        ...

    def get(self, job_id: str) -> JobRecord | None: ...

    def list(self, limit: int = 20, state: str | None = None) -> list[JobRecord]: ...

    def next_queued(self) -> JobRecord | None: ...


class TradeRepository(Protocol):
    """Intents, orders and fills, scoped by broker, account and environment."""

    def save_intent(self, intent: TradeIntent) -> TradeIntent:
        """Persist; ``StorageConflictError`` on an existing id or on the same plan hash
        for the same broker, account and environment."""
        ...

    def get_intent(self, intent_id: str) -> TradeIntent | None: ...

    def find_intent(
        self, plan_hash: str, broker: str, account_id: str, environment: str
    ) -> TradeIntent | None: ...

    def update_intent(self, intent_id: str, **changes: Any) -> TradeIntent: ...

    def list_intents(self, limit: int = 20) -> list[TradeIntent]: ...

    def save_order(self, order: TradeOrder) -> TradeOrder: ...

    def update_order(self, order_id: str, **changes: Any) -> TradeOrder: ...

    def get_order(self, order_id: str) -> TradeOrder | None: ...

    def list_orders(
        self, intent_id: str | None = None, *, open_only: bool = False, limit: int = 100
    ) -> list[TradeOrder]: ...

    def add_fills(self, fills: Sequence[TradeFill]) -> int:
        """Insert fills not already present (by id); returns how many were new."""
        ...

    def list_fills(self, symbol: str | None = None, limit: int = 1000) -> list[TradeFill]: ...


class ModelVersionRepository(Protocol):
    """Strategy and score versions, and the owner actions that change their state."""

    def save(self, record: ModelVersionRecord) -> ModelVersionRecord:
        """Insert a version; an identical spec is a no-op, a different one a conflict.

        Saving (a retraining run) never promotes and never creates a model event.
        """
        ...

    def get(self, kind: str, name: str, version: int) -> ModelVersionRecord | None: ...

    def events(self, kind: str | None = None, name: str | None = None) -> list[ModelEventRecord]:
        """Model-change events, oldest first."""
        ...

    def list(self, kind: str | None = None) -> list[ModelVersionRecord]: ...

    def current(self, kind: str, name: str) -> ModelVersionRecord | None:
        """The promoted version, if any."""
        ...

    def set_state(
        self, kind: str, name: str, version: int, state: str, evidence: dict[str, Any] | None = None
    ) -> ModelVersionRecord:
        """Move a version to draft, evaluated or rejected; evidence is merged in.

        ``promoted`` and ``retired`` are reachable only through ``promote`` and
        ``rollback``, which record an actor and reason.
        """
        ...

    def promote(
        self,
        kind: str,
        name: str,
        version: int,
        *,
        actor: str,
        reason: str,
        event_id: str,
        evidence: dict[str, Any] | None = None,
    ) -> ModelEventRecord:
        """Promote an evaluated version, retiring the previous one, in one transaction."""
        ...

    def rollback(
        self,
        kind: str,
        name: str,
        version: int,
        *,
        actor: str,
        reason: str,
        event_id: str,
        evidence: dict[str, Any] | None = None,
    ) -> ModelEventRecord:
        """Return to a previously promoted, previously passing version."""
        ...


class ThresholdRepository(Protocol):
    def set(
        self, score_version: int, threshold: float, *, actor: str, reason: str, event_id: str
    ) -> ThresholdRecord:
        """Persist the threshold and its model-change event in one transaction."""
        ...

    def get(self, score_version: int) -> ThresholdRecord | None: ...

    def list(self) -> list[ThresholdRecord]: ...


class RecommendationRepository(Protocol):
    def publish(
        self,
        record: RecommendationRevisionRecord,
        *,
        verify: Callable[[RecommendationRevisionRecord], bool] | None = None,
    ) -> RecommendationRevisionRecord:
        """Advance the current pointer to a revision whose artifacts already exist.

        ``verify`` is called before anything is written; a False result raises
        ``StorageError`` and leaves the previous revision current. Replaying the
        same revision with the same checksum returns the stored row, so a retry
        after a crash never doubles a publication.
        """
        ...

    def transition(
        self,
        security_id: str,
        fiscal_quarter: str,
        status: str,
        *,
        reason: str,
        at: datetime | None = None,
    ) -> RecommendationRevisionRecord:
        """Append a revision that changes only the status (revised, invalidated, expired)."""
        ...

    def expire_due(self, now: datetime) -> list[RecommendationRevisionRecord]:
        """Expire every actionable revision whose expiry has passed."""
        ...

    def current(
        self, security_id: str, fiscal_quarter: str
    ) -> RecommendationRevisionRecord | None: ...

    def list_current(
        self, *, actionable_at: datetime | None = None
    ) -> list[RecommendationRevisionRecord]:
        """Current revision of every event; with ``actionable_at``, only actionable ones."""
        ...

    def history(self, security_id: str, fiscal_quarter: str) -> list[RecommendationRevisionRecord]:
        """Every revision, oldest first."""
        ...

    def referenced_artifacts(self) -> set[str]:
        """Artifact ids any revision points to, for orphan cleanup."""
        ...


class PaperPositionRepository(Protocol):
    def record(self, position: PaperPositionRecord) -> PaperPositionRecord: ...

    def close(
        self,
        position_id: str,
        *,
        exit_session: date,
        exit_price: float,
        actor: str,
        note: str = "",
        commission: float | None = None,
    ) -> PaperPositionRecord:
        """Record the user's own closure. Nothing else ever closes a position."""
        ...

    def get(self, position_id: str) -> PaperPositionRecord | None: ...

    def list(self, state: str | None = None) -> list[PaperPositionRecord]: ...

    def committed_debit(self) -> float:
        """Dollars held by positions not yet closed, overdue ones included."""
        ...

    def realized_pnl(self) -> float:
        """Net dollars of closed positions; losses reduce reusable cash."""
        ...


class JobLeaseRepository(Protocol):
    def claim(
        self,
        owner: str,
        ttl_seconds: float,
        *,
        now: datetime | None = None,
        command: str | None = None,
    ) -> JobRecord | None:
        """Atomically take the oldest queued job, or a running one whose lease lapsed."""
        ...

    def heartbeat(
        self, job_id: str, owner: str, ttl_seconds: float, *, now: datetime | None = None
    ) -> bool:
        """Extend the owner's lease; False when it no longer holds it."""
        ...

    def release(self, job_id: str, owner: str) -> bool: ...

    def lease(self, job_id: str) -> LeaseRecord | None: ...


class BacktestRepository(Protocol):
    """Named strategies, their runs, optimizer trials and simulated trades (0030)."""

    def add_strategy(self, record: BacktestStrategyRecord) -> BacktestStrategyRecord:
        """Insert; ``StorageConflictError`` when ``(name, version)`` exists."""
        ...

    def get_strategy(self, name: str, version: int | None = None) -> BacktestStrategyRecord | None:
        """That version, or the latest version when ``version`` is None."""
        ...

    def strategy_by_id(self, strategy_id: str) -> BacktestStrategyRecord | None: ...

    def list_strategies(self, *, include_retired: bool = False) -> list[BacktestStrategyRecord]: ...

    def retire_strategy(self, name: str) -> int:
        """Mark every version of ``name`` retired; returns versions changed."""
        ...

    def save_run(
        self,
        run: BacktestRunRecord,
        trials: Sequence[BacktestTrialRecord],
        trades: Sequence[BacktestTradeRecord],
    ) -> None:
        """Insert a run with its trials and trades in one transaction."""
        ...

    def update_run(self, run: BacktestRunRecord) -> None: ...

    def add_trials(
        self, trials: Sequence[BacktestTrialRecord], trades: Sequence[BacktestTradeRecord]
    ) -> None: ...

    def reserve_holdout(
        self, run_id: str, trial_id: str, *, reopen: bool = False
    ) -> BacktestRunRecord:
        """Atomically freeze a candidate before any holdout fetch; record overlapping exposures."""
        ...

    def get_run(self, run_id: str) -> BacktestRunRecord | None: ...

    def list_runs(self, strategy_id: str | None = None) -> list[BacktestRunRecord]: ...

    def trials(self, run_id: str) -> list[BacktestTrialRecord]: ...

    def trades(self, trial_id: str) -> list[BacktestTradeRecord]: ...


class Storage(Protocol):
    """One opened backend. Repositories hang off it; transactions wrap them."""

    backend: str
    url: str

    @property
    def location(self) -> str:
        """Where the data lives, for humans (a file path for SQLite)."""
        ...

    @property
    def observations(self) -> ObservationStore: ...

    @property
    def kv(self) -> KeyValueStore: ...

    @property
    def portfolios(self) -> PortfolioRepository: ...

    @property
    def watchlists(self) -> WatchlistRepository: ...

    @property
    def goals(self) -> GoalRepository: ...

    @property
    def runs(self) -> RunRepository: ...

    @property
    def jobs(self) -> JobRepository: ...

    @property
    def trades(self) -> TradeRepository: ...

    @property
    def models(self) -> ModelVersionRepository: ...

    @property
    def thresholds(self) -> ThresholdRepository: ...

    @property
    def recommendations(self) -> RecommendationRepository: ...

    @property
    def paper_positions(self) -> PaperPositionRepository: ...

    @property
    def job_leases(self) -> JobLeaseRepository: ...

    @property
    def backtests(self) -> BacktestRepository: ...

    def transaction(self) -> AbstractContextManager[None]:
        """A unit of work: every operation inside commits or rolls back together."""
        ...

    def schema_version(self) -> int: ...

    def code_schema_version(self) -> int: ...

    def pending_migrations(self) -> list[str]: ...

    def migrate(self) -> list[str]:
        """Apply pending migrations; returns their names."""
        ...

    def integrity_check(self) -> bool: ...

    def info(self) -> StorageInfo: ...

    def export_to(self, destination: Any) -> None:
        """A consistent copy of the whole state, safe while in use."""
        ...

    def close(self) -> None: ...


# --------------------------------------------------------------------------- #
# Backend registry and URL resolution
# --------------------------------------------------------------------------- #

BackendFactory = Callable[[str, "OpenOptions"], Storage]


@dataclass(frozen=True)
class OpenOptions:
    """How to open: apply migrations automatically, run the integrity check."""

    migrate: bool = True
    check_integrity: bool = True
    on_migration: Callable[[str], None] | None = None
    on_backup: Callable[[str], None] | None = None
    slow_query_ms: int = 500
    lock_retries: int = 5


_BACKENDS: dict[str, BackendFactory] = {}


def register_backend(scheme: str, factory: BackendFactory) -> None:
    _BACKENDS[scheme] = factory


def registered_backends() -> list[str]:
    _ensure_adapters_imported()
    return sorted(_BACKENDS)


def _ensure_adapters_imported() -> None:
    # Adapters register themselves on import; importing the package here keeps
    # the driver import confined to adapters/ while making the registry complete.
    import sobres.data.storage.adapters  # noqa: F401


def url_scheme(url: str) -> str:
    scheme, sep, _ = url.partition("://")
    if not sep:
        raise ConfigurationError(
            f"storage URL {url!r} has no scheme",
            hint="use a URL such as sqlite:////path/to/sobres.db",
        )
    return scheme.split("+", 1)[0].lower()


# Backends a release removed, with that version: a URL naming one is refused with the
# way out rather than as an unknown scheme.
REMOVED_BACKENDS: dict[str, str] = {"firestore": "2.0.0"}


def removed_backend_error(scheme: str) -> ConfigurationError | None:
    """The refusal for a removed backend's scheme, or None when the scheme was never removed."""
    version = REMOVED_BACKENDS.get(scheme)
    if version is None:
        return None
    return ConfigurationError(
        f"the {scheme} storage backend was removed in sobres {version}; "
        "sobres keeps its data in a local SQLite database",
        hint="use the default SQLite database: sobres config unset db_url  "
        "(and unset SOBRES_DB_URL if the environment sets it)",
    )


def open_storage(url: str, options: OpenOptions | None = None) -> Storage:
    """Open the backend the URL names. Unknown scheme → exit 3 listing backends."""
    _ensure_adapters_imported()
    scheme = url_scheme(url)
    removed = removed_backend_error(scheme)
    if removed is not None:
        raise removed
    factory = _BACKENDS.get(scheme)
    if factory is None:
        raise ConfigurationError(
            f"no storage backend for URL scheme {scheme!r}",
            hint=f"this build supports: {', '.join(registered_backends())}",
        )
    return factory(url, options or OpenOptions())


def iter_backends() -> Iterator[tuple[str, BackendFactory]]:
    _ensure_adapters_imported()
    yield from _BACKENDS.items()

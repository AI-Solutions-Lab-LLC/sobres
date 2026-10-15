"""``sobres options`` — pre-earnings long-call research (0018), paper only.

Adapters only: earnings events, option chains and the universe come through the ports
in ``sobres.data.options`` and ``sobres.data.universe``, the replay and its gates live in
``sobres.core.options``, and what a run learns is persisted through the storage
repositories (strategy and score versions) and the artifact store (event versions).
Every result carries the research label and the parameters that produced it.

This is a research tool. Nothing here places or sizes a real order, and no output is a
recommendation to trade.
"""

from __future__ import annotations

import getpass
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, ClassVar, Literal
from zoneinfo import ZoneInfo

import pandas as pd
from pydantic import Field, field_validator, model_validator

from sobres.cli.context import Context
from sobres.cli.terminal import terminal_only
from sobres.core.errors import InsufficientDataError, SobresError, StorageError, UsageError
from sobres.core.options.backtest import (
    PortfolioResult,
    run_portfolio,
    summarize_events,
)
from sobres.core.options.calendar import SessionCalendar, nyse_calendar
from sobres.core.options.evaluation import (
    DEFAULT_BLOCK_LENGTH,
    DEFAULT_REGIME_START,
    DEFAULT_RESAMPLES,
    TrainingMode,
    default_grid,
    exploration_grid,
    regime_figures,
)
from sobres.core.options.features import constant_maturity_iv, iv_percentile, iv_rank
from sobres.core.options.models import UniverseMember
from sobres.core.options.pipeline import (
    DEFAULT_HISTORY_START_PRE_REGIME,
    DEFAULT_SCAN_HORIZON_DAYS,
    ENTRY_MAX,
    MIN_RESOLVED,
    EventInputs,
    EventOutcome,
    Rule,
    assign_blocks,
    check_window,
    evaluate_cell,
    evaluate_grid,
    parse_offset,
    parse_spread,
    parse_stop,
    parse_target,
    ramp_cap_from,
    replay_prior,
    scan_events,
    split_events,
    variant_returns,
)
from sobres.core.options.report import ReportEvent, build_report, evidence_conditions
from sobres.core.options.score import (
    COMPONENTS,
    SCORE_V1,
    Scored,
    ScoreNorms,
    calibration_table,
    candidate_status,
)
from sobres.core.options.sector import DEFAULT_WINDOW, hedge_sector_report
from sobres.core.options.sizing import (
    DEFAULT_ACCOUNT_EQUITY,
    DEFAULT_KELLY_FRACTION,
    DEFAULT_PER_NAME_CAP,
    DEFAULT_SLEEVE,
    contract_cost,
    fixed_cap_budget,
    kelly_budget,
    kelly_estimate,
    resolve_sleeve,
    validate_per_name_cap,
    whole_contracts,
)
from sobres.core.options.strategy import SpreadRule
from sobres.core.options.universe import (
    CAP_MAX,
    CAP_MIN,
    DEFAULT_SECTORS,
    UniverseConfig,
    UniverseResult,
    band_counts,
    exclusion_reason,
    resolve_universe,
)
from sobres.data.options.events import EventStore
from sobres.data.options.publication import (
    PublicationStore,
    invalidate_recommendation,
    publish_recommendation,
)
from sobres.data.options.research import STRIKE_BAND, Collected, collect_event_inputs
from sobres.data.storage.base import ModelVersionRecord, PaperPositionRecord
from sobres.data.universe import GICS_SECTORS
from sobres.registry import Params, TickerList, positional, register
from sobres.results import Provenance, RecordsResult, Result
from sobres.settings import all_settings

RESEARCH_LABEL = (
    "research only: not investment advice; paper sleeve, sizes no real money, "
    "nothing here places an order"
)
IV_EXPIRY_LOOKAHEAD_DAYS = 90
"""Days past a month's last session read for ``options iv``: the far expiry is the first
beyond 30 days, and a chain with monthlies only lists one within about 60 more."""
DEFAULT_THRESHOLD = 0.60
SCORE_NAME = "earnings-score"
STRATEGY_NAME = "pre-earnings-long-call"
SECTOR_ETFS: dict[str, str] = {
    "Information Technology": "XLK",
    "Health Care": "XLV",
    "Energy": "XLE",
    "Materials": "XLB",
    "Financials": "XLF",
    "Industrials": "XLI",
    "Utilities": "XLU",
    "Consumer Staples": "XLP",
    "Consumer Discretionary": "XLY",
    "Communication Services": "XLC",
    "Real Estate": "XLRE",
}
DEFAULT_SEED = 20260928

# fmt: off
_COLUMNS_UNIVERSE = ["ticker", "exchange", "sector", "market_cap_b", "status", "reason", "cap_as_of", "sector_as_of"]  # noqa: E501
_COLUMNS_CALENDAR = ["ticker", "quarter", "version", "release", "session", "status", "available_at", "revised"]  # noqa: E501
_COLUMNS_IV = ["session", "iv30", "near_expiry_days", "far_expiry_days", "reason"]
_COLUMNS_RAMP = ["release", "contract", "iv_entry", "iv_exit", "ramp_points", "net_return_on_debit"]
_COLUMNS_HEDGE_SECTOR = ["rank", "sector", "etf", "beta", "correlation", "observations", "label"]
_COLUMNS_BACKTEST = ["event", "ticker", "season", "release", "entry", "exit", "contract", "entry_ask", "exit_bid", "exit_rule", "status", "net", "return_on_debit", "score", "contracts", "sizing", "reason"]  # noqa: E501
_COLUMNS_SWEEP = ["cell", "entry", "exit", "stop", "target", "expiry", "spread", "n", "mean_return_on_debit"]  # noqa: E501
_COLUMNS_SCORE = ["section", "name", "weight", "mean_value", "unavailable_events", "decile", "n", "score_min", "score_max", "median_return", "mean_return", "hit_rate"]  # noqa: E501
# fmt: on
_NY = ZoneInfo("America/New_York")

# --------------------------------------------------------------------------- #
# Parameter models (design 6.2: each Field states its default and the reason)
# --------------------------------------------------------------------------- #

_SLEEVE = (
    "Paper sleeve as a fraction of --account-equity. Default 0.05: a long-premium trade "
    "can lose most of its premium, so 5% caps the damage at a twentieth of the account. "
    "Above 0.25 is refused unless --allow-large-sleeve is also passed."
)
_EQUITY = (
    "Account equity in USD that --sleeve is a fraction of. Default 100000: a round "
    "reference account, so the default sleeve is the $5,000 the known answers use. "
    "Must be positive."
)
_SLEEVE_USD = (
    "Sleeve in dollars instead of a fraction. Default none, which uses --sleeve. Refused "
    "together with an explicit --sleeve; the same 0.25-of-equity ceiling applies."
)
_LARGE = (
    "Allow a sleeve above 0.25 of account equity. Default off: a quarter of the account "
    "in long premium is the ceiling. When used, the result says the override was used."
)
_CAP = (
    "Most one name may take, as a fraction of the sleeve. Default 0.05: never more than "
    "5% of the sleeve on a single name. Refused above 0.10, with no override."
)
_SIZING = (
    "How a candidate is sized inside the per-name cap. Default fixed-cap: Kelly on three "
    "or four prior events is noisy, so it is opt-in and can only reduce size, never "
    "raise it above the cap."
)
_KELLY = (
    "Fraction of full Kelly, read only with --sizing kelly. Default 0.25: quarter Kelly, "
    "because overbetting compounds worse than underbetting."
)
_TRAINING = (
    "Which history fits and selects. Default current-regime: nothing before "
    "--regime-start is used for any purpose, because pre-regime data may describe a "
    "different volatility environment. pre-regime is opt-in, needs history back to March "
    "2022, fits and selects on events before the regime start, and scores the regime "
    "window once as the held-out block."
)
_REGIME = (
    "First day of the current regime. Default 2025-01-20 (SOBRES_OPTIONS_STUDY_START): "
    "the start of the second Trump term, and under pre-regime the boundary between "
    "training and held-out data."
)
_MARKET = (
    "Listing venues the universe admits. Default us: only names whose primary listing is "
    "Nasdaq, NYSE, NYSE American, NYSE Arca or Cboe BZX; OTC and foreign listings are "
    "excluded as not_us_listed, and a name with no venue as listing_unknown. any: admit every "
    "venue that passes the cap band and sector."
)
IndexName = Literal["nasdaq100", "sp500", "nyse-nasdaq", "all"]
"""``--index`` values; the list matches ``sobres.data.indexes.INDEXES``."""

_INDEX = (
    "Index whose constituents the universe starts from, applied before any per-name lookup "
    "and sent to the earnings calendar as a ticker filter. Default nasdaq100: the Nasdaq-100 "
    "list bundled with sobres, dated in the output (about 100 names instead of every name "
    "on the calendar). sp500: the S&P 500 list. nyse-nasdaq: every common stock with a "
    "primary NYSE or NASDAQ listing (0031). all: every name on the earnings calendar. "
    "Ignored when --tickers is given. Membership is as of the file date, not point-in-time."
)
_DIVERSIFIER = (
    "Deprecated (0030): every GICS sector is admitted by default, so this flag changes "
    "nothing and logs a warning. Use --sectors to filter. Default none."
)
_SECTORS = (
    'GICS sectors the universe admits, comma separated (e.g. "Health Care,Energy"). '
    "Default all: every one of the eleven sectors, no sector is required (0030)."
)
_THRESHOLD = (
    "Score at or above which a candidate is marked above_threshold. Default 0.60 (or the "
    "threshold saved with `options threshold set`): a tenth above the midpoint of the 0-1 "
    "score, chosen before any data, so it stays uncalibrated until the held-out "
    "calibration table exists."
)


class SleeveParams(Params):
    sleeve: float = Field(default=DEFAULT_SLEEVE, gt=0, description=_SLEEVE)
    account_equity: float = Field(default=DEFAULT_ACCOUNT_EQUITY, gt=0, description=_EQUITY)
    sleeve_usd: float | None = Field(default=None, gt=0, description=_SLEEVE_USD)
    allow_large_sleeve: bool = Field(default=False, description=_LARGE)
    per_name_cap: float = Field(default=DEFAULT_PER_NAME_CAP, description=_CAP)
    sizing: Literal["fixed-cap", "kelly"] = Field(default="fixed-cap", description=_SIZING)
    kelly_fraction: float = Field(default=DEFAULT_KELLY_FRACTION, description=_KELLY)

    @field_validator("per_name_cap")
    @classmethod
    def _cap_in_bounds(cls, value: float) -> float:
        try:
            return validate_per_name_cap(value)
        except UsageError as exc:
            raise ValueError(exc.message) from None

    @field_validator("kelly_fraction")
    @classmethod
    def _kelly_in_bounds(cls, value: float) -> float:
        if not 0 < value <= 1:
            raise ValueError("--kelly-fraction must satisfy 0 < k <= 1")
        return value

    @model_validator(mode="after")
    def _sleeve_resolves(self) -> SleeveParams:
        try:
            self.resolved_sleeve()
        except UsageError as exc:
            raise ValueError(exc.message) from None
        return self

    def resolved_sleeve(self) -> float:
        """The sleeve in USD.

        ``--sleeve-usd`` replaces the fraction. The surfaces pass every field, defaults
        included, so a fraction still at its default does not conflict with it; any other
        fraction given together with ``--sleeve-usd`` is refused.
        """
        return resolve_sleeve(
            sleeve=self.sleeve
            if self.sleeve_usd is None or self.sleeve != DEFAULT_SLEEVE
            else None,
            sleeve_usd=self.sleeve_usd,
            account_equity=self.account_equity,
            allow_large_sleeve=self.allow_large_sleeve,
        )


class RegimeParams(Params):
    training: Literal["current-regime", "pre-regime"] = Field(
        default="current-regime", description=_TRAINING
    )
    regime_start: date = Field(default=DEFAULT_REGIME_START, description=_REGIME)


class SectorParams(Params):
    diversifier_sector: str = Field(default="none", description=_DIVERSIFIER)
    sectors: str = Field(default="all", description=_SECTORS)
    market: Literal["us", "any"] = Field(default="us", description=_MARKET)
    index: IndexName = Field(default="nasdaq100", description=_INDEX)

    @field_validator("diversifier_sector")
    @classmethod
    def _known_sector(cls, value: str) -> str:
        text = value.strip()
        if text.lower() == "none":
            return "none"
        match = next((s for s in GICS_SECTORS if s.lower() == text.lower()), None)
        if match is None:
            raise ValueError(
                f"--diversifier-sector must be none or one of: {', '.join(GICS_SECTORS)}"
            )
        return match

    @field_validator("sectors")
    @classmethod
    def _known_sectors(cls, value: str) -> str:
        return ",".join(parse_sectors(value)) if value.strip().lower() != "all" else "all"


def parse_sectors(value: str) -> tuple[str, ...]:
    """``all`` or a comma-separated list of GICS sector names, matched case-insensitively."""
    text = value.strip()
    if text.lower() == "all":
        return tuple(GICS_SECTORS)
    found: list[str] = []
    for part in (t.strip() for t in text.split(",") if t.strip()):
        match = next((s for s in GICS_SECTORS if s.lower() == part.lower()), None)
        if match is None:
            raise ValueError(f"--sectors: {part!r} is not one of: {', '.join(GICS_SECTORS)}")
        if match not in found:
            found.append(match)
    if not found:
        raise ValueError("--sectors needs at least one sector, or all")
    return tuple(found)


def sector_filter(p: SectorParams, ctx: Context) -> str:
    """The ``--sectors`` value in effect; a deprecated ``--diversifier-sector`` only warns."""
    if p.diversifier_sector != "none":
        ctx.log.warning(
            "options.deprecated_flag",
            flag="--diversifier-sector",
            value=p.diversifier_sector,
            note="every sector is admitted by default (0030); use --sectors to filter",
        )
    return p.sectors


class WindowParams(Params):
    start: date | None = Field(
        default=None,
        description=(
            "First release date to include. Default: the regime start under current-regime, "
            "March 2022 under pre-regime, because the ramp needs three earlier events."
        ),
    )
    end: date | None = Field(
        default=None, description="Last release date to include. Default: today."
    )
    tickers: TickerList | None = Field(
        default=None,
        description="Restrict to these tickers. Default: every name the universe admits.",
    )


class RuleParams(Params):
    entry: str = Field(
        default="T-10",
        description=(
            "Entry session, counted back from the release date. Default T-10: far enough "
            "ahead to catch the IV ramp, close enough that few sessions of theta are paid. "
            "Must fall inside T-15..T-5."
        ),
    )
    exit: str = Field(
        default="T-1",
        description=(
            "Scheduled exit session. Default T-1: the last close before the release, so the "
            "position never holds through it. Must come after the entry."
        ),
    )
    stop: str = Field(
        default="none",
        description=(
            "Exit stop: none, iv_no_expansion or a loss like -50%. Default none: the "
            "pre-registered grid decides whether a stop helps."
        ),
    )
    target: str = Field(
        default="none",
        description="Exit target: none or a gain like +100%. Default none, for the same reason.",
    )
    expiry: Literal["after_14d", "first_after"] = Field(
        default="after_14d",
        description=(
            "Expiry rule. Default after_14d: the earliest expiry at least 14 days past the "
            "release, so the option is not a lottery ticket on the print. first_after is a "
            "sensitivity."
        ),
    )
    spread_max: float = Field(
        default=0.05,
        gt=0,
        description=(
            "Widest bid-ask spread allowed at the signal cutoff. Default 0.05: dollars per "
            "share under --spread-kind abs, so wider quotes are skipped, not filled."
        ),
    )
    spread_kind: Literal["abs", "rel_mid"] = Field(
        default="abs",
        description=(
            "Whether --spread-max is dollars (abs) or a fraction of the midpoint (rel_mid). "
            "Default abs."
        ),
    )

    @model_validator(mode="after")
    def _window_and_forms(self) -> RuleParams:
        try:
            check_window(parse_offset(self.entry, "entry"), parse_offset(self.exit, "exit"))
            parse_stop(self.stop)
            parse_target(self.target)
        except UsageError as exc:
            raise ValueError(exc.message) from None
        return self

    def rule(self) -> Rule:
        stop, iv_flag = parse_stop(self.stop)
        return Rule(
            parse_offset(self.entry, "entry"),
            parse_offset(self.exit, "exit"),
            stop,
            parse_target(self.target),
            iv_flag,
            self.expiry,
            SpreadRule(self.spread_kind, self.spread_max),
        )


# --------------------------------------------------------------------------- #
# Shared result shape and helpers
# --------------------------------------------------------------------------- #


class OptionsResult(Result):
    """Every options result: research label first, then the parameters that produced it."""

    report: ClassVar[bool] = True

    parameters: dict[str, Any] = Field(default_factory=dict)
    label: str = "research"
    notes: list[str] = Field(default_factory=list)

    def header_lines(self) -> list[str]:
        lines = [RESEARCH_LABEL, f"label: {self.label}"]
        if self.parameters:
            lines.append(parameter_line(self.parameters))
        return [*lines, *self.notes, *super().header_lines()]


class OptionsTable(OptionsResult, RecordsResult):
    column_kinds: ClassVar[dict[str, str]] = {}


def parameter_line(p: dict[str, Any]) -> str:
    """One line naming the sleeve, cap, training, sector and threshold in effect (EO23)."""
    parts: list[str] = []
    if "sleeve_usd" in p:
        text = (
            f"sleeve ${p['sleeve_usd']:,.0f} ({p['sleeve_fraction']:.4g} of "
            f"${p['account_equity']:,.0f})"
        )
        if p.get("allow_large_sleeve_used"):
            text += ", --allow-large-sleeve used"
        parts.append(text)
        parts.append(f"per-name cap {p['per_name_cap']:.0%}")
        sizing = str(p["sizing"])
        if sizing == "kelly":
            sizing += f" (fraction {p['kelly_fraction']:g})"
        parts.append(f"sizing {sizing}")
    if "training" in p:
        parts.append(f"training {p['training']} from {p['regime_start']}")
    if "sectors" in p:
        parts.append(f"sectors {p['sectors']}")
    if "market" in p:
        parts.append(f"market {p['market']}")
    if "index" in p:
        parts.append(f"index {p['index']}")
    if "threshold" in p:
        parts.append(f"threshold {p['threshold']:.2f} ({p['threshold_state']})")
    return "parameters: " + ", ".join(parts)


def _sleeve_parameters(p: SleeveParams) -> dict[str, Any]:
    usd = p.resolved_sleeve()
    return {
        "sleeve_usd": usd,
        "sleeve_fraction": usd / p.account_equity,
        "account_equity": p.account_equity,
        "allow_large_sleeve_used": bool(
            p.allow_large_sleeve and usd / p.account_equity > 0.25 + 1e-12
        ),
        "per_name_cap": p.per_name_cap,
        "sizing": p.sizing,
        "kelly_fraction": p.kelly_fraction,
    }


def _regime_parameters(p: RegimeParams, sector: SectorParams) -> dict[str, Any]:
    return {
        "training": p.training,
        "regime_start": p.regime_start.isoformat(),
        "diversifier_sector": sector.diversifier_sector,
        "sectors": sector.sectors,
        "market": sector.market,
        "index": sector.index,
    }


def _threshold_state(ctx: Context, threshold: float | None = None) -> tuple[float, str, bool]:
    """The threshold in effect, its state label and whether a calibration table exists.

    A score version is calibrated only once a held-out calibration table has been saved
    for it (EO10); until then every candidate above the threshold is ``uncalibrated``.
    """
    record = ctx.storage.models.get("score", SCORE_NAME, SCORE_V1.version)
    calibrated = bool(record is not None and record.evidence.get("calibrated") is True)
    stored = ctx.storage.thresholds.get(SCORE_V1.version)
    value = (
        threshold if threshold is not None else (stored.threshold if stored else DEFAULT_THRESHOLD)
    )
    return value, ("calibrated" if calibrated else "uncalibrated"), calibrated


def _calendar(start: date, end: date) -> SessionCalendar:
    return nyse_calendar(range(start.year - 1, end.year + 2))


def _history_start(training: TrainingMode, regime_start: date) -> date:
    return regime_start if training == "current-regime" else DEFAULT_HISTORY_START_PRE_REGIME


def _universe_config(
    sector: str,
    history_start: date,
    market: str = "us",
    cap_min: float | None = CAP_MIN,
    cap_max: float | None = CAP_MAX,
) -> UniverseConfig:
    sectors = DEFAULT_SECTORS if sector in ("all", "none") else parse_sectors(sector)
    return UniverseConfig(cap_min, cap_max, sectors, history_start, us_only=market == "us")


def _lookup_failure(source: Any, ticker: str) -> str | None:
    """Why the universe source could not look ``ticker`` up, if it failed (0022, 0027)."""
    reason = getattr(source, "reason", None)
    if callable(reason):
        found: str | None = reason(ticker)
        return found
    return "rate_limited" if ticker in (getattr(source, "refused", {}) or {}) else None


def _num(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(float(value), digits)


@dataclass
class Loaded:
    inputs: list[EventInputs]
    calendar: SessionCalendar
    universe: UniverseConfig
    excluded: dict[str, str]
    members: dict[str, UniverseMember]
    collected: Collected
    notes: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    provider: str = ""
    history_names: int = 0
    """Names the scan's history fetch covered (0 when the load was a single fetch)."""
    skipped: dict[str, str] = field(default_factory=dict)
    """Names a provider failure kept out of the run, with the reason (0027)."""


def _progress(ctx: Context) -> Callable[[float, str], None]:
    """``ctx.report_progress`` plus a stderr note at the first step and each 10% when
    interactive, so an hour-long collection does not look hung (#177)."""
    shown = -1

    def report(fraction: float, message: str) -> None:
        nonlocal shown
        ctx.report_progress(fraction, message)
        step = int(fraction * 10 + 1e-9)
        if getattr(ctx, "interactive", False) and (shown < 0 or step > shown):
            shown = step
            ctx.note(f"options: {fraction:.0%} ({message})")

    return report


def _short(error: str, limit: int = 120) -> str:
    """One line of a provider error for a result note (#180)."""
    line = " ".join(error.split())
    return line if len(line) <= limit else line[: limit - 3] + "..."


@dataclass
class Admitted:
    """The universe resolved over a set of names (shared by every universe command)."""

    source: Any
    included: dict[str, UniverseMember]
    excluded: dict[str, str]
    reasons: dict[str, str]
    """Names the universe source failed to look up, with the reason (0022, 0027)."""
    resolved: UniverseResult


def _admit(ctx: Context, names: Sequence[str], as_of: date, universe: UniverseConfig) -> Admitted:
    """Look ``names`` up and apply the cap band, sector and listing gate (0018, 0026)."""
    source = ctx.universe_source()
    members, missing = source.members(list(names), as_of)
    reasons = {t: r for t in missing if (r := _lookup_failure(source, t))}
    if reasons and len(reasons) == len(names) and getattr(source, "last_refusal", None):
        raise source.last_refusal  # every name failed: not a per-name problem
    resolved = resolve_universe(members, universe)
    excluded = dict(resolved.excluded)
    excluded.update({t: reasons.get(t, "no_cap_or_sector") for t in missing})
    included = {m.security_id: m for m in members if m.security_id in resolved.included}
    return Admitted(source, included, excluded, reasons, resolved)


def _load(
    ctx: Context,
    *,
    start: date,
    end: date,
    tickers: Sequence[str] | None,
    sector: str,
    history_start: date,
    forward: tuple[date, date] | None = None,
    as_of: date | None = None,
    market: str = "us",
    index: str = "all",
) -> Loaded:
    """Fetch events, resolve the universe, then collect the sessions each event needs.

    With ``forward`` (the scan) the calendar is read in two steps: the forward window first,
    then, once the universe is resolved, ``[history_start, as_of]`` for the admitted names
    only. Without it (backtest, sweep) one fetch covers ``[start, end]``.
    """
    earnings = ctx.earnings_source()
    members_of = None if tickers is not None else ctx.index_members(index)
    if tickers is not None:
        wanted: list[str] | None = sorted(set(tickers))
    else:
        wanted = None if members_of is None else sorted(members_of.tickers)
    window = forward or (start, end)
    fetched = earnings.events(window[0], window[1], tickers=wanted)
    if members_of is not None:  # filtered again in case a calendar ignores the ticker filter
        fetched = [v for v in fetched if members_of.contains(v.security_id)]
    if not fetched:
        raise InsufficientDataError(
            f"no earnings events between {window[0]} and {window[1]}",
            hint="widen the window (--horizon-days, --from/--to, --start/--end), "
            "or check the earnings provider with `sobres doctor`",
        )
    universe = _universe_config(sector, history_start, market)
    names = sorted({v.security_id for v in fetched})
    found = _admit(ctx, names, as_of if forward is not None and as_of else end, universe)
    source, reasons, resolved = found.source, found.reasons, found.resolved
    excluded, included = found.excluded, found.included
    if not included:
        raise InsufficientDataError(
            "the universe admits none of the names with events in this window",
            hint="check --tickers, --diversifier-sector and `options universe`",
        )
    versions = fetched
    history_names = 0
    if forward is not None:
        assert as_of is not None
        admitted = sorted(included)
        history_names = len(admitted)
        versions = [v for v in fetched if v.security_id in included]
        versions += earnings.events(history_start, as_of, tickers=admitted)
    calendar = _calendar(start, end)
    options = ctx.options_source()
    collected = collect_event_inputs(
        options,
        versions,
        included,
        calendar,
        ctx.underlying_closes,
        ctx.request_budget(),
        progress=_progress(ctx),
    )
    notes: list[str] = []
    if members_of is not None:
        notes.append(members_of.note())
    skipped = dict(reasons)
    for security in collected.failed:
        skipped[security] = next(
            r for k, r in collected.skipped.items() if k.startswith(f"{security}-")
        )
    if skipped:
        errors = {**getattr(source, "failed", {}), **collected.failed}
        for t, r in sorted(skipped.items()):
            ctx.log.warning("options.name_skipped", ticker=t, reason=r, error=errors.get(t, ""))
        noun = "name" if len(skipped) == 1 else "names"
        listed = ", ".join(
            f"{t} ({r}: {_short(errors[t])})" if errors.get(t) else f"{t} ({r})"
            for t, r in sorted(skipped.items())
        )
        notes.append(
            f"{len(skipped)} {noun} skipped after provider errors: {listed}; the rest of the "
            "run is complete. Retry later, or narrow with --index or --tickers"
        )
    if collected.truncated:
        notes.append(
            f"data incomplete: {collected.truncated}; later events are marked "
            "request_budget_exhausted"
        )
    if resolved.flags:
        notes.append("universe inputs flagged: " + ", ".join(sorted(resolved.flags)))
    notes.append(
        "not available from the adapters in this change, so not scored: option volume, open "
        "interest, a 252-session IV history, a macro calendar, Greeks other than vendor delta"
    )
    return Loaded(
        collected.inputs,
        calendar,
        universe,
        excluded,
        included,
        collected,
        notes,
        sorted(resolved.flags),
        str(getattr(options, "name", "")),
        history_names,
        skipped,
    )


def _provenance(loaded: Loaded, start: date, end: date) -> Provenance:
    return Provenance(
        provider=loaded.provider or None,
        start=start.isoformat(),
        end=end.isoformat(),
        notes=[f"provider requests spent: {loaded.collected.requests_spent}"],
    )


def _window(p: WindowParams, regime: RegimeParams, ctx: Context) -> tuple[date, date, date]:
    history = _history_start(regime.training, regime.regime_start)
    start = p.start or history
    end = p.end or ctx.today()
    if regime.regime_start > end:
        raise UsageError(
            f"--regime-start {regime.regime_start} is after the run's end date {end}",
            hint="pass an earlier --regime-start or a later --end",
        )
    if end < start:
        raise UsageError(f"the window ends ({end}) before it starts ({start})")
    return start, end, history


def _check_pre_regime(training: str, loaded: Loaded, regime_start: date, start: date) -> None:
    """A pre-regime run whose provider cannot reach back says so, never shortens (OB13)."""
    if training != "pre-regime":
        return
    before = [i for i in loaded.inputs if i.latest.release_at.date() < regime_start]
    if not before:
        raise InsufficientDataError(
            f"pre-regime training needs events before {regime_start}, but the provider "
            f"returned none back to {start}",
            hint="use a provider entitlement with history back to March 2022, or run "
            "--training current-regime",
        )


def _row(o: EventOutcome, sized: dict[str, tuple[int, str]]) -> dict[str, Any]:
    contracts, sized_status = sized.get(o.event_id, (0, ""))
    return {
        "event": o.event_id,
        "ticker": o.security_id,
        "season": o.season,
        "release": None if o.release is None else o.release.isoformat(),
        "entry": None if o.entry_day is None else o.entry_day.isoformat(),
        "exit": None if o.exit_day is None else o.exit_day.isoformat(),
        "contract": o.contract_id,
        "entry_ask": _num(o.entry_ask),
        "exit_bid": _num(o.exit_bid),
        "exit_rule": o.exit_rule,
        "status": o.status,
        "net": None if o.result is None else _num(o.result.net),
        "return_on_debit": _num(o.return_on_debit),
        "score": None if o.score is None else _num(o.score.score),
        "contracts": contracts,
        "sizing": sized_status,
        "reason": ", ".join(o.reasons),
    }


def _report_events(outcomes: Sequence[EventOutcome], entry_k: int) -> list[ReportEvent]:
    return [
        ReportEvent(
            o.event_id,
            o.season,
            o.sector,
            "unavailable",
            f"T-{entry_k}",
            o.eligible,
            o.filled,
            "none" if o.status == "none" else o.status,  # type: ignore[arg-type]
            o.return_on_debit,
            None if o.result is None else o.result.net,
            o.primary_reason,
        )
        for o in outcomes
    ]


def _save_model(
    ctx: Context,
    kind: str,
    name: str,
    spec: dict[str, Any],
    evidence: dict[str, Any],
    state: str,
) -> tuple[int, str]:
    """Save a version (reusing an identical spec) and move it to ``state`` with evidence.

    A promoted or retired version keeps its state: a re-run never demotes an owner's choice.
    """
    repo = ctx.storage.models
    existing = [r for r in repo.list(kind) if r.name == name]
    match = next((r for r in existing if r.spec == spec), None)
    if match is None:
        version = max((r.version for r in existing), default=0) + 1
        repo.save(ModelVersionRecord(kind, name, version, spec))
        current_state = "draft"
    else:
        version, current_state = match.version, match.state
    if current_state in ("promoted", "retired"):
        return version, current_state
    repo.set_state(kind, name, version, state, evidence)
    return version, state


# --------------------------------------------------------------------------- #
# options universe
# --------------------------------------------------------------------------- #


class OptionsUniverseParams(SectorParams):
    as_of: date | None = Field(default=None, description="Cutoff for the universe. Default: today.")
    cap_min: float = Field(
        default=CAP_MIN,
        gt=0,
        description="Smallest market cap admitted, in USD. Default 5e9: below it quotes are thin.",
    )
    cap_max: float = Field(
        default=CAP_MAX,
        gt=0,
        description=(
            "Largest market cap admitted, in USD. Default 200e9: the largest names hold the "
            "tightest, most crowded implied volatility. See --no-cap-ceiling."
        ),
    )
    no_cap_ceiling: bool = Field(
        default=False, description="Admit any market cap above --cap-min. Default off."
    )
    tickers: TickerList | None = Field(
        default=None,
        description="Names to resolve. Default: every name with earnings inside --window-days.",
    )
    window_days: int = Field(
        default=DEFAULT_SCAN_HORIZON_DAYS,
        ge=1,
        description="Days ahead of --as-of to look for earnings when --tickers is not given. "
        f"Default {DEFAULT_SCAN_HORIZON_DAYS}: the same window `scan` reads.",
    )

    @model_validator(mode="after")
    def _band(self) -> OptionsUniverseParams:
        if not self.no_cap_ceiling and self.cap_max < self.cap_min:
            raise ValueError("--cap-max must not be below --cap-min")
        return self


class OptionsUniverseTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "ticker": "text",
        "exchange": "text",
        "sector": "text",
        "status": "text",
        "reason": "text",
        "cap_as_of": "text",
        "sector_as_of": "text",
        "market_cap_b": "value",
    }
    coverage: dict[str, int] = Field(default_factory=dict)
    band_counts: dict[str, int] = Field(default_factory=dict)
    flags: list[str] = Field(default_factory=list)

    def header_lines(self) -> list[str]:
        cover = ", ".join(f"{k} {v}" for k, v in self.coverage.items())
        bands = ", ".join(f"{k}: {v}" for k, v in self.band_counts.items())
        lines = [
            *super().header_lines(),
            f"coverage: {cover}",
            f"eligible at each cap ceiling: {bands}",
        ]
        if self.flags:
            lines.append("flags: " + ", ".join(self.flags))
        return lines


@register(
    "options.universe",
    "The names the strategy may trade at a cutoff, with counts at each cap ceiling.",
    result=OptionsUniverseTable,
    example="options universe --as-of 2026-08-01",
)
def universe(p: OptionsUniverseParams, ctx: Context) -> OptionsUniverseTable:
    as_of = p.as_of or ctx.today()
    index_note: str | None = None
    if p.tickers:
        names = sorted(p.tickers)
        if p.index != "all":
            index_note = f"--tickers given; --index not applied (would have been {p.index})"
    else:
        members_of = ctx.index_members(p.index)
        window = ctx.earnings_source().events(
            as_of,
            as_of + timedelta(days=p.window_days),
            tickers=None if members_of is None else sorted(members_of.tickers),
        )
        names = sorted(
            {
                v.security_id
                for v in window
                if members_of is None or members_of.contains(v.security_id)
            }
        )
        index_note = None if members_of is None else members_of.note()
    if not names:
        raise InsufficientDataError(
            f"no earnings events within {p.window_days} days of {as_of}",
            hint="pass --tickers, or widen --window-days",
        )
    source = ctx.universe_source()
    members, missing = source.members(names, as_of)
    reasons = {t: r for t in missing if (r := _lookup_failure(source, t))}
    refused = {t for t, r in reasons.items() if r == "rate_limited"}
    failed = sorted(t for t, r in reasons.items() if r == "provider_error")
    if reasons and not members and len(reasons) == len(names):
        last = getattr(source, "last_refusal", None)
        if last is not None:
            raise last
    cfg = _universe_config(sector_filter(p, ctx), DEFAULT_REGIME_START, p.market)
    cfg = replace(cfg, cap_min=p.cap_min, cap_max=None if p.no_cap_ceiling else p.cap_max)
    resolved = resolve_universe(members, cfg)
    by_id = {m.security_id: m for m in members}
    rows: list[dict[str, Any]] = []
    for m in sorted(members, key=lambda m: m.security_id):
        reason = exclusion_reason(m, cfg)
        rows.append(
            {
                "ticker": m.security_id,
                "exchange": m.exchange,
                "sector": m.sector,
                "market_cap_b": round(m.market_cap / 1e9, 3),
                "status": "excluded" if reason else "included",
                "reason": reason or "",
                "cap_as_of": m.cap_as_of,
                "sector_as_of": m.sector_as_of,
            }
        )
    rows.extend(
        {
            "ticker": t,
            "exchange": None,
            "sector": None,
            "market_cap_b": None,
            "status": "unavailable",
            "reason": reasons.get(t, "no_cap_or_sector"),
            "cap_as_of": None,
            "sector_as_of": None,
        }
        for t in missing
        if t not in by_id
    )
    coverage = dict(resolved.coverage)
    if len(missing) - len(reasons):
        coverage["no_cap_or_sector"] = len(missing) - len(reasons)
    if refused:
        coverage["rate_limited"] = len(refused)
    if failed:
        coverage["provider_error"] = len(failed)
    notes = [f"as of {as_of}; sectors admitted: {', '.join(cfg.sectors)}"]
    if index_note:
        notes.append(index_note)
    if refused:
        noun = "name" if len(refused) == 1 else "names"
        notes.append(
            f"{len(refused)} {noun} not resolved: rate limited by yfinance "
            f"after {ctx.retry_policy().attempts} attempts; retry later or pass fewer tickers"
        )
        first = refused_errors[min(refused)] if (refused_errors := source.refused) else None
        if first:
            notes.append(first.replace("\n  next:", "; next:"))
    if failed:
        noun = "name" if len(failed) == 1 else "names"
        notes.append(f"{len(failed)} {noun} failed: {', '.join(failed)}; the rest resolved")
    if resolved.flags:
        notes.append(
            "market cap and sector are current values, not point-in-time: "
            + ", ".join(sorted(resolved.flags))
        )
    return OptionsUniverseTable(
        rows=rows,
        columns=_COLUMNS_UNIVERSE,
        parameters={
            "diversifier_sector": p.diversifier_sector,
            "sectors": p.sectors,
            "market": p.market,
            "index": p.index,
        },
        notes=notes,
        coverage=coverage,
        band_counts=band_counts(members, cfg),
        flags=sorted(resolved.flags),
        provenance=Provenance(provider=str(getattr(ctx.universe_source(), "name", "")) or None),
    )


# --------------------------------------------------------------------------- #
# options calendar
# --------------------------------------------------------------------------- #


class OptionsCalendarParams(Params):
    from_date: date = Field(alias="from", description="First release date to list.")
    to_date: date = Field(alias="to", description="Last release date to list.")
    tickers: TickerList | None = Field(
        default=None, description="Restrict to these tickers. Default: every name in the feed."
    )

    @model_validator(mode="after")
    def _ordered(self) -> OptionsCalendarParams:
        if self.to_date < self.from_date:
            raise ValueError("--to must not be before --from")
        return self


class OptionsCalendarTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "ticker": "text",
        "quarter": "text",
        "release": "text",
        "session": "text",
        "status": "text",
        "available_at": "text",
        "version": "int",
    }
    artifact_id: str = ""
    revised_events: int = 0

    def header_lines(self) -> list[str]:
        return [
            *super().header_lines(),
            f"stored as event artifact {self.artifact_id}",
            f"{self.revised_events} event(s) changed their release date between versions",
        ]


@register(
    "options.calendar",
    "Earnings events with every retained version, stored as an immutable artifact.",
    result=OptionsCalendarTable,
    example="options calendar --from 2026-05-01 --to 2026-08-31",
)
def calendar(p: OptionsCalendarParams, ctx: Context) -> OptionsCalendarTable:
    source = ctx.earnings_source()
    versions = source.events(
        p.from_date, p.to_date, tickers=None if p.tickers is None else sorted(set(p.tickers))
    )
    store = EventStore(ctx.options_artifacts_dir(), clock=ctx.clock)
    ingest = store.store_versions(
        versions,
        provider=source.name,
        dataset="earnings calendar",
        entitlement=source.name,
        window=(p.from_date, p.to_date),
    )
    rows: list[dict[str, Any]] = []
    revised: set[tuple[str, str]] = set()
    previous: dict[tuple[str, str], date] = {}
    for v in sorted(versions, key=lambda v: (v.security_id, v.fiscal_quarter, v.version)):
        key = (v.security_id, v.fiscal_quarter)
        release = v.release_at.astimezone(_NY).date()
        changed = key in previous and previous[key] != release
        if changed:
            revised.add(key)
        previous[key] = release
        rows.append(
            {
                "ticker": v.security_id,
                "quarter": v.fiscal_quarter,
                "version": v.version,
                "release": release.isoformat(),
                "session": v.session,
                "status": v.status,
                "available_at": v.available_at.isoformat(),
                "revised": changed,
            }
        )
    return OptionsCalendarTable(
        rows=rows,
        columns=_COLUMNS_CALENDAR,
        artifact_id=ingest.record.artifact_id,
        revised_events=len(revised),
        provenance=Provenance(
            provider=source.name, start=p.from_date.isoformat(), end=p.to_date.isoformat()
        ),
    )


# --------------------------------------------------------------------------- #
# options iv
# --------------------------------------------------------------------------- #


class OptionsIvParams(Params):
    ticker: str = positional(description="Underlying ticker, e.g. ALFA.")
    lookback: int = Field(
        default=252,
        ge=2,
        description=(
            "Sessions of 30-day ATM IV to build. Default 252: one trading year, the window "
            "IV rank and percentile need before they are reported."
        ),
    )
    as_of: date | None = Field(default=None, description="Last session. Default: today.")

    @field_validator("ticker")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.strip().upper()


class OptionsIvTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "session": "text",
        "reason": "text",
        "iv30": "value",
        "near_expiry_days": "int",
        "far_expiry_days": "int",
    }
    current: float | None = None
    rank: float | None = None
    rank_reason: str | None = None
    percentile: float | None = None
    percentile_reason: str | None = None

    def header_lines(self) -> list[str]:
        cur = "unavailable" if self.current is None else f"{self.current:.4f}"
        rank = self.rank_reason or f"{self.rank:.1f}" if self.rank is not None else self.rank_reason
        pct = (
            self.percentile_reason or f"{self.percentile:.1f}"
            if self.percentile is not None
            else self.percentile_reason
        )
        return [
            *super().header_lines(),
            f"latest 30-day ATM IV: {cur}; IV rank: {rank}; IV percentile: {pct}",
        ]


@register(
    "options.iv",
    "30-day constant-maturity ATM implied volatility, with IV rank and percentile.",
    result=OptionsIvTable,
    example="options iv ALFA --lookback 60 --as-of 2026-08-04",
)
def iv(p: OptionsIvParams, ctx: Context) -> OptionsIvTable:
    end = p.as_of or ctx.today()
    cal = _calendar(end - timedelta(days=int(p.lookback * 1.6) + 10), end)
    sessions = [cal.session_before(end + timedelta(days=1), k) for k in range(p.lookback, 0, -1)]
    options = ctx.options_source()
    budget = ctx.request_budget()
    closes = dict(ctx.underlying_closes(p.ticker, sessions[0], sessions[-1]))
    listed: dict[tuple[int, int], list[Any]] = {}
    rows: list[dict[str, Any]] = []
    values: list[float] = []
    stopped = False
    report = _progress(ctx)
    for index, session in enumerate(sessions):
        close = closes.get(session)
        reason = ""
        points: list[tuple[float, float]] = []
        near = far = None
        if close is None:
            reason = "no_close"
        elif stopped:
            reason = "request_budget_exhausted"
        else:
            month = (session.year, session.month)
            if month not in listed:
                in_month = [s for s in sessions if (s.year, s.month) == month]
                around = [closes[s] for s in in_month if s in closes]
                bounded = options.contracts(
                    p.ticker,
                    in_month[0],
                    expiry_from=in_month[0],
                    expiry_to=in_month[-1] + timedelta(days=IV_EXPIRY_LOOKAHEAD_DAYS),
                    strike_min=min(around) * (1 - STRIKE_BAND) if around else None,
                    strike_max=max(around) * (1 + STRIKE_BAND) if around else None,
                )
                listed[month] = [c for c in bounded if c.right == "C"]
            calls = [c for c in listed[month] if c.expiry > session]
            expiries = sorted({c.expiry for c in calls})
            below = [e for e in expiries if (e - session).days <= 30]
            above = [e for e in expiries if (e - session).days > 30]
            for expiry in ([below[-1]] if below else []) + ([above[0]] if above else []):
                atm = min(
                    (c for c in calls if c.expiry == expiry),
                    key=lambda c: (abs(c.strike - close), c.strike),
                )
                batch = options.eod_quotes([atm.vendor_id], session, budget)
                got = next((o.quote for o in batch.observations), None)
                if got is not None and got.iv is not None:
                    points.append(((expiry - session).days, got.iv))
                if batch.checkpoint is not None:
                    stopped = True
            near = int(points[0][0]) if points else None
            far = int(points[-1][0]) if len(points) > 1 else None
            feature = constant_maturity_iv(points)
            if feature.value is not None:
                values.append(feature.value)
                rows.append(
                    {
                        "session": session.isoformat(),
                        "iv30": _num(feature.value),
                        "near_expiry_days": near,
                        "far_expiry_days": far,
                        "reason": "",
                    }
                )
                continue
            reason = feature.reason or "unavailable"
        rows.append(
            {
                "session": session.isoformat(),
                "iv30": None,
                "near_expiry_days": near,
                "far_expiry_days": far,
                "reason": reason,
            }
        )
        report((index + 1) / len(sessions), f"iv {session}")
    current = values[-1] if values else None
    rank: float | None = None
    pct: float | None = None
    rank_reason: str | None = "no IV observations"
    pct_reason: str | None = "no IV observations"
    if current is not None:
        history = values[:-1]
        r = iv_rank(current, history, min_history=min(252, p.lookback - 1))
        q = iv_percentile(current, history, min_history=min(252, p.lookback - 1))
        rank, rank_reason = r.value, r.reason
        pct, pct_reason = q.value, q.reason
    return OptionsIvTable(
        rows=rows,
        columns=_COLUMNS_IV,
        current=current,
        rank=rank,
        rank_reason=rank_reason,
        percentile=pct,
        percentile_reason=pct_reason,
        notes=[
            f"{len(values)} of {len(sessions)} sessions had a bracketing pair of expiries; "
            "the rest are listed with their reason and are never zero-filled"
        ],
        provenance=Provenance(
            provider=str(getattr(options, "name", "")) or None,
            start=sessions[0].isoformat(),
            end=sessions[-1].isoformat(),
            notes=[f"provider requests spent: {budget.spent}"],
        ),
    )


# --------------------------------------------------------------------------- #
# options ramp
# --------------------------------------------------------------------------- #


class OptionsRampParams(Params):
    ticker: str = positional(description="Underlying ticker, e.g. ALFA.")
    entry: str = Field(default="T-10", description="Entry session. Default T-10, inside T-15..T-5.")
    exit: str = Field(
        default="T-1",
        description="Exit session. Default T-1, the last close before the release.",
    )
    expiry: Literal["after_14d", "first_after"] = Field(
        default="after_14d", description="Expiry rule. Default after_14d."
    )
    regime_start: date = Field(default=DEFAULT_REGIME_START, description=_REGIME)
    as_of: date | None = Field(
        default=None, description="Only events released before this day count. Default: today."
    )

    @field_validator("ticker")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def _window(self) -> OptionsRampParams:
        try:
            check_window(parse_offset(self.entry, "entry"), parse_offset(self.exit, "exit"))
        except UsageError as exc:
            raise ValueError(exc.message) from None
        return self


class OptionsRampTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "release": "text",
        "contract": "text",
        "iv_entry": "value",
        "iv_exit": "value",
        "ramp_points": "value",
        "net_return_on_debit": "return",
    }
    status: str = ""
    positive_count: int | None = None
    median_ramp: float | None = None

    def header_lines(self) -> list[str]:
        med = "n/a" if self.median_ramp is None else f"{self.median_ramp:.2f} IV points"
        return [
            *super().header_lines(),
            f"ramp history: {self.status}; positive {self.positive_count}; median {med}",
        ]


@register(
    "options.ramp",
    "IV ramp per prior event under one entry, exit and expiry rule.",
    result=OptionsRampTable,
    example="options ramp ALFA --entry T-10 --exit T-1",
)
def ramp(p: OptionsRampParams, ctx: Context) -> OptionsRampTable:
    from sobres.core.options.features import PriorEventIv, ramp_history

    end = p.as_of or ctx.today()
    if p.regime_start > end:
        raise UsageError(f"--regime-start {p.regime_start} is after {end}")
    loaded = _load(
        ctx,
        start=p.regime_start,
        end=end,
        tickers=[p.ticker],
        sector="none",
        history_start=p.regime_start,
    )
    rule = Rule(parse_offset(p.entry, "entry"), parse_offset(p.exit, "exit"), expiry=p.expiry)
    rows: list[dict[str, Any]] = []
    priors: list[PriorEventIv] = []
    for inp in loaded.inputs:
        r = replay_prior(inp, rule, loaded.calendar)
        if r is None:
            continue
        priors.append(PriorEventIv(r.release, r.iv_entry, r.iv_exit))
        both = r.iv_entry is not None and r.iv_exit is not None
        rows.append(
            {
                "release": r.release.isoformat(),
                "contract": r.contract_id,
                "iv_entry": _num(r.iv_entry),
                "iv_exit": _num(r.iv_exit),
                "ramp_points": _num(100.0 * (r.iv_exit - r.iv_entry)) if both else None,  # type: ignore[operator]
                "net_return_on_debit": _num(r.net_return),
            }
        )
    history = ramp_history(priors, regime_start=p.regime_start, cutoff=end)
    return OptionsRampTable(
        rows=rows,
        columns=_COLUMNS_RAMP,
        parameters={"training": "current-regime", "regime_start": p.regime_start.isoformat()},
        status=history.status,
        positive_count=history.positive_count,
        median_ramp=history.median_ramp,
        notes=loaded.notes[:1],
        provenance=_provenance(loaded, p.regime_start, end),
    )


# --------------------------------------------------------------------------- #
# options hedge-sector
# --------------------------------------------------------------------------- #


class OptionsHedgeSectorParams(Params):
    proxy: str = Field(
        default="XLK",
        description="Technology proxy ETF the betas are measured against. Default XLK: the "
        "Technology Select Sector SPDR, the standard large-cap technology benchmark.",
    )
    window: int = Field(
        default=DEFAULT_WINDOW,
        ge=30,
        description="Trailing sessions of returns. Default 252: one trading year.",
    )
    as_of: date | None = Field(default=None, description="Last session. Default: today.")

    @field_validator("proxy")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.strip().upper()


class OptionsSectorTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "rank": "int",
        "sector": "text",
        "etf": "text",
        "label": "text",
        "beta": "value",
        "correlation": "value",
        "observations": "int",
    }
    statement: str = ""
    suggested: str | None = None
    any_negative: bool = False

    def header_lines(self) -> list[str]:
        hint = (
            f"lowest beta: {self.suggested}; pass it as --diversifier-sector to admit it "
            "(a suggestion only; this command records nothing)"
            if self.suggested
            else "no sector had enough data to suggest one"
        )
        return [*super().header_lines(), self.statement, hint]


@register(
    "options.hedge_sector",
    "Sector ETF betas and correlations to technology; names a hedge only if beta is negative.",
    result=OptionsSectorTable,
    example="options hedge-sector --window 252 --as-of 2024-12-31",
)
def hedge_sector(p: OptionsHedgeSectorParams, ctx: Context) -> OptionsSectorTable:
    end = p.as_of or ctx.today()
    start = end - timedelta(days=int(p.window * 1.6) + 10)
    prices = ctx.price_provider()
    proxy_frame = prices.get_prices([p.proxy], start, end)
    proxy_returns = proxy_frame[p.proxy].pct_change().dropna()
    etf_returns: dict[str, pd.Series] = {}
    missing: list[str] = []
    for sector, etf in SECTOR_ETFS.items():
        if etf == p.proxy:
            continue
        try:
            frame = prices.get_prices([etf], start, end)
        except SobresError:
            missing.append(f"{sector} ({etf})")
            continue
        etf_returns[sector] = frame[etf].pct_change().dropna()
    if not etf_returns:
        raise InsufficientDataError(
            "no sector ETF returned prices", hint="check the price provider with `sobres doctor`"
        )
    report = hedge_sector_report(etf_returns, proxy_returns, proxy=p.proxy, window=p.window)
    rows = [
        {
            "rank": i + 1,
            "sector": r.sector,
            "etf": SECTOR_ETFS[r.sector],
            "beta": _num(r.beta),
            "correlation": _num(r.correlation),
            "observations": r.n_obs,
            "label": r.label,
        }
        for i, r in enumerate(report.rows)
    ]
    notes = []
    if report.insufficient:
        notes.append(
            "too few overlapping observations: "
            + ", ".join(f"{s} ({n})" for s, n in report.insufficient)
        )
    if missing:
        notes.append("no price history for: " + ", ".join(missing))
    return OptionsSectorTable(
        rows=rows,
        columns=_COLUMNS_HEDGE_SECTOR,
        statement=report.statement,
        suggested=report.suggested,
        any_negative=report.any_negative,
        notes=notes,
        provenance=Provenance(
            provider=getattr(prices, "name", None), start=start.isoformat(), end=end.isoformat()
        ),
    )


# --------------------------------------------------------------------------- #
# options scan
# --------------------------------------------------------------------------- #


class OptionsScanParams(SleeveParams, SectorParams, RegimeParams):
    as_of: date | None = Field(
        default=None,
        description=(
            "Decide with data through this day, for an entry on the next session. Default: today."
        ),
    )
    entry: str | None = Field(
        default=None,
        description=(
            "Keep only rows whose entry is this session offset (for example T-10). Default "
            "none: one row per event whose next-session offset is inside T-15..T-5."
        ),
    )
    exit: str = Field(
        default="T-1",
        description="Scheduled exit session. Default T-1: the last close before the release.",
    )
    expiry: Literal["after_14d", "first_after"] = Field(
        default="after_14d", description="Expiry rule. Default after_14d."
    )
    spread_max: float = Field(
        default=0.05,
        gt=0,
        description=(
            "Widest bid-ask spread allowed. Default 0.05 dollars, so wider quotes are skipped."
        ),
    )
    spread_kind: Literal["abs", "rel_mid"] = Field(
        default="abs",
        description=(
            "Whether --spread-max is dollars (abs) or a fraction of the midpoint. Default abs."
        ),
    )
    threshold: float | None = Field(default=None, ge=0, le=1, description=_THRESHOLD)
    tickers: TickerList | None = Field(
        default=None,
        description="Restrict to these tickers. Default: every name the universe admits.",
    )
    save_run: bool = Field(default=False, description="Record this run in the run history.")
    horizon_days: int | None = Field(
        default=None,
        json_schema_extra={"minimum": 8, "maximum": 60},
        description=(
            f"Calendar days past --as-of to look for releases, 8 to 60. Default "
            f"{DEFAULT_SCAN_HORIZON_DAYS}: T-15 is about 21 calendar days, plus slack for "
            "weekends and holidays. Excludes --from/--to."
        ),
    )
    from_date: date | None = Field(
        default=None,
        alias="from",
        description="First release date to consider. Requires --to; excludes --horizon-days.",
    )
    to_date: date | None = Field(
        default=None, alias="to", description="Last release date to consider. Requires --from."
    )

    @field_validator("horizon_days")
    @classmethod
    def _horizon_in_range(cls, value: int | None) -> int | None:
        if value is not None and not 8 <= value <= 60:
            raise ValueError("--horizon-days must be 8 to 60 calendar days")
        return value

    @model_validator(mode="after")
    def _scan_window(self) -> OptionsScanParams:
        if (self.from_date is None) != (self.to_date is None):
            raise ValueError("--from and --to go together")
        if self.from_date is not None and self.horizon_days is not None:
            raise ValueError("--from/--to excludes --horizon-days")
        if (
            self.from_date is not None
            and self.to_date is not None
            and self.to_date < self.from_date
        ):
            raise ValueError("--to must not be before --from")
        return self

    def window(self, as_of: date) -> tuple[date, date, str]:
        """The forward window ``(first, last, how)``; ``how`` is ``horizon`` or ``explicit``."""
        if self.from_date is not None and self.to_date is not None:
            return self.from_date, self.to_date, "explicit"
        days = self.horizon_days or DEFAULT_SCAN_HORIZON_DAYS
        return as_of + timedelta(days=1), as_of + timedelta(days=days), "horizon"

    @model_validator(mode="after")
    def _forms(self) -> OptionsScanParams:
        try:
            exit_k = parse_offset(self.exit, "exit")
            if self.entry is not None:
                check_window(parse_offset(self.entry, "entry"), exit_k)
            else:
                check_window(ENTRY_MAX, exit_k)  # the exit must fit under the latest entry
        except UsageError as exc:
            raise ValueError(exc.message) from None
        return self


class OptionsScanTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "ticker": "text",
        "release": "text",
        "entry": "text",
        "exit_by": "text",
        "contract": "text",
        "status": "text",
        "reason": "text",
        "label": "text",
        "contracts": "int",
        "call_mid": "price",
        "spread": "price",
        "spread_pct": "pct",
        "max_debit": "price",
        "score": "value",
    }
    threshold: float = DEFAULT_THRESHOLD
    calibrated: bool = False
    skipped: dict[str, str] = Field(default_factory=dict)
    """Names a provider failure kept out of the scan, with the reason (0027)."""

    def header_lines(self) -> list[str]:
        p = self.parameters
        lines = super().header_lines()
        if self.skipped:
            lines = [
                "skipped: " + ", ".join(f"{t} ({r})" for t, r in sorted(self.skipped.items())),
                *lines,
            ]
        if "scan_from" not in p:
            return lines
        first = date.fromisoformat(p["scan_from"])
        last = date.fromisoformat(p["scan_to"])
        how = (
            f"--horizon-days {(last - first).days + 1}"
            if p["scan_window_how"] == "horizon"
            else "--from/--to"
        )
        names = int(p["history_names"])
        noun = "name" if names == 1 else "names"
        return [
            f"scan window: {p['scan_from']} to {p['scan_to']} ({how})",
            f"history: from {p['history_from']} for {names} admitted {noun}",
            *lines,
        ]


@register(
    "options.scan",
    "Events that could enter on the next session, with score components and reasons.",
    result=OptionsScanTable,
    example="options scan --as-of 2026-08-04",
)
def scan(p: OptionsScanParams, ctx: Context) -> OptionsScanTable:
    return _run_scan(p, ctx)[0]


def _run_scan(p: OptionsScanParams, ctx: Context) -> tuple[OptionsScanTable, list[EventOutcome]]:
    """The scan table and, row for row, the outcomes behind it (``options publish`` reuses it)."""
    as_of = p.as_of or ctx.today()
    if p.regime_start > as_of:
        raise UsageError(f"--regime-start {p.regime_start} is after --as-of {as_of}")
    history = _history_start(p.training, p.regime_start)
    threshold, state, calibrated = _threshold_state(ctx, p.threshold)
    first, last, how = p.window(as_of)
    if how == "explicit" and (
        last > as_of + timedelta(days=60) or last < as_of + timedelta(days=8)
    ):
        ctx.log.warning(
            "scan.window.wide",
            detail="rows outside T-15..T-5 will be filtered out by the entry rule",
            scan_from=first.isoformat(),
            scan_to=last.isoformat(),
        )
    loaded = _load(
        ctx,
        start=history,
        end=last,
        tickers=p.tickers,
        sector=sector_filter(p, ctx),
        history_start=history,
        market=p.market,
        index=p.index,
        forward=(first, last),
        as_of=as_of,
    )
    exit_k = parse_offset(p.exit, "exit")
    entry_k = None if p.entry is None else parse_offset(p.entry, "entry")
    spread = parse_spread(f"{p.spread_kind}{p.spread_max:g}")
    saved = ctx.storage.models.get("score", SCORE_NAME, SCORE_V1.version)
    norms = _norms_from(saved.spec) if saved is not None else None
    outcomes = scan_events(
        loaded.inputs,
        loaded.calendar,
        as_of=as_of,
        exit_k=exit_k,
        expiry=p.expiry,
        spread=spread,
        universe=loaded.universe,
        history_start=history,
        norms=norms,
    )
    sleeve = p.resolved_sleeve()
    rows: list[dict[str, Any]] = []
    kept: list[EventOutcome] = []
    for o in outcomes:
        offset = _offset_label(o, loaded.calendar)
        if entry_k is not None and offset != f"T-{entry_k}":
            continue
        kept.append(o)
        row: dict[str, Any] = {
            "ticker": o.security_id,
            "release": None if o.release is None else o.release.isoformat(),
            "entry": offset,
            "exit_by": None if o.exit_day is None else o.exit_day.isoformat(),
            "contract": o.contract_id,
            "call_mid": _num(o.call_mid),
            "spread": _num(o.spread_abs),
            "spread_pct": _num(o.spread_rel),
            "score": None if o.score is None else _num(o.score.score),
            "max_debit": None,
            "contracts": 0,
            "status": "candidate" if o.eligible else "ineligible",
            "label": "research",
            "reason": ", ".join(o.reasons),
        }
        for name in COMPONENTS:
            row[f"c_{name}"] = None if o.score is None else _num(o.score.components[name], 4)
        if o.eligible and o.score is not None and o.entry_ask is not None:
            cost = contract_cost(o.entry_ask)
            if p.sizing == "kelly":
                budget = kelly_budget(
                    kelly_estimate(o.prior_returns, p.kelly_fraction),
                    sleeve=sleeve,
                    per_name_cap=p.per_name_cap,
                    available_cash=sleeve,
                )
            else:
                budget = fixed_cap_budget(
                    sleeve=sleeve, per_name_cap=p.per_name_cap, available_cash=sleeve
                )
            row["contracts"] = whole_contracts(budget, cost)
            row["max_debit"] = _num(cost)
            status = candidate_status(o.score.score, threshold, calibrated=calibrated)
            row["label"] = status.label
            row["status"] = (
                "actionable"
                if status.actionable
                else ("above_threshold" if status.above_threshold else "candidate")
            )
            if status.uncalibrated and status.above_threshold:
                row["status"] = "above_threshold, uncalibrated"
        rows.append(row)
    columns = [
        "ticker",
        "release",
        "entry",
        "exit_by",
        "contract",
        "call_mid",
        "spread",
        "spread_pct",
        "score",
        *[f"c_{n}" for n in COMPONENTS],
        "max_debit",
        "contracts",
        "status",
        "label",
        "reason",
    ]
    parameters = {
        **_sleeve_parameters(p),
        **_regime_parameters(p, p),
        "threshold": threshold,
        "threshold_state": state,
        "scan_from": first.isoformat(),
        "scan_to": last.isoformat(),
        "scan_window_how": how,
        "history_from": history.isoformat(),
        "history_names": loaded.history_names,
    }
    notes = [
        f"decisions use data through {as_of}; quotes are the last close, not a fill",
        *loaded.notes,
    ]
    if not calibrated:
        notes.append(
            "the score has no held-out calibration table yet: candidates at or above the "
            "threshold are above_threshold and uncalibrated, and none is actionable"
        )
    table = OptionsScanTable(
        rows=rows,
        columns=columns,
        parameters=parameters,
        notes=notes,
        threshold=threshold,
        calibrated=calibrated,
        label="research" if not calibrated else "research (calibrated score)",
        provenance=_provenance(loaded, history, as_of),
        skipped=loaded.skipped,
    )
    return table, kept


def _offset_label(o: EventOutcome, calendar: SessionCalendar) -> str | None:
    if o.entry_day is None or o.release is None:
        return None
    k = sum(
        1
        for n in range((o.release - o.entry_day).days)
        if calendar.is_session(o.entry_day + timedelta(days=n))
    )
    return f"T-{k}"


def _norms_from(spec: dict[str, Any]) -> ScoreNorms | None:
    norms = spec.get("norms")
    if not isinstance(norms, dict):
        return None
    return ScoreNorms(
        float(norms["ramp_cap"]), float(norms["volume_ref"]), float(norms["open_interest_ref"])
    )


# --------------------------------------------------------------------------- #
# options backtest
# --------------------------------------------------------------------------- #


class OptionsBacktestParams(RuleParams, WindowParams, SleeveParams, SectorParams, RegimeParams):
    save_run: bool = Field(default=False, description="Record this run in the run history.")


class OptionsBacktestTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "event": "text",
        "ticker": "text",
        "season": "text",
        "release": "text",
        "entry": "text",
        "exit": "text",
        "contract": "text",
        "exit_rule": "text",
        "status": "text",
        "sizing": "text",
        "reason": "text",
        "entry_ask": "price",
        "exit_bid": "price",
        "net": "price",
        "return_on_debit": "return",
        "score": "value",
        "contracts": "int",
    }
    summary: dict[str, Any] = Field(default_factory=dict)
    portfolio: dict[str, Any] = Field(default_factory=dict)
    comparisons: dict[str, float | None] = Field(default_factory=dict)
    conditions: list[str] = Field(default_factory=list)
    report_hash: str = ""


@register(
    "options.backtest",
    "One strategy cell: the event ledger and the paper portfolio layer, with every failure kept.",
    result=OptionsBacktestTable,
    long_running=True,
    example="options backtest --entry T-10 --exit T-1 --end 2026-09-01",
)
def backtest(p: OptionsBacktestParams, ctx: Context) -> OptionsBacktestTable:
    start, end, history = _window(p, p, ctx)
    rule = p.rule()
    loaded = _load(
        ctx,
        start=start,
        end=end,
        tickers=p.tickers,
        sector=sector_filter(p, ctx),
        history_start=history,
        market=p.market,
        index=p.index,
    )
    _check_pre_regime(p.training, loaded, p.regime_start, start)
    events = split_events(loaded.inputs, loaded.calendar)
    blocks = assign_blocks(events, training=p.training, regime_start=p.regime_start)
    pool = frozenset((*blocks.selection, *blocks.heldout))
    outcomes = evaluate_cell(
        loaded.inputs,
        rule,
        loaded.calendar,
        universe=loaded.universe,
        history_start=history,
        norm_ids=frozenset(blocks.selection) or pool,
    )
    trades = [o.trade for o in outcomes if o.trade is not None]
    sleeve = p.resolved_sleeve()
    portfolio: PortfolioResult | None = (
        run_portfolio(
            trades,
            sleeve=sleeve,
            per_name_cap=p.per_name_cap,
            sizing=p.sizing,
            kelly_fraction=p.kelly_fraction,
        )
        if trades
        else None
    )
    sized = {r.event_id: (r.contracts, r.status) for r in portfolio.positions} if portfolio else {}
    results = [o.result for o in outcomes if o.result is not None]
    summary = summarize_events(results)
    returns = {o.event_id: o.return_on_debit if o.status == "resolved" else None for o in outcomes}
    regime_ids = [o.event_id for o in outcomes if o.release and o.release >= p.regime_start]
    figures = regime_figures(returns, regime_ids)
    comparisons = _comparisons(loaded, rule, outcomes, history, pool)
    boundaries = blocks.boundaries
    report = build_report(
        _report_events(outcomes, rule.entry_k),
        comparisons=comparisons,
        calibration=(),
        universe_counts={
            **resolve_universe(loaded.members.values(), loaded.universe).coverage,
            **band_counts(list(loaded.members.values()), loaded.universe),
        },
        boundaries=boundaries,
        seed=DEFAULT_SEED,
        held_out_seasons=len({e.season for e in events if e.event_id in set(blocks.heldout)}),
        min_resolved=MIN_RESOLVED,
    )
    threshold, state, _ = _threshold_state(ctx)
    parameters = {
        **_sleeve_parameters(p),
        **_regime_parameters(p, p),
        "threshold": threshold,
        "threshold_state": state,
    }
    rows = [_row(o, sized) for o in outcomes]
    notes = [
        f"evidence: {report.label}",
        f"events {report.counts['attempted']}, eligible {report.counts['eligible']}, "
        f"filled {report.counts['filled']}, resolved {report.counts['resolved']}, "
        f"unresolved {report.counts['unresolved']}",
        f"regime-only: n {figures.regime_only_n}, mean {_fmt(figures.regime_only_mean)}; "
        f"combined: n {figures.combined_n}, mean {_fmt(figures.combined_mean)} (return on debit)",
        "comparisons (mean return on debit): "
        + ", ".join(f"{k} {_fmt(v)}" for k, v in comparisons.items()),
    ]
    if report.conditions:
        notes.append("not more than research because: " + "; ".join(report.conditions))
    if blocks.note:
        notes.append(blocks.note)
    if portfolio is not None:
        notes.append(
            f"portfolio: ending equity ${portfolio.ending_equity:,.2f} from "
            f"${portfolio.sleeve:,.2f}, "
            f"max drawdown {portfolio.max_drawdown:.1%}, unaffordable {portfolio.unaffordable}, "
            f"max concurrent {portfolio.max_concurrent}; adverse ending equity "
            f"${portfolio.adverse_ending_equity:,.2f}; paper only"
        )
    notes.extend(loaded.notes)
    return OptionsBacktestTable(
        rows=rows,
        columns=_COLUMNS_BACKTEST,
        parameters=parameters,
        notes=notes,
        label=report.label,
        summary={
            "events": summary.n_events,
            "resolved": summary.n_resolved,
            "unresolved": summary.n_unresolved,
            "breached": summary.n_breached,
            "net": _num(summary.net),
            "mean_return_on_debit": _num(summary.mean_return_on_debit),
            "adverse_bound_net": _num(summary.adverse_bound_net),
        },
        portfolio={} if portfolio is None else _portfolio_dict(portfolio),
        comparisons={k: _num(v) for k, v in comparisons.items()},
        conditions=list(report.conditions),
        report_hash=report.content_hash,
        provenance=_provenance(loaded, start, end),
    )


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.4f}"


def _portfolio_dict(r: PortfolioResult) -> dict[str, Any]:
    return {
        "sleeve": _num(r.sleeve),
        "per_name_cap": r.per_name_cap,
        "sizing": r.sizing,
        "ending_equity": _num(r.ending_equity),
        "final_cash": _num(r.final_cash),
        "max_drawdown": _num(r.max_drawdown),
        "max_drawdown_usd": _num(r.max_drawdown_usd),
        "adverse_ending_equity": _num(r.adverse_ending_equity),
        "unaffordable": r.unaffordable,
        "unresolved": r.unresolved,
        "breached": r.breached,
        "max_concurrent": r.max_concurrent,
        "status_counts": dict(r.status_counts),
        "paper_only": r.paper_only,
    }


def _comparisons(
    loaded: Loaded,
    rule: Rule,
    outcomes: Sequence[EventOutcome],
    history: date,
    pool: frozenset[str],
) -> dict[str, float | None]:
    """Cash, the three fill variants and the T-1 and T-2 exits, on the same events."""

    def mean(values: Sequence[float]) -> float | None:
        return sum(values) / len(values) if values else None

    def exit_at(k: int) -> float | None:
        if k >= rule.entry_k:
            return None
        alt = Rule(
            rule.entry_k,
            k,
            rule.stop_pct,
            rule.target_pct,
            rule.iv_no_expansion,
            rule.expiry,
            rule.spread,
        )
        cell = evaluate_cell(
            loaded.inputs,
            alt,
            loaded.calendar,
            universe=loaded.universe,
            history_start=history,
            norm_ids=pool or None,
        )
        return mean(variant_returns(cell, "ask_bid"))

    return {
        "cash": 0.0,
        "conservative": mean(variant_returns(outcomes, "ask_bid")),
        "midpoint": mean(variant_returns(outcomes, "midpoint")),
        "stress": mean(variant_returns(outcomes, "half_spread")),
        "T-1": exit_at(1),
        "T-2": exit_at(2),
    }


# --------------------------------------------------------------------------- #
# options sweep
# --------------------------------------------------------------------------- #


class OptionsSweepParams(WindowParams, SleeveParams, SectorParams, RegimeParams):
    exploration: bool = Field(
        default=False,
        description=(
            "Run the finer exploration grid. Default off: the pre-registered grid is the only "
            "evidence. An exploration run is labelled so in every artifact, is not saved as a "
            "model version, and is refused as evidence for a threshold or a promotion."
        ),
    )
    seed: int = Field(
        default=DEFAULT_SEED,
        description="Bootstrap seed. Default 20260928, fixed before any run so results reproduce.",
    )
    resamples: int = Field(
        default=DEFAULT_RESAMPLES,
        ge=1,
        description="Bootstrap resamples for the best-cell p-value. Default 2000.",
    )
    block_length: int = Field(
        default=DEFAULT_BLOCK_LENGTH,
        ge=1,
        description="Circular block length of the bootstrap. Default 5, fixed before any run.",
    )
    save_run: bool = Field(default=False, description="Record this run in the run history.")


class OptionsSweepTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "cell": "text",
        "entry": "text",
        "exit": "text",
        "stop": "text",
        "target": "text",
        "expiry": "text",
        "spread": "text",
        "n": "int",
        "mean_return_on_debit": "return",
    }
    best_cell: str | None = None
    p_value: float | None = None
    n_cells: int = 0
    manifest_hash: str = ""
    heldout_mean: float | None = None
    strategy_version: int | None = None


@register(
    "options.sweep",
    "Every cell of the pre-registered grid, with a multiplicity-adjusted best cell.",
    result=OptionsSweepTable,
    long_running=True,
    example="options sweep --end 2026-09-01 --resamples 500",
)
def sweep(p: OptionsSweepParams, ctx: Context) -> OptionsSweepTable:
    start, end, history = _window(p, p, ctx)
    loaded = _load(
        ctx,
        start=start,
        end=end,
        tickers=p.tickers,
        sector=sector_filter(p, ctx),
        history_start=history,
        market=p.market,
        index=p.index,
    )
    _check_pre_regime(p.training, loaded, p.regime_start, start)
    grid = exploration_grid() if p.exploration else default_grid()
    ev = evaluate_grid(
        loaded.inputs,
        grid,
        loaded.calendar,
        universe=loaded.universe,
        history_start=history,
        training=p.training,
        regime_start=p.regime_start,
        seed=p.seed,
        resamples=p.resamples,
        block_length=p.block_length,
        exploration=p.exploration,
    )
    rows = [
        {
            "cell": c.cell_id,
            "entry": grid[c.cell_id]["E"],
            "exit": grid[c.cell_id]["X"],
            "stop": grid[c.cell_id]["stop"],
            "target": grid[c.cell_id]["target"],
            "expiry": grid[c.cell_id]["expiry"],
            "spread": grid[c.cell_id]["spread"],
            "n": c.n,
            "mean_return_on_debit": _num(c.mean),
        }
        for c in ev.sweep.cells
    ]
    sleeve = p.resolved_sleeve()
    portfolio: PortfolioResult | None = None
    if ev.best_outcomes:
        trades = [o.trade for o in ev.best_outcomes if o.trade is not None]
        if trades:
            portfolio = run_portfolio(
                trades,
                sleeve=sleeve,
                per_name_cap=p.per_name_cap,
                sizing=p.sizing,
                kelly_fraction=p.kelly_fraction,
            )
    version: int | None = None
    state = ""
    if not p.exploration and ev.best_rule is not None:
        spec = {
            "cell": ev.sweep.best_cell,
            "grid": "default",
            "training": p.training,
            "regime_start": p.regime_start.isoformat(),
            "diversifier_sector": p.diversifier_sector,
            "manifest_hash": ev.sweep.manifest_hash,
        }
        evidence = {
            "n_cells": ev.sweep.n_cells,
            "p_value": ev.sweep.p_value,
            "best_mean": ev.sweep.best_mean,
            "heldout_mean": ev.heldout_mean,
            "heldout_n": ev.heldout_n,
            "selection_events": len(ev.blocks.selection),
            "heldout_events": len(ev.blocks.heldout),
            "seed": ev.sweep.seed,
            "resamples": ev.sweep.resamples,
        }
        version, state = _save_model(
            ctx,
            "strategy",
            STRATEGY_NAME,
            spec,
            evidence,
            "evaluated" if ev.blocks.heldout else "draft",
        )
    threshold, tstate, _ = _threshold_state(ctx)
    parameters = {
        **_sleeve_parameters(p),
        **_regime_parameters(p, p),
        "threshold": threshold,
        "threshold_state": tstate,
    }
    sw = ev.sweep
    notes = [
        f"grid: {'exploration (not evidence)' if p.exploration else 'pre-registered'}; "
        f"{sw.n_cells} cells on {sw.n_events} events, {sw.resamples} resamples, block length "
        f"{sw.block_length}, seed {sw.seed}, manifest {sw.manifest_hash[:12]}",
        f"best cell on the selection pool: {sw.best_cell}, mean {_fmt(sw.best_mean)}, "
        f"multiplicity-adjusted p {_fmt(sw.p_value)}",
        f"selection events {len(ev.blocks.selection)}, held-out events {len(ev.blocks.heldout)}, "
        f"purged {len(ev.blocks.purged)}; held-out block scored once for the best cell: mean "
        f"{_fmt(ev.heldout_mean)} over {ev.heldout_n} resolved",
    ]
    if ev.blocks.note:
        notes.append(ev.blocks.note)
    if (
        len({e for e in ev.blocks.heldout})
        and len(ev.blocks.boundaries)
        and (sum(1 for b in ev.blocks.boundaries if b.role == "test") <= 1)
    ):
        notes.append("the held-out block is a single season: read every held-out number that way")
    if p.exploration:
        notes.append("exploration run: refused as evidence for a threshold or a promotion")
    elif version is not None:
        notes.append(f"saved as strategy version {STRATEGY_NAME} v{version} ({state})")
    if portfolio is not None:
        notes.append(
            f"best cell on the paper sleeve: ending equity ${portfolio.ending_equity:,.2f} from "
            f"${portfolio.sleeve:,.2f}, max drawdown {portfolio.max_drawdown:.1%}"
        )
    notes.extend(loaded.notes)
    return OptionsSweepTable(
        rows=rows,
        columns=_COLUMNS_SWEEP,
        parameters=parameters,
        notes=notes,
        label="exploration" if p.exploration else "research/inconclusive",
        best_cell=sw.best_cell,
        p_value=_num(sw.p_value),
        n_cells=sw.n_cells,
        manifest_hash=sw.manifest_hash,
        heldout_mean=_num(ev.heldout_mean),
        strategy_version=version,
        provenance=_provenance(loaded, start, end),
    )


# --------------------------------------------------------------------------- #
# options score
# --------------------------------------------------------------------------- #


class OptionsScoreParams(WindowParams, SectorParams, RegimeParams):
    version: Literal["v1"] = Field(
        default="v1",
        description="Score version to evaluate. Default v1: equal weights on seven components.",
    )
    save_run: bool = Field(default=False, description="Record this run in the run history.")


class OptionsScoreTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "section": "text",
        "name": "text",
        "weight": "weight",
        "mean_value": "value",
        "unavailable_events": "int",
        "decile": "int",
        "n": "int",
        "score_min": "value",
        "score_max": "value",
        "median_return": "return",
        "mean_return": "return",
        "hit_rate": "pct",
    }
    calibrated: bool = False
    score_version: int = 1


@register(
    "options.score",
    "Score components, weights, the training block and the held-out calibration table.",
    result=OptionsScoreTable,
    long_running=True,
    example="options score --version v1 --end 2026-09-01",
)
def score(p: OptionsScoreParams, ctx: Context) -> OptionsScoreTable:
    start, end, history = _window(p, p, ctx)
    loaded = _load(
        ctx,
        start=start,
        end=end,
        tickers=p.tickers,
        sector=sector_filter(p, ctx),
        history_start=history,
        market=p.market,
        index=p.index,
    )
    _check_pre_regime(p.training, loaded, p.regime_start, start)
    events = split_events(loaded.inputs, loaded.calendar)
    blocks = assign_blocks(events, training=p.training, regime_start=p.regime_start)
    outcomes = evaluate_cell(
        loaded.inputs,
        Rule(),
        loaded.calendar,
        universe=loaded.universe,
        history_start=history,
        norm_ids=frozenset(blocks.selection),
    )
    scored = [o for o in outcomes if o.score is not None]
    held = set(blocks.heldout)
    heldout_rows = [
        Scored(o.event_id, o.score.score, o.return_on_debit)
        for o in scored
        if o.score is not None
        and o.event_id in held
        and o.status == "resolved"
        and o.return_on_debit is not None
    ]
    table = calibration_table(heldout_rows, blocks.selection) if heldout_rows else ()
    rows: list[dict[str, Any]] = []
    for name in COMPONENTS:
        values = [o.score.components[name] for o in scored if o.score is not None]
        rows.append(
            {
                "section": "component",
                "name": name,
                "weight": _num(SCORE_V1.weights[name], 6),
                "mean_value": _num(sum(values) / len(values)) if values else None,
                "unavailable_events": sum(
                    1 for o in scored if o.score is not None and name in o.score.unavailable
                ),
            }
        )
    rows.extend(
        {
            "section": "calibration",
            "decile": c.decile,
            "n": c.n,
            "score_min": _num(c.score_min),
            "score_max": _num(c.score_max),
            "median_return": _num(c.median_return),
            "mean_return": _num(c.mean_return),
            "hit_rate": _num(c.hit_rate),
        }
        for c in table
    )
    ramps = [
        r
        for o in outcomes
        if o.ramp is not None and o.event_id in set(blocks.selection)
        for r in o.ramp.ramps
    ]
    norms = ScoreNorms(ramp_cap_from(ramps), 1_000.0, 5_000.0)
    spec = {
        "version": SCORE_V1.version,
        "weights": dict(SCORE_V1.weights),
        "normalization": SCORE_V1.normalization,
        "norms": {
            "ramp_cap": norms.ramp_cap,
            "volume_ref": norms.volume_ref,
            "open_interest_ref": norms.open_interest_ref,
        },
        "training": p.training,
        "regime_start": p.regime_start.isoformat(),
    }
    conditions = evidence_conditions(
        held_out_seasons=len({o.season for o in outcomes if o.event_id in held}),
        resolved=sum(1 for o in outcomes if o.status == "resolved"),
        min_resolved=MIN_RESOLVED,
        unresolved=sum(1 for o in outcomes if o.status in ("unresolved", "breached")),
        promotion_rule_passed=False,
    )
    calibrated = bool(table) and not conditions
    evidence = {
        "calibrated": calibrated,
        "conditions": list(conditions),
        "calibration": [
            {
                "decile": c.decile,
                "n": c.n,
                "score_min": c.score_min,
                "score_max": c.score_max,
                "median_return": c.median_return,
                "mean_return": c.mean_return,
                "hit_rate": c.hit_rate,
            }
            for c in table
        ],
        "heldout_events": len(blocks.heldout),
        "training_events": len(blocks.selection),
    }
    saved_version, state = _save_model(
        ctx, "score", SCORE_NAME, spec, evidence, "evaluated" if table else "draft"
    )
    notes = [
        f"score v{SCORE_V1.version}: seven components, equal weights "
        f"{1 / len(COMPONENTS):.4f} each, normalization {SCORE_V1.normalization}",
        f"training block: {len(blocks.selection)} events; held-out block: "
        f"{len(blocks.heldout)} events "
        f"({blocks.mode}, regime start {p.regime_start})",
        "a component that cannot be computed scores 0 and is counted under unavailable_events; "
        "it is never imputed",
        (
            "held-out calibration table present and every evidence condition met: rows at or "
            "above a threshold may be marked actionable"
            if calibrated
            else (
                "the held-out calibration table is not enough to calibrate the threshold: "
                + "; ".join(conditions)
                if table
                else "no held-out calibration table"
            )
            + "; the threshold stays uncalibrated and nothing is actionable"
        ),
        f"saved as score version {SCORE_NAME} v{saved_version} ({state})",
    ]
    if blocks.note:
        notes.append(blocks.note)
    notes.extend(loaded.notes)
    threshold, tstate, _ = _threshold_state(ctx)
    return OptionsScoreTable(
        rows=rows,
        columns=_COLUMNS_SCORE,
        parameters={
            **_regime_parameters(p, p),
            "threshold": threshold,
            "threshold_state": tstate,
        },
        notes=notes,
        calibrated=calibrated,
        score_version=saved_version,
        provenance=_provenance(loaded, start, end),
    )


# --------------------------------------------------------------------------- #
# owner actions and the views over what they record (0018 C2b)
# --------------------------------------------------------------------------- #

NOT_A_BROKER = (
    "paper positions are entries you marked by hand; they are not a broker account, "
    "and no order was sent"
)
_ACTOR = (
    "Who is acting, recorded with the event. Default: the operating-system user name, so "
    "the audit trail names a person even when you do not type one."
)


def _actor(value: str | None) -> str:
    if value and value.strip():
        return value.strip()
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return "unknown"


def _end_of_day(day: date) -> datetime:
    return datetime.combine(day, time(23, 59, 59), tzinfo=UTC)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


# --- options models ------------------------------------------------------------------


class OptionsModelsParams(Params):
    kind: Literal["all", "strategy", "score"] = Field(
        default="all", description="Which versions to list. Default all: strategy and score."
    )


class OptionsModelsTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "section": "text",
        "kind": "text",
        "name": "text",
        "version": "int",
        "state": "text",
        "promoted": "text",
        "action": "text",
        "actor": "text",
        "reason": "text",
        "at": "text",
    }
    promoted: dict[str, int] = Field(default_factory=dict)


@register(
    "options.models",
    "Strategy and score versions with their state, and the owner events that changed them.",
    result=OptionsModelsTable,
    example="options models --kind score",
)
def models(p: OptionsModelsParams, ctx: Context) -> OptionsModelsTable:
    repo = ctx.storage.models
    kind = None if p.kind == "all" else p.kind
    versions = repo.list(kind)
    rows: list[dict[str, Any]] = [
        {
            "section": "version",
            "kind": v.kind,
            "name": v.name,
            "version": v.version,
            "state": v.state,
            "promoted": "yes" if v.state == "promoted" else "no",
            "at": _iso(v.updated_at),
        }
        for v in versions
    ]
    rows.extend(
        {
            "section": "event",
            "kind": e.kind,
            "name": e.name,
            "version": e.version,
            "action": e.action,
            "actor": e.actor,
            "reason": e.reason,
            "at": _iso(e.created_at),
        }
        for e in repo.events(kind)
    )
    threshold, tstate, _ = _threshold_state(ctx)
    notes = [
        "a retraining run saves a version but never promotes it; only `options promote` from "
        "a terminal does, and it records who and why",
    ]
    if not versions:
        notes.append(
            "no strategy or score version saved yet; run `options backtest` or `options score`"
        )
    return OptionsModelsTable(
        rows=rows,
        columns=["section", *_COLUMNS_MODELS],
        parameters={"threshold": threshold, "threshold_state": tstate},
        notes=notes,
        promoted={f"{v.kind}:{v.name}": v.version for v in versions if v.state == "promoted"},
    )


_COLUMNS_MODELS = [
    "kind",
    "name",
    "version",
    "state",
    "promoted",
    "action",
    "actor",
    "reason",
    "at",
]


# --- options promote (terminal only) --------------------------------------------------


class OptionsPromoteParams(Params):
    version: int = positional(ge=1, description="Version to promote. It must be evaluated.")
    kind: Literal["strategy", "score"] = Field(
        default="strategy",
        description="Which kind of version. Default strategy: the trade rules, not the score.",
    )
    name: str | None = Field(
        default=None,
        description=(
            f"Version name. Default: {STRATEGY_NAME} for a strategy, {SCORE_NAME} for a score."
        ),
    )
    rollback: bool = Field(
        default=False,
        description=(
            "Return to a version that was promoted before and has passing evidence, instead "
            "of promoting a new one. Default off."
        ),
    )
    reason: str = Field(min_length=1, description="Why you are promoting it. Required, recorded.")
    actor: str | None = Field(default=None, description=_ACTOR)


class OptionsOwnerResult(OptionsResult, RecordsResult):
    column_kinds: ClassVar[dict[str, str]] = {}


@register(
    "options.promote",
    "Promote an evaluated version or roll back to a promoted one, with who and why. Terminal only.",
    result=OptionsOwnerResult,
    terminal_only=True,
    example='options promote 1 --reason "held-out block passed the rule"',
)
def promote(p: OptionsPromoteParams, ctx: Context) -> OptionsOwnerResult:
    terminal_only(ctx, "options promote")
    name = p.name or (STRATEGY_NAME if p.kind == "strategy" else SCORE_NAME)
    actor = _actor(p.actor)
    event_id = uuid.uuid4().hex
    action = "rollback" if p.rollback else "promote"
    record = ctx.storage.models.get(p.kind, name, p.version)
    store = _publication_store(ctx)
    pinned: dict[str, Any] | None = None
    written = None
    if record is not None:
        # artifact first (OP3): the pinned evidence exists before any pointer moves
        written = store.write_model_evidence(
            action=action,
            kind=p.kind,
            name=name,
            version=p.version,
            spec=record.spec,
            evidence=record.evidence,
            actor=actor,
            reason=p.reason,
            event_id=event_id,
        )
        pinned = {"artifact_id": written.artifact_id, "artifact_checksum": written.checksum}
    try:
        activate = ctx.storage.models.rollback if p.rollback else ctx.storage.models.promote
        event = activate(
            p.kind,
            name,
            p.version,
            actor=actor,
            reason=p.reason,
            event_id=event_id,
            evidence=pinned,
        )
    except StorageError as exc:
        if written is not None and written.created:
            store.discard(written.artifact_id)
        raise UsageError(exc.message, hint="`options models` lists each version's state") from None
    return OptionsOwnerResult(
        rows=[
            {
                "event_id": event.id,
                "action": event.action,
                "kind": event.kind,
                "name": event.name,
                "version": event.version,
                "actor": event.actor,
                "reason": event.reason,
                "artifact": (event.detail.get("evidence") or {}).get("artifact_id"),
            }
        ],
        columns=["event_id", "action", "kind", "name", "version", "actor", "reason", "artifact"],
        notes=[
            "one model-change event recorded, with the evidence pinned in a local artifact; "
            "research only, nothing is traded"
        ],
    )


# --- options threshold set (terminal only) --------------------------------------------


class OptionsThresholdSetParams(Params):
    value: float = positional(
        ge=0, le=1, description="Score threshold in [0, 1]. Rows at or above it are candidates."
    )
    score_version: int = Field(
        default=SCORE_V1.version,
        ge=1,
        description="Score version it applies to. Default: the current one, v1.",
    )
    reason: str = Field(min_length=1, description="Why this value. Required, recorded.")
    actor: str | None = Field(default=None, description=_ACTOR)


@register(
    "options.threshold.set",
    "Record the score threshold for a score version, with who and why. Terminal only.",
    result=OptionsOwnerResult,
    terminal_only=True,
    example='options threshold set 0.65 --reason "top decile of the held-out table"',
)
def threshold_set(p: OptionsThresholdSetParams, ctx: Context) -> OptionsOwnerResult:
    terminal_only(ctx, "options threshold set")
    actor = _actor(p.actor)
    try:
        record = ctx.storage.thresholds.set(
            p.score_version, p.value, actor=actor, reason=p.reason, event_id=uuid.uuid4().hex
        )
    except StorageError as exc:
        raise UsageError(exc.message, hint="`options score` saves the score version") from None
    _, tstate, _ = _threshold_state(ctx)
    return OptionsOwnerResult(
        rows=[
            {
                "score_version": record.score_version,
                "threshold": record.threshold,
                "actor": record.actor,
                "reason": record.reason,
            }
        ],
        columns=["score_version", "threshold", "actor", "reason"],
        parameters={"threshold": record.threshold, "threshold_state": tstate},
        notes=[
            f"threshold recorded; it is {tstate}: rows above it stay research-only until a "
            "held-out calibration table exists"
        ],
    )


# --- options recommendations ----------------------------------------------------------

_COLUMNS_RECOMMENDATIONS = [
    "ticker", "quarter", "revision", "status", "state", "label", "score", "above_threshold",
    "contract", "exit_by", "expires_at", "reason", "at",
]  # fmt: skip


class OptionsRecommendationsParams(Params):
    ticker: str | None = Field(default=None, description="Only this underlying. Default: all.")
    quarter: str | None = Field(default=None, description="Only this fiscal quarter, e.g. 2026Q2.")
    history: bool = Field(
        default=False,
        description="Show every retained revision, not just the current one. Default off.",
    )
    threshold: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description=(
            "Score threshold to label against. Default 0.60 unless `options threshold set` "
            "recorded one; 0.60 is uncalibrated until the held-out calibration table exists, "
            "because it was chosen before any data."
        ),
    )
    as_of: date | None = Field(
        default=None, description="Judge expiry at the end of this day. Default: now."
    )

    @field_validator("ticker")
    @classmethod
    def _upper(cls, value: str | None) -> str | None:
        return None if value is None else value.strip().upper()


class OptionsRecommendationsTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "ticker": "text",
        "quarter": "text",
        "revision": "int",
        "status": "text",
        "state": "text",
        "label": "text",
        "score": "value",
        "above_threshold": "text",
        "contract": "text",
        "exit_by": "text",
        "expires_at": "text",
        "reason": "text",
        "at": "text",
    }
    calibrated: bool = False
    actionable: int = 0


@register(
    "options.recommendations",
    "Current recommendations and, with --history, every retained revision. Research only.",
    result=OptionsRecommendationsTable,
    example="options recommendations --history --ticker ALFA",
)
def recommendations(p: OptionsRecommendationsParams, ctx: Context) -> OptionsRecommendationsTable:
    repo = ctx.storage.recommendations
    now = _end_of_day(p.as_of) if p.as_of else ctx.clock()
    threshold, tstate, calibrated = _threshold_state(ctx, p.threshold)
    recorded = ctx.storage.thresholds.get(SCORE_V1.version) is not None
    current = repo.list_current()
    keys = [
        (r.security_id, r.fiscal_quarter)
        for r in current
        if (p.ticker is None or _rec_ticker(r) == p.ticker)
        and (p.quarter is None or r.fiscal_quarter == p.quarter)
    ]
    shown = [x for k in keys for x in (repo.history(*k) if p.history else [repo.current(*k)]) if x]
    latest = {k: repo.current(*k) for k in keys}
    rows: list[dict[str, Any]] = []
    actionable = 0
    for rev in shown:
        payload = rev.payload
        score = payload.get("score")
        above = None if score is None else bool(score >= threshold)
        is_current = latest[(rev.security_id, rev.fiscal_quarter)] == rev
        expired = rev.expires_at is not None and rev.expires_at <= now
        state, label = _recommendation_state(
            rev.status, expired, is_current, above, calibrated and recorded, rev.actionable_at(now)
        )
        actionable += state == "actionable"
        rows.append(
            {
                "ticker": _rec_ticker(rev),
                "quarter": rev.fiscal_quarter,
                "revision": rev.revision,
                "status": rev.status,
                "state": state,
                "label": label,
                "score": _num(score),
                "above_threshold": None if above is None else ("yes" if above else "no"),
                "contract": payload.get("contract"),
                "exit_by": payload.get("exit_by"),
                "expires_at": _iso(rev.expires_at),
                "reason": rev.reason or None,
                "at": _iso(rev.created_at),
            }
        )
    notes = [
        "nothing is labelled actionable until a threshold is recorded and the score version "
        "has a held-out calibration table; until then rows are research candidates only",
        "an expired, invalidated or stale revision is never shown as actionable; the change "
        "stays in the history",
    ]
    if not rows:
        notes.append(
            "no recommendations are stored"
            + (" for that filter" if p.ticker or p.quarter else "")
            + "; `options scan` lists research candidates without publishing anything"
        )
    return OptionsRecommendationsTable(
        rows=rows,
        columns=_COLUMNS_RECOMMENDATIONS,
        parameters={"threshold": threshold, "threshold_state": tstate},
        notes=notes,
        calibrated=calibrated,
        actionable=actionable,
    )


def _rec_ticker(rev: Any) -> str:
    return str(rev.payload.get("ticker") or rev.security_id)


def _recommendation_state(
    status: str,
    expired: bool,
    is_current: bool,
    above: bool | None,
    calibrated_and_recorded: bool,
    actionable_now: bool,
) -> tuple[str, str]:
    """The display state and label of one revision (EO10, OP4).

    Only a current, unexpired published or revised row that is above a recorded threshold
    of a calibrated score version is ``actionable``. Everything else says why not.
    """
    if not is_current:
        return "superseded", "research"
    if status == "invalidated":
        return "invalidated", "research"
    if status == "expired" or (expired and status in ("published", "revised")):
        return "expired", "research"
    if status == "candidate":
        return "candidate", "research"
    if actionable_now and above and calibrated_and_recorded:
        return "actionable", "research (calibrated threshold)"
    if above:
        return "above_threshold", "research (uncalibrated)"
    return status, "research"


# --- options position record | list | close ------------------------------------------

_COLUMNS_POSITION = [
    "id", "ticker", "quarter", "contract", "contracts", "entry", "entry_price", "exit_by",
    "status", "committed", "exit", "exit_price", "net", "iv_at_purchase", "target_iv",
    "iv_source", "iv_note", "strategy", "target_price", "actor", "note",
]  # fmt: skip


def _position_row(pos: PaperPositionRecord, as_of: date) -> dict[str, Any]:
    net = None
    if pos.exit_price is not None:
        net = round(pos.contracts * (pos.exit_price - pos.entry_price) * 100 - pos.commission, 2)
    return {
        "id": pos.id,
        "ticker": pos.security_id,
        "quarter": pos.fiscal_quarter,
        "contract": pos.contract_id,
        "contracts": pos.contracts,
        "entry": pos.entry_session.isoformat(),
        "entry_price": pos.entry_price,
        "exit_by": pos.exit_deadline.isoformat(),
        "status": pos.status(as_of),
        "committed": round(pos.committed, 2),
        "exit": pos.exit_session.isoformat() if pos.exit_session else None,
        "exit_price": pos.exit_price,
        "net": net,
        "iv_at_purchase": pos.iv_at_purchase,
        "target_iv": pos.target_iv,
        # saved by `position record` from 0029; positions recorded earlier carry none
        "iv_source": (
            "recorded"
            if (pos.iv_at_purchase, pos.target_iv, pos.iv_note) != (None, None, None)
            else None
        ),
        "iv_note": pos.iv_note,
        "strategy": pos.strategy,
        "target_price": pos.target_price,
        "actor": pos.actor,
        "note": pos.note or None,
    }


class OptionsPositionTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "id": "text",
        "ticker": "text",
        "quarter": "text",
        "contract": "text",
        "contracts": "int",
        "entry": "text",
        "entry_price": "price",
        "exit_by": "text",
        "status": "text",
        "committed": "value",
        "exit": "text",
        "exit_price": "price",
        "net": "value",
        "iv_at_purchase": "value",
        "target_iv": "value",
        "iv_source": "text",
        "iv_note": "text",
        "strategy": "text",
        "target_price": "price",
        "actor": "text",
        "note": "text",
    }
    overdue: int = 0
    committed_debit: float = 0.0


class OptionsPositionRecordParams(Params):
    ticker: str = positional(description="Underlying ticker of the position.")
    quarter: str = Field(description="Fiscal quarter of the earnings event, e.g. 2026Q2.")
    contract: str = Field(description="Contract you marked, e.g. ALFA260918C00105000.")
    contracts: int = Field(ge=1, description="Whole contracts held.")
    entry: date = Field(description="Session you entered on paper.")
    entry_price: float = Field(gt=0, description="Price per share paid at entry (the ask).")
    exit_by: date = Field(description="Exit deadline: the last session before the release.")
    commission: float = Field(
        default=0.0, ge=0, description="Total commission over both legs, in dollars. Default 0."
    )
    note: str = Field(default="", description="Free text. Default empty.")
    actor: str | None = Field(default=None, description=_ACTOR)
    strategy: Literal["max-itm-call", "none"] = Field(
        default="max-itm-call",
        description=(
            "Strategy whose exit rules manage the position. Default max-itm-call (0031): "
            "`options check` decides its take-profit, stop and time exit. none: record only."
        ),
    )
    target_price: float | None = Field(
        default=None,
        gt=0,
        description=(
            "The Target Call Price fixed at entry, per share. Default: computed as the scan "
            "report did, from the call's close and IV at the scan date (S-10) plus the median "
            "IV ramp, valued at S-1."
        ),
    )

    @field_validator("ticker")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def _deadline_after_entry(self) -> OptionsPositionRecordParams:
        if self.target_price is not None and self.strategy == "none":
            raise ValueError("--target-price needs --strategy max-itm-call")
        if self.exit_by < self.entry:
            raise ValueError("--exit-by cannot precede --entry")
        return self


@register(
    "options.position.record",
    "Mark a paper position you entered by hand. Never created automatically, never a broker order.",
    result=OptionsPositionTable,
    example="options position record ALFA --quarter 2026Q2 --contract ALFA260918C00105000 "
    "--contracts 2 --entry 2026-09-01 --entry-price 3.10 --exit-by 2026-09-15",
)
def position_record(p: OptionsPositionRecordParams, ctx: Context) -> OptionsPositionTable:
    from sobres.cli.commands.options_position_tracker import entry_ivs, strategy_target

    ivs = entry_ivs(ctx, p.ticker, p.contract, p.entry, p.entry_price)
    target, target_note = p.target_price, None
    if p.strategy != "none" and target is None:
        target, target_note = strategy_target(ctx, p.ticker, p.quarter, p.contract, p.entry)
    pos = PaperPositionRecord(
        id=uuid.uuid4().hex[:12],
        security_id=p.ticker,
        fiscal_quarter=p.quarter,
        contract_id=p.contract,
        contracts=p.contracts,
        entry_session=p.entry,
        entry_price=p.entry_price,
        exit_deadline=p.exit_by,
        commission=p.commission,
        actor=_actor(p.actor),
        note=p.note,
        iv_at_purchase=ivs.iv_at_purchase,
        target_iv=ivs.target_iv,
        iv_note=ivs.note,
        target_price=target,
        strategy=None if p.strategy == "none" else p.strategy,
    )
    try:
        saved = ctx.storage.paper_positions.record(pos)
    except ValueError as exc:
        raise UsageError(str(exc)) from None
    return OptionsPositionTable(
        rows=[_position_row(saved, ctx.today())],
        columns=_COLUMNS_POSITION,
        notes=[
            NOT_A_BROKER,
            "it keeps using sleeve capacity until you close it",
            *(
                [
                    f"no target price saved ({target_note}): `options check` lists it as "
                    "not_managed; record it again with --target-price from the Options Scanner"
                ]
                if p.strategy != "none" and target is None
                else []
            ),
        ],
    )


class OptionsPositionListParams(Params):
    state: Literal["all", "open", "closed"] = Field(
        default="all", description="Which positions. Default all."
    )
    as_of: date | None = Field(
        default=None, description="Judge overdue against this day. Default: today."
    )


@register(
    "options.position.list",
    "Paper positions you marked, with open, overdue and closed states and committed capital.",
    result=OptionsPositionTable,
    example="options position list --state open",
)
def position_list(p: OptionsPositionListParams, ctx: Context) -> OptionsPositionTable:
    as_of = p.as_of or ctx.today()
    repo = ctx.storage.paper_positions
    positions = repo.list(None if p.state == "all" else p.state)
    rows = [_position_row(x, as_of) for x in positions]
    overdue = sum(1 for r in rows if r["status"] == "overdue")
    committed = repo.committed_debit()
    notes = [NOT_A_BROKER]
    if overdue:
        notes.append(
            f"{overdue} position(s) past the exit deadline and not marked closed: they stay "
            "open and keep using capacity until you record the close; this does not say the "
            "account is flat"
        )
    if not rows:
        notes.append("no paper positions marked; `options position record` adds one")
    notes.append(
        f"capital held by unclosed positions: ${committed:,.2f}; realized net of closed ones: "
        f"${repo.realized_pnl():,.2f}"
    )
    return OptionsPositionTable(
        rows=rows,
        columns=_COLUMNS_POSITION,
        notes=notes,
        overdue=overdue,
        committed_debit=round(committed, 2),
    )


class OptionsPositionCloseParams(Params):
    id: str = positional(description="Position id, from `options position list`.")
    exit: date = Field(description="Session you closed on paper.")
    exit_price: float = Field(ge=0, description="Price per share received at exit (the bid).")
    commission: float | None = Field(
        default=None, ge=0, description="Total commission; default keeps the recorded one."
    )
    note: str = Field(default="", description="Free text. Default empty.")
    actor: str | None = Field(default=None, description=_ACTOR)


@register(
    "options.position.close",
    "Record your own paper closure of a position. Nothing else ever closes one.",
    result=OptionsPositionTable,
    example="options position close 0123456789ab --exit 2026-09-14 --exit-price 4.20",
)
def position_close(p: OptionsPositionCloseParams, ctx: Context) -> OptionsPositionTable:
    try:
        closed = ctx.storage.paper_positions.close(
            p.id,
            exit_session=p.exit,
            exit_price=p.exit_price,
            actor=_actor(p.actor),
            note=p.note,
            commission=p.commission,
        )
    except ValueError as exc:
        raise UsageError(str(exc)) from None
    except StorageError as exc:
        raise UsageError(exc.message, hint="`options position list` shows each id") from None
    return OptionsPositionTable(
        rows=[_position_row(closed, ctx.today())],
        columns=_COLUMNS_POSITION,
        notes=[NOT_A_BROKER],
    )


# --- options evaluate (terminal only) -------------------------------------------------


def _publication_store(ctx: Context) -> PublicationStore:
    secrets = [
        str(value)
        for setting in all_settings()
        if setting.secret and isinstance(value := ctx.config.get(setting.key), str) and value
    ]
    return PublicationStore(ctx.options_artifacts_dir(), clock=ctx.clock, secrets=secrets)


class OptionsEvaluateParams(Params):
    version: int = positional(ge=1, description="Version to evaluate. It must be evaluated.")
    kind: Literal["strategy", "score"] = Field(
        default="strategy", description="Which kind of version. Default strategy."
    )
    name: str | None = Field(
        default=None,
        description=(
            f"Version name. Default: {STRATEGY_NAME} for a strategy, {SCORE_NAME} for a score."
        ),
    )
    min_heldout_n: int = Field(
        default=100,
        ge=1,
        description=(
            "Fewest resolved held-out events a strategy needs to pass. Default 100, the "
            "candidate rule's count."
        ),
    )
    min_heldout_mean: float = Field(
        default=0.0,
        description=(
            "Lowest held-out mean return on debit a strategy needs to pass. Default 0.0: "
            "the held-out block must not lose money on average."
        ),
    )
    reason: str = Field(min_length=1, description="Why you chose this rule. Required, recorded.")
    actor: str | None = Field(default=None, description=_ACTOR)


@register(
    "options.evaluate",
    "Record whether a saved version passes a stated held-out rule, so it can be promoted. "
    "Terminal only.",
    result=OptionsOwnerResult,
    terminal_only=True,
    example='options evaluate 1 --min-heldout-n 20 --reason "paper-trading rule for v1"',
)
def evaluate(p: OptionsEvaluateParams, ctx: Context) -> OptionsOwnerResult:
    """Apply a rule to the evidence a sweep or score run already saved, and store the verdict.

    A strategy passes when its held-out block has at least ``min_heldout_n`` resolved events
    and a mean return on debit of at least ``min_heldout_mean``. A score passes when its
    held-out calibration table exists and every evidence condition is met. The rule and the
    numbers are stored beside the verdict. This is the owner's chosen rule, not the candidate
    promotion rule of the design, which needs seasons, issuers and a bootstrap bound as well.
    """
    terminal_only(ctx, "options evaluate")
    name = p.name or (STRATEGY_NAME if p.kind == "strategy" else SCORE_NAME)
    actor = _actor(p.actor)
    record = ctx.storage.models.get(p.kind, name, p.version)
    if record is None:
        raise UsageError(
            f"{p.kind} version {name} v{p.version} does not exist",
            hint="`options sweep` and `options score` save versions; `options models` lists them",
        )
    if record.state != "evaluated":
        raise UsageError(
            f"{name} v{p.version} is {record.state}; only an evaluated version can be judged",
            hint="run `options sweep` or `options score` over a window with a held-out block",
        )
    ev = record.evidence
    if p.kind == "strategy":
        n = int(ev.get("heldout_n") or 0)
        mean = ev.get("heldout_mean")
        passed = mean is not None and n >= p.min_heldout_n and float(mean) >= p.min_heldout_mean
        rule = {
            "min_heldout_n": p.min_heldout_n,
            "min_heldout_mean": p.min_heldout_mean,
            "observed_heldout_n": n,
            "observed_heldout_mean": mean,
        }
    else:
        passed = ev.get("calibrated") is True
        rule = {"requires": "held-out calibration table and every evidence condition"}
    verdict = {
        "passed": bool(passed),
        "evaluation_rule": rule,
        "evaluated_by": actor,
        "evaluated_reason": p.reason,
    }
    try:
        ctx.storage.models.set_state(p.kind, name, p.version, "evaluated", verdict)
    except StorageError as exc:
        raise UsageError(exc.message, hint="`options models` lists each version's state") from None
    return OptionsOwnerResult(
        rows=[
            {
                "kind": p.kind,
                "name": name,
                "version": p.version,
                "passed": "yes" if passed else "no",
                "actor": actor,
                "reason": p.reason,
            }
        ],
        columns=["kind", "name", "version", "passed", "actor", "reason"],
        notes=[
            "the verdict and the rule behind it are stored on the version; `options promote` "
            "still needs your own action and reason",
            "this is the rule you stated here, not the design's candidate promotion rule",
        ],
    )


# --- options publish (terminal only) --------------------------------------------------

_COLUMNS_PUBLISH = [
    "ticker", "quarter", "revision", "action", "contract", "score", "exit_by", "artifact",
]  # fmt: skip


class OptionsPublishParams(OptionsScanParams):
    pass


class OptionsPublishTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "ticker": "text",
        "quarter": "text",
        "revision": "int",
        "action": "text",
        "contract": "text",
        "score": "value",
        "exit_by": "text",
        "artifact": "text",
    }
    published: int = 0


@register(
    "options.publish",
    "Scan, then publish each candidate as a retained recommendation revision. Terminal only.",
    result=OptionsPublishTable,
    terminal_only=True,
    example="options publish --as-of 2026-08-04",
)
def publish(p: OptionsPublishParams, ctx: Context) -> OptionsPublishTable:
    """Write each eligible scan row's evidence to a local artifact, then move its pointer.

    A row that is unchanged since its live revision is left alone; a material change adds a
    revision; a row whose event is no longer eligible invalidates its live revision with the
    reason; a revision past its expiry is expired first. Nothing is traded.
    """
    terminal_only(ctx, "options publish")
    table, outcomes = _run_scan(p, ctx)
    store = _publication_store(ctx)
    repo = ctx.storage.recommendations
    now = _end_of_day(p.as_of) if p.as_of else ctx.clock()
    repo.expire_due(now)
    strategy = ctx.storage.models.current("strategy", STRATEGY_NAME)
    score_v = ctx.storage.models.current("score", SCORE_NAME)
    rows: list[dict[str, Any]] = []
    counts = {"published": 0, "revised": 0, "unchanged": 0, "invalidated": 0}
    for outcome, row in zip(outcomes, table.rows, strict=True):
        quarter = outcome.event_id[len(outcome.security_id) + 1 :]
        if row["status"] == "ineligible" or row["score"] is None:
            result = invalidate_recommendation(
                ctx.storage,
                store,
                outcome.security_id,
                quarter,
                reason=row["reason"] or "no longer eligible",
            )
        else:
            payload = {
                k: v
                for k, v in row.items()
                if k not in ("status", "label", "reason") and v is not None
            }
            payload.update(
                ticker=outcome.security_id,
                score_version=SCORE_V1.version,
                strategy_version=None if strategy is None else strategy.version,
                promoted_score_version=None if score_v is None else score_v.version,
                threshold=table.threshold,
                threshold_calibrated=table.calibrated,
                label="research",
            )
            result = publish_recommendation(
                ctx.storage,
                store,
                security_id=outcome.security_id,
                fiscal_quarter=quarter,
                payload=payload,
                expires_at=None if outcome.exit_day is None else _end_of_day(outcome.exit_day),
                reason=f"scan as of {p.as_of or ctx.today()}",
                now=now,
            )
        counts[result.action] += 1
        rec = result.record
        if rec is None:
            continue
        rows.append(
            {
                "ticker": outcome.security_id,
                "quarter": quarter,
                "revision": rec.revision,
                "action": result.action,
                "contract": rec.payload.get("contract"),
                "score": rec.payload.get("score"),
                "exit_by": rec.payload.get("exit_by"),
                "artifact": rec.artifact_id,
            }
        )
    return OptionsPublishTable(
        rows=rows,
        columns=_COLUMNS_PUBLISH,
        parameters=table.parameters,
        notes=[
            f"{counts['published']} published, {counts['revised']} revised, "
            f"{counts['unchanged']} unchanged, {counts['invalidated']} invalidated; each "
            "revision's evidence is a local artifact written before its pointer moved",
            "recommendations are research candidates; `options recommendations` shows their state",
            *table.notes[:1],
        ],
        published=counts["published"] + counts["revised"],
        label=table.label,
        provenance=table.provenance,
    )

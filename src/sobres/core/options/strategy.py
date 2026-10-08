"""Frozen strategy ``iv-ramp-long-call-v1``: contract choice, gates, exits (0018 B2).

Pure decisions over injected snapshots. The entry decision reads only sessions up
to the signal cutoff (the session before the entry day), so nothing observed at or
after the entry session can move it (EO1). Exits are evaluated at closes against the
bid, relative to the entry ask (design section 2.10).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from sobres.core.errors import UsageError
from sobres.core.options.calendar import SessionCalendar, release_date, t_minus
from sobres.core.options.eligibility import contract_rejection
from sobres.core.options.features import RampHistory
from sobres.core.options.models import (
    EarningsEventVersion,
    OptionContract,
    OptionQuote,
    UniverseMember,
)
from sobres.core.options.universe import UniverseConfig, exclusion_reason, in_study_window

ExpiryRule = Literal["after_14d", "first_after", "after_10bd"]
EXPIRY_MIN_DAYS = 14
EXPIRY_MIN_SESSIONS = 10
"""``after_10bd``: sessions strictly after the release, up to and including the expiry (0028 D2)."""
TARGET_DELTA = 0.50
_EPS = 1e-9

# --- contract selection ---------------------------------------------------------


@dataclass(frozen=True)
class ChainQuote:
    """One listed contract with its quote at a session (vendor delta on the quote)."""

    contract: OptionContract
    quote: OptionQuote


@dataclass(frozen=True)
class Selection:
    contract: OptionContract | None
    quote: OptionQuote | None
    delta: float | None
    flags: tuple[str, ...] = ()
    reason: str | None = None


def select_expiry(
    expiries: Iterable[date],
    release: date,
    rule: ExpiryRule,
    calendar: SessionCalendar | None = None,
) -> date | None:
    """Earliest expiry by rule (design 2.4; 0028 design 2).

    ``after_14d``: earliest expiry at least 14 calendar days after the release date.
    ``first_after``: earliest expiry strictly after the release date.
    ``after_10bd``: earliest expiry with at least 10 sessions ``s`` of ``calendar`` such
    that ``release < s <= expiry``; it needs the calendar.
    """
    if rule == "after_14d":
        floor = release + timedelta(days=EXPIRY_MIN_DAYS)
        eligible = [e for e in expiries if e >= floor]
    elif rule == "first_after":
        eligible = [e for e in expiries if e > release]
    elif rule == "after_10bd":
        if calendar is None:
            raise UsageError("the after_10bd expiry rule counts sessions and needs a calendar")
        eligible = [
            e for e in expiries if calendar.sessions_between(release, e) >= EXPIRY_MIN_SESSIONS
        ]
    else:  # pragma: no cover - guarded by the Literal
        raise UsageError(f"unknown expiry rule {rule!r}")
    return min(eligible) if eligible else None


def select_contract(
    chain: Sequence[ChainQuote],
    underlying_close: float,
    release: date,
    rule: ExpiryRule = "after_14d",
    calendar: SessionCalendar | None = None,
) -> Selection:
    """Deterministic long-call choice from cutoff information (EO12).

    On the rule's expiry take the call whose vendor delta is nearest 0.50, ties to
    the lower strike. With no delta on any call of that expiry, take the strike
    nearest the underlying, ties to the lower strike, and flag ``delta_unavailable``.
    """
    calls = [c for c in chain if c.contract.right == "C"]
    expiry = select_expiry({c.contract.expiry for c in calls}, release, rule, calendar)
    if expiry is None:
        return Selection(None, None, None, reason="no_eligible_expiry")
    on_expiry = [c for c in calls if c.contract.expiry == expiry]
    with_delta = [c for c in on_expiry if c.quote.delta is not None]
    if with_delta:
        best = min(
            with_delta,
            key=lambda c: (round(abs(_delta(c) - TARGET_DELTA), 9), c.contract.strike),
        )
        return Selection(best.contract, best.quote, best.quote.delta)
    best = min(
        on_expiry, key=lambda c: (abs(c.contract.strike - underlying_close), c.contract.strike)
    )
    return Selection(best.contract, best.quote, None, flags=("delta_unavailable",))


def _delta(c: ChainQuote) -> float:
    assert c.quote.delta is not None
    return c.quote.delta


def atm_strike(chain: Sequence[ChainQuote], underlying: float) -> float | None:
    """Strike nearest the underlying (ties lower): the feature-surface centre (OD5)."""
    strikes = sorted({c.contract.strike for c in chain})
    if not strikes:
        return None
    return min(strikes, key=lambda k: (abs(k - underlying), k))


def held_quote(chain: Sequence[ChainQuote], vendor_id: str) -> OptionQuote | None:
    """Quote of the original contract by id, whatever strike is now ATM (OD5)."""
    for c in chain:
        if c.contract.vendor_id == vendor_id:
            return c.quote
    return None


# --- spread gate ----------------------------------------------------------------


@dataclass(frozen=True)
class SpreadRule:
    """``abs``: dollars. ``rel_mid``: fraction of the midpoint."""

    kind: Literal["abs", "rel_mid"] = "abs"
    value: float = 0.05

    def passes(self, bid: float, ask: float) -> bool:
        spread = ask - bid
        if self.kind == "abs":
            return spread <= self.value + _EPS
        return spread <= self.value * (ask + bid) / 2.0 + _EPS


SPREAD_THRESHOLDS = (
    SpreadRule("abs", 0.05),
    SpreadRule("abs", 0.10),
    SpreadRule("abs", 0.20),
    SpreadRule("rel_mid", 0.10),
)


def relative_spread(bid: float, ask: float) -> float:
    """``(ask - bid) / mid``, recorded even when the gate passes."""
    return (ask - bid) / ((ask + bid) / 2.0)


def spread_threshold_counts(
    quotes: Iterable[tuple[float, float]],
    thresholds: Sequence[SpreadRule] = SPREAD_THRESHOLDS,
) -> dict[str, int]:
    """Eligible ``(bid, ask)`` count at each pre-registered threshold (EO14)."""
    rows = list(quotes)
    return {
        (f"abs_{t.value:g}" if t.kind == "abs" else f"rel_mid_{t.value:g}"): sum(
            t.passes(b, a) for b, a in rows
        )
        for t in thresholds
    }


# --- entry gates ----------------------------------------------------------------


@dataclass(frozen=True)
class SessionSnapshot:
    """Observations for one session: the underlying close and the call chain."""

    session: date
    underlying_close: float
    chain: tuple[ChainQuote, ...] = ()


@dataclass(frozen=True)
class EntryRequest:
    member: UniverseMember
    event: EarningsEventVersion
    entry_session: date
    exit_session: date
    ramp: RampHistory
    macro_dates: frozenset[date] = frozenset()
    universe: UniverseConfig = field(default_factory=UniverseConfig)
    expiry_rule: ExpiryRule = "after_14d"
    spread: SpreadRule = field(default_factory=SpreadRule)


@dataclass(frozen=True)
class EntryDecision:
    enter: bool
    reasons: tuple[str, ...] = ()
    contract: OptionContract | None = None
    flags: tuple[str, ...] = ()
    cutoff: date | None = None
    spread_abs: float | None = None
    spread_rel: float | None = None

    @property
    def primary_reason(self) -> str | None:
        return self.reasons[0] if self.reasons else None


def macro_veto(
    calendar: SessionCalendar,
    event: EarningsEventVersion,
    exit_session: date,
    macro_dates: Collection[date],
) -> bool:
    """True when T-1 or the planned exit is a scheduled FOMC, CPI, PCE or payrolls day."""
    return t_minus(calendar, event, 1) in macro_dates or exit_session in macro_dates


def signal_cutoff(calendar: SessionCalendar, entry_session: date) -> date:
    """The session before the entry day: the last one whose data may inform the decision."""
    return calendar.session_before(entry_session, 1)


def decide_entry(
    request: EntryRequest,
    snapshots: Mapping[date, SessionSnapshot],
    calendar: SessionCalendar,
) -> EntryDecision:
    """Apply every gate to cutoff information only (EO1, EO4, EO13, EO14, OD4).

    ``snapshots`` may hold later sessions; anything at or after the entry session is
    ignored. Reasons are listed in a fixed order, so the first is the stable primary
    reason used for abstention counts.
    """
    cutoff = signal_cutoff(calendar, request.entry_session)
    reasons: list[str] = []

    universe_reason = exclusion_reason(request.member, request.universe)
    if universe_reason:
        reasons.append(universe_reason)
    if not in_study_window(release_date(request.event), request.universe):
        reasons.append("outside_study_window")
    if request.ramp.status != "ok":
        reasons.append("insufficient_history")
    if macro_veto(calendar, request.event, request.exit_session, request.macro_dates):
        reasons.append("macro_veto")

    snap = snapshots.get(cutoff)
    if snap is None:
        reasons.append("no_cutoff_data")
        return EntryDecision(False, tuple(reasons), cutoff=cutoff)

    sel = select_contract(
        snap.chain, snap.underlying_close, release_date(request.event), request.expiry_rule
    )
    if sel.contract is None or sel.quote is None:
        reasons.append(sel.reason or "no_contract")
        return EntryDecision(False, tuple(reasons), flags=sel.flags, cutoff=cutoff)

    bad = contract_rejection(sel.contract, sel.quote)
    if bad:
        reasons.append(bad)
    spread_abs = sel.quote.ask - sel.quote.bid
    spread_rel: float | None = None
    if sel.quote.bid > 0 and sel.quote.ask >= sel.quote.bid:
        spread_rel = relative_spread(sel.quote.bid, sel.quote.ask)
        if not request.spread.passes(sel.quote.bid, sel.quote.ask):
            reasons.append("spread_wide")
    return EntryDecision(
        not reasons,
        tuple(reasons),
        sel.contract,
        sel.flags,
        cutoff,
        spread_abs,
        spread_rel,
    )


def abstention_counts(decisions: Iterable[EntryDecision]) -> dict[str, int]:
    """Counts of the primary reason per abstention, ``entered`` for the rest."""
    return dict(Counter("entered" if d.enter else str(d.primary_reason) for d in decisions))


def entry_fill(quote: OptionQuote, contract: OptionContract) -> tuple[float | None, str | None]:
    """Ask at the entry close if valid, else the rejection; never a later substitute."""
    reason = contract_rejection(contract, quote)
    return (None, reason) if reason else (quote.ask, None)


# --- exits ----------------------------------------------------------------------


@dataclass(frozen=True)
class ExitRules:
    """``stop_pct=0.5`` is a -50% stop, ``target_pct=1.0`` a +100% target (design 2.10)."""

    stop_pct: float | None = None
    target_pct: float | None = None
    iv_no_expansion: bool = False


@dataclass(frozen=True)
class Close:
    """A held call's close: the bid it could be sold at and, if known, its IV."""

    session: date
    bid: float
    iv: float | None = None


@dataclass(frozen=True)
class ExitDecision:
    session: date | None
    price: float | None
    rule: str  # stop | target | iv_no_expansion | scheduled | exit_unconfirmed
    level: float | None = None
    overshoot: float | None = None
    iv_entry: float | None = None
    iv_exit: float | None = None
    evaluation: str = "close-evaluated"


def evaluate_exit(
    *,
    entry_session: date,
    exit_session: date,
    entry_ask: float,
    entry_iv: float | None,
    t3_session: date,
    closes: Iterable[Close],
    rules: ExitRules,
) -> ExitDecision:
    """First rule hit at a close in ``(entry, exit]``, else the scheduled exit (OB10, EO4).

    Stop level is ``entry_ask * (1 - stop_pct)`` and fires when the bid is at or below
    it; the overshoot is ``level - bid``. Target level is ``entry_ask * (1 + target_pct)``
    and fires at or above it, overshoot ``bid - level``. ``iv_no_expansion`` fires at the
    first close on or after ``t3_session`` with IV at or below the entry IV and records
    that pair. A stop is checked before a target on the same close. The fill is the
    bid of the triggering close, never a later one, and no close after ``exit_session``
    is read, so nothing rolls or is held through the release.
    """
    ordered = sorted(
        (c for c in closes if entry_session < c.session <= exit_session), key=lambda c: c.session
    )
    for c in ordered:
        if rules.stop_pct is not None:
            level = entry_ask * (1.0 - rules.stop_pct)
            if c.bid <= level + _EPS:
                return ExitDecision(c.session, c.bid, "stop", level, level - c.bid)
        if rules.target_pct is not None:
            level = entry_ask * (1.0 + rules.target_pct)
            if c.bid >= level - _EPS:
                return ExitDecision(c.session, c.bid, "target", level, c.bid - level)
        if (
            rules.iv_no_expansion
            and entry_iv is not None
            and c.iv is not None
            and c.session >= t3_session
            and c.iv <= entry_iv
        ):
            return ExitDecision(
                c.session, c.bid, "iv_no_expansion", iv_entry=entry_iv, iv_exit=c.iv
            )
    last = next((c for c in ordered if c.session == exit_session), None)
    if last is None:
        return ExitDecision(None, None, "exit_unconfirmed")
    return ExitDecision(last.session, last.bid, "scheduled")

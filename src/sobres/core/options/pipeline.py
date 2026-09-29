"""Event replay: from observed sessions to gated trades, scores and ledger rows (0018 C2a).

This is the glue between the pure pieces built earlier (calendar, strategy gates, ramp
history, ledgers, score) and the command handlers. It takes observations that a caller
already fetched and never reads a clock, a file or a network: the same inputs give the
same outcomes.

Timing, per event with release date ``R`` (New York): the entry session is ``E = T-k``
and the scheduled exit ``X = T-j`` with ``5 <= k <= 15`` and ``1 <= j < k``. Every
decision uses information from the session before ``E`` (the signal cutoff); the entry
fill is the ask at the ``E`` close and the exit fill the bid at the ``X`` close, or at the
first stop, target or IV close inside ``(E, X]``. The contract chosen at the cutoff is
held by id; a contract that has no quote on a needed session is *unresolved*, never
replaced by a neighbour (design 2.4, 4.1).

Prior events feed the ramp history and, in Kelly mode, the replayed returns. A prior
event counts only if its release date is before the signal cutoff and its calendar
version was known by then (as-of join, design 1.3).

Signals that no adapter in this change supplies (option volume, a 252-session IV
history, a macro calendar, Greeks other than vendor delta) enter the score as
*unavailable*, never as zero-filled values (OD6, OD8): the score lists them.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from sobres.core.errors import UsageError
from sobres.core.options.backtest import EventResult, FillVariant, Trade, event_result
from sobres.core.options.calendar import (
    SessionCalendar,
    exit_precedes_release,
    release_date,
    t_minus,
)
from sobres.core.options.eligibility import event_eligibility
from sobres.core.options.evaluation import (
    Boundary,
    HeldOutBlock,
    RegimePartition,
    SeasonSplit,
    SplitEvent,
    SweepResult,
    TrainingMode,
    purged_split,
    regime_partition,
    run_sweep,
)
from sobres.core.options.features import PriorEventIv, RampHistory, ramp_history, sma
from sobres.core.options.models import EarningsEventVersion, UniverseMember
from sobres.core.options.score import (
    SCORE_V1,
    CalibrationRow,
    Scored,
    ScoreInputs,
    ScoreNorms,
    ScoreResult,
    calibration_table,
    score_event,
)
from sobres.core.options.strategy import (
    Close,
    EntryDecision,
    EntryRequest,
    ExitDecision,
    ExitRules,
    ExpiryRule,
    SessionSnapshot,
    SpreadRule,
    decide_entry,
    entry_fill,
    evaluate_exit,
    held_quote,
    select_contract,
    signal_cutoff,
)
from sobres.core.options.universe import UniverseConfig

ENTRY_MIN = 5
ENTRY_MAX = 15
DEFAULT_SCAN_HORIZON_DAYS = 28
"""Calendar days past ``as_of`` the scan looks for releases (0023).

The furthest release that can still enter next session has offset T-15: 21 calendar days
out on an ordinary calendar, up to 27 around holidays (checked for every ``as_of`` in 2025
and 2026). 28 covers the worst case with a day of slack. Anything released later cannot
enter yet, so fetching it only adds rows to score and then hide.
"""
MIN_RESOLVED = 100
"""Resolved events the candidate rule asks for before a result reads as more than research."""
DEFAULT_ENTRY = "T-10"
DEFAULT_EXIT = "T-1"
DEFAULT_HISTORY_START_PRE_REGIME = date(2022, 3, 1)
"""Where ``--training pre-regime`` history starts (design 6.2: back to March 2022)."""
DEFAULT_RAMP_CAP = 10.0
DEFAULT_VOLUME_REF = 1_000.0
DEFAULT_OPEN_INTEREST_REF = 5_000.0
SMA_SHORT = 20
SMA_LONG = 50
HIGH_WINDOW = 252

_OFFSET = re.compile(r"^T-(\d{1,2})$")
_STOP = re.compile(r"^-(\d+(?:\.\d+)?)%$")
_TARGET = re.compile(r"^\+(\d+(?:\.\d+)?)%$")
_SPREAD = re.compile(r"^(abs|rel_mid)(\d+(?:\.\d+)?)$")


# --- rules ----------------------------------------------------------------------


def parse_offset(text: str, name: str = "entry") -> int:
    """``"T-10"`` to 10. The offset counts sessions back from the release date."""
    match = _OFFSET.match(text.strip())
    if match is None:
        raise UsageError(f"--{name} must look like T-10, got {text!r}")
    return int(match.group(1))


def check_window(entry_k: int, exit_k: int) -> None:
    """Entry inside T-15..T-5; exit after the entry and no later than T-1."""
    if not ENTRY_MIN <= entry_k <= ENTRY_MAX:
        raise UsageError(
            f"entry T-{entry_k} is outside the allowed window T-{ENTRY_MAX}..T-{ENTRY_MIN}"
        )
    if exit_k < 1:
        raise UsageError("exit must be T-1 or earlier in the count, never on the release day")
    if exit_k >= entry_k:
        raise UsageError(
            f"exit T-{exit_k} is not after entry T-{entry_k}; the exit must come later "
            "than the entry and before the release"
        )


def parse_stop(text: str) -> tuple[float | None, bool]:
    """``none``, ``-50%`` or ``iv_no_expansion`` to ``(stop_pct, iv_no_expansion)``."""
    value = text.strip()
    if value == "none":
        return None, False
    if value == "iv_no_expansion":
        return None, True
    match = _STOP.match(value)
    if match is None or not 0 < float(match.group(1)) < 100:
        raise UsageError(f"--stop must be none, iv_no_expansion or a loss like -50%, got {text!r}")
    return float(match.group(1)) / 100.0, False


def parse_target(text: str) -> float | None:
    value = text.strip()
    if value == "none":
        return None
    match = _TARGET.match(value)
    if match is None or float(match.group(1)) <= 0:
        raise UsageError(f"--target must be none or a gain like +100%, got {text!r}")
    return float(match.group(1)) / 100.0


def parse_spread(text: str) -> SpreadRule:
    """``abs0.05`` (dollars) or ``rel_mid0.10`` (fraction of the midpoint)."""
    match = _SPREAD.match(text.strip())
    if match is None or float(match.group(2)) <= 0:
        raise UsageError(f"spread rule must look like abs0.05 or rel_mid0.10, got {text!r}")
    return SpreadRule("abs" if match.group(1) == "abs" else "rel_mid", float(match.group(2)))


@dataclass(frozen=True)
class Rule:
    """One cell: entry and exit offsets, exit rules, expiry rule and spread gate."""

    entry_k: int = 10
    exit_k: int = 1
    stop_pct: float | None = None
    target_pct: float | None = None
    iv_no_expansion: bool = False
    expiry: ExpiryRule = "after_14d"
    spread: SpreadRule = field(default_factory=SpreadRule)

    def __post_init__(self) -> None:
        check_window(self.entry_k, self.exit_k)

    @property
    def exit_rules(self) -> ExitRules:
        return ExitRules(self.stop_pct, self.target_pct, self.iv_no_expansion)

    @classmethod
    def from_cell(cls, params: Mapping[str, str]) -> Rule:
        stop, iv_flag = parse_stop(params["stop"])
        expiry = params["expiry"]
        rule: ExpiryRule
        if expiry == "after_14d":
            rule = "after_14d"
        elif expiry == "first_after":
            rule = "first_after"
        else:
            raise UsageError(f"unknown expiry rule {expiry!r}")
        return cls(
            parse_offset(params["E"], "entry"),
            parse_offset(params["X"], "exit"),
            stop,
            parse_target(params["target"]),
            iv_flag,
            rule,
            parse_spread(params["spread"]),
        )


# --- inputs and outcomes --------------------------------------------------------


@dataclass(frozen=True)
class EventInputs:
    """Everything observed for one ``(security, fiscal quarter)`` event.

    ``versions`` are all retained calendar versions; ``snapshots`` hold the underlying
    close and call chain for each fetched session; ``closes`` is the underlying's close
    history used only for the trend and 52-week features.
    """

    security_id: str
    fiscal_quarter: str
    versions: tuple[EarningsEventVersion, ...]
    member: UniverseMember
    snapshots: Mapping[date, SessionSnapshot]
    closes: tuple[tuple[date, float], ...] = ()

    @property
    def event_id(self) -> str:
        return f"{self.security_id}-{self.fiscal_quarter}"

    @property
    def latest(self) -> EarningsEventVersion:
        return max(self.versions, key=lambda v: v.version)


def season_of(day: date) -> str:
    """Earnings season label: the release date's calendar quarter."""
    return f"{day.year}Q{(day.month - 1) // 3 + 1}"


@dataclass(frozen=True)
class EventOutcome:
    event_id: str
    security_id: str
    season: str
    sector: str
    release: date | None
    entry_day: date | None
    exit_day: date | None
    eligible: bool
    reasons: tuple[str, ...]
    contract_id: str | None = None
    entry_ask: float | None = None
    exit_bid: float | None = None
    exit_rule: str | None = None
    ramp: RampHistory | None = None
    score: ScoreResult | None = None
    trade: Trade | None = None
    result: EventResult | None = None
    flags: tuple[str, ...] = ()
    prior_returns: tuple[float, ...] = ()
    spread_abs: float | None = None
    spread_rel: float | None = None
    call_mid: float | None = None
    indicative: bool = False
    """True for a scan row: the quote is the cutoff close, not a fill."""

    @property
    def filled(self) -> bool:
        return self.trade is not None

    @property
    def status(self) -> str:
        if self.result is not None:
            return self.result.status
        return "none"

    @property
    def return_on_debit(self) -> float | None:
        return None if self.result is None else self.result.return_on_debit

    @property
    def primary_reason(self) -> str | None:
        return self.reasons[0] if self.reasons else None


# --- version resolution ---------------------------------------------------------


def resolve_version(
    versions: Sequence[EarningsEventVersion], calendar: SessionCalendar, entry_k: int
) -> tuple[EarningsEventVersion | None, str | None]:
    """The version known at the signal cutoff of its own entry session, or why none is.

    The entry session depends on the release date and the release date on the version,
    so the latest version fixes a provisional entry, the version known at that cutoff is
    taken, and the entry is recomputed once from it.
    """
    latest = max(versions, key=lambda v: v.version)

    def known_at(candidate: EarningsEventVersion) -> tuple[EarningsEventVersion | None, str | None]:
        entry = t_minus(calendar, candidate, entry_k)
        cutoff = calendar.close_at(signal_cutoff(calendar, entry))
        return event_eligibility(versions, cutoff)

    chosen, reason = known_at(latest)
    if chosen is not None and release_date(chosen) != release_date(latest):
        chosen, reason = known_at(chosen)
    return chosen, reason


# --- prior events ---------------------------------------------------------------


@dataclass(frozen=True)
class PriorReplay:
    """One earlier event replayed under the cell's rule (ramp inputs and Kelly return)."""

    release: date
    iv_entry: float | None
    iv_exit: float | None
    net_return: float | None
    contract_id: str | None = None


ReplayCache = dict[tuple[str, int, int, str], "PriorReplay | None"]
"""Replays depend only on the event and the entry, exit and expiry rules, not on the
stop, target or spread cell, so a grid computes each once."""


def replay_prior(prior: EventInputs, rule: Rule, calendar: SessionCalendar) -> PriorReplay | None:
    """IV at ``E`` and ``X`` of the rule's contract and its net return on debit.

    ``None`` when no version of the prior event is known, or its release cannot be placed.
    The same contract is held at both ends, as in the ramp definition (design 2.6).
    """
    version, _ = resolve_version(prior.versions, calendar, rule.entry_k)
    if version is None:
        return None
    entry = t_minus(calendar, version, rule.entry_k)
    exit_day = t_minus(calendar, version, rule.exit_k)
    cutoff_snap = prior.snapshots.get(signal_cutoff(calendar, entry))
    entry_snap = prior.snapshots.get(entry)
    exit_snap = prior.snapshots.get(exit_day)
    released = release_date(version)
    if cutoff_snap is None or entry_snap is None or exit_snap is None:
        return PriorReplay(released, None, None, None)
    sel = select_contract(cutoff_snap.chain, cutoff_snap.underlying_close, released, rule.expiry)
    if sel.contract is None:
        return PriorReplay(released, None, None, None)
    q_in = held_quote(entry_snap.chain, sel.contract.vendor_id)
    q_out = held_quote(exit_snap.chain, sel.contract.vendor_id)
    if q_in is None or q_out is None:
        return PriorReplay(released, None, None, None)
    ask, _ = entry_fill(q_in, sel.contract)
    net: float | None = None
    if ask is not None:
        trade = Trade(
            prior.event_id,
            entry,
            q_in.bid,
            q_in.ask,
            exit_day,
            q_out.bid,
            q_out.ask,
            exit_day,
            multiplier=sel.contract.multiplier or 100,
        )
        net = event_result(trade).return_on_debit
    return PriorReplay(released, q_in.iv, q_out.iv, net, sel.contract.vendor_id)


# --- one event ------------------------------------------------------------------


def _trend_inputs(
    closes: Sequence[tuple[date, float]], cutoff: date
) -> tuple[bool | None, bool | None, float | None]:
    series = [c for d, c in sorted(closes) if d <= cutoff]
    if not series:
        return None, None, None
    last = series[-1]
    s20, s50 = sma(series, SMA_SHORT), sma(series, SMA_LONG)
    above20 = None if s20.value is None else last > s20.value
    above50 = None if s50.value is None else last > s50.value
    high = max(series[-HIGH_WINDOW:])
    dist = (high - last) / high if high > 0 else None
    return above20, above50, dist


def evaluate_event(
    inp: EventInputs,
    priors: Sequence[EventInputs],
    rule: Rule,
    calendar: SessionCalendar,
    *,
    universe: UniverseConfig,
    history_start: date,
    macro_dates: frozenset[date] | None = None,
    norms: ScoreNorms | None = None,
    cache: ReplayCache | None = None,
    scan: bool = False,
) -> EventOutcome:
    """Run every gate for one event and, if it enters, its fill, exit and ledger row.

    ``scan=True`` stops after the gates and the score: the entry session has not traded
    yet, so the cutoff quote stands in for the fill and the row is marked ``indicative``.
    """
    version, reason = resolve_version(inp.versions, calendar, rule.entry_k)
    sector = inp.member.sector
    if version is None:
        latest = inp.latest
        return EventOutcome(
            inp.event_id,
            inp.security_id,
            season_of(release_date(latest)),
            sector,
            release_date(latest),
            None,
            None,
            False,
            (reason or "unavailable_at_cutoff",),
        )
    released = release_date(version)
    entry = t_minus(calendar, version, rule.entry_k)
    exit_day = t_minus(calendar, version, rule.exit_k)
    cutoff = signal_cutoff(calendar, entry)
    season = season_of(released)

    def drop(reasons: tuple[str, ...], **extra: object) -> EventOutcome:
        return EventOutcome(
            inp.event_id,
            inp.security_id,
            season,
            sector,
            released,
            entry,
            exit_day,
            False,
            reasons,
            **extra,  # type: ignore[arg-type]
        )

    def replay(p: EventInputs) -> PriorReplay | None:
        if cache is None:
            return replay_prior(p, rule, calendar)
        key = (p.event_id, rule.entry_k, rule.exit_k, rule.expiry)
        if key not in cache:
            cache[key] = replay_prior(p, rule, calendar)
        return cache[key]

    replays = [
        r for r in (replay(p) for p in priors if p.event_id != inp.event_id) if r is not None
    ]
    prior_returns = tuple(r.net_return for r in replays if r.net_return is not None)
    ramp = ramp_history(
        [PriorEventIv(r.release, r.iv_entry, r.iv_exit) for r in replays],
        regime_start=history_start,
        cutoff=cutoff,
    )
    request = EntryRequest(
        inp.member,
        version,
        entry,
        exit_day,
        ramp,
        macro_dates or frozenset(),
        universe,
        rule.expiry,
        rule.spread,
    )
    decision: EntryDecision = decide_entry(request, inp.snapshots, calendar)
    if not decision.enter or decision.contract is None:
        return drop(decision.reasons, ramp=ramp, flags=decision.flags)
    contract = decision.contract
    above20, above50, dist = _trend_inputs(inp.closes, cutoff)
    inputs = ScoreInputs(
        ramp_count=ramp.positive_count,
        median_ramp=ramp.median_ramp,
        rel_spread=decision.spread_rel,
        above_sma20=above20,
        above_sma50=above50,
        dist_to_high=dist,
    )
    used_norms = norms or ScoreNorms(
        DEFAULT_RAMP_CAP, DEFAULT_VOLUME_REF, DEFAULT_OPEN_INTEREST_REF
    )
    score = score_event(inputs, used_norms, SCORE_V1)
    if scan:
        cutoff_snap = inp.snapshots[cutoff]
        seen = held_quote(cutoff_snap.chain, contract.vendor_id)
        assert seen is not None  # decide_entry selected the contract from this chain
        return EventOutcome(
            inp.event_id,
            inp.security_id,
            season,
            sector,
            released,
            entry,
            exit_day,
            True,
            (),
            contract.vendor_id,
            seen.ask,
            None,
            None,
            ramp,
            score,
            None,
            None,
            decision.flags,
            prior_returns,
            decision.spread_abs,
            decision.spread_rel,
            (seen.ask + seen.bid) / 2,
            True,
        )
    entry_snap = inp.snapshots.get(entry)
    quote = None if entry_snap is None else held_quote(entry_snap.chain, contract.vendor_id)
    if quote is None:
        return drop(("no_entry_quote",), ramp=ramp, contract_id=contract.vendor_id)
    ask, bad = entry_fill(quote, contract)
    if ask is None:
        return drop((bad or "no_entry_fill",), ramp=ramp, contract_id=contract.vendor_id)

    closes: list[Close] = []
    bids: dict[date, float] = {}
    asks: dict[date, float] = {}
    for day in sorted(d for d in inp.snapshots if entry < d <= exit_day):
        held = held_quote(inp.snapshots[day].chain, contract.vendor_id)
        if held is not None:
            closes.append(Close(day, held.bid, held.iv))
            bids[day] = held.bid
            asks[day] = held.ask
    exit_decision: ExitDecision = evaluate_exit(
        entry_session=entry,
        exit_session=exit_day,
        entry_ask=ask,
        entry_iv=quote.iv,
        t3_session=t_minus(calendar, version, 3),
        closes=closes,
        rules=rule.exit_rules,
    )
    breach = None if exit_precedes_release(calendar, exit_day, version) else "release_before_exit"
    exit_on = exit_decision.session or exit_day
    trade = Trade(
        event_id=inp.event_id,
        entry_date=entry,
        entry_bid=quote.bid,
        entry_ask=ask,
        scheduled_exit=exit_day,
        exit_bid=exit_decision.price,
        exit_ask=asks.get(exit_on),
        exit_date=exit_decision.session,
        score=score.score,
        ticker=inp.security_id,
        season=season,
        breach=breach,
        marks=bids,
        prior_returns=prior_returns,
        multiplier=contract.multiplier or 100,
    )
    return EventOutcome(
        inp.event_id,
        inp.security_id,
        season,
        sector,
        released,
        entry,
        exit_on,
        True,
        (),
        contract.vendor_id,
        ask,
        exit_decision.price,
        exit_decision.rule,
        ramp,
        score,
        trade,
        event_result(trade),
        decision.flags,
        prior_returns,
        decision.spread_abs,
        decision.spread_rel,
        (quote.ask + quote.bid) / 2,
    )


def ramp_cap_from(ramps: Sequence[float]) -> float:
    """90th percentile of positive prior ramps (IV points), the median-ramp normalizer."""
    positive = sorted(r for r in ramps if r > 0)
    if not positive:
        return DEFAULT_RAMP_CAP
    index = min(len(positive) - 1, int(0.9 * len(positive)))
    return positive[index]


def evaluate_cell(
    inputs: Sequence[EventInputs],
    rule: Rule,
    calendar: SessionCalendar,
    *,
    universe: UniverseConfig,
    history_start: date,
    macro_dates: frozenset[date] | None = None,
    norm_ids: frozenset[str] | None = None,
    cache: ReplayCache | None = None,
) -> list[EventOutcome]:
    """Every event under one rule, in release-date then security order.

    Score norms come from the prior ramps of ``norm_ids`` (the training pool) so no
    held-out event shapes a normalizer; with no ids, from every event.
    """
    by_security: dict[str, list[EventInputs]] = defaultdict(list)
    for inp in inputs:
        by_security[inp.security_id].append(inp)
    ordered = sorted(inputs, key=lambda i: (release_date(i.latest), i.security_id))

    def run(inp: EventInputs, norms: ScoreNorms | None) -> EventOutcome:
        return evaluate_event(
            inp,
            by_security[inp.security_id],
            rule,
            calendar,
            universe=universe,
            history_start=history_start,
            macro_dates=macro_dates,
            norms=norms,
            cache=cache,
        )

    first = [run(i, None) for i in ordered]
    pool = [o for o in first if norm_ids is None or o.event_id in norm_ids]
    ramps = [r for o in pool if o.ramp is not None for r in o.ramp.ramps]
    norms = ScoreNorms(ramp_cap_from(ramps), DEFAULT_VOLUME_REF, DEFAULT_OPEN_INTEREST_REF)
    return [run(i, norms) for i in ordered]


def variant_returns(outcomes: Sequence[EventOutcome], variant: FillVariant) -> list[float]:
    """Resolved net returns on debit under one fill variant (ask/bid, midpoint, stress)."""
    out: list[float] = []
    for o in outcomes:
        if o.trade is None:
            continue
        row = event_result(o.trade, 1, variant)
        if row.status == "resolved" and row.return_on_debit is not None:
            out.append(row.return_on_debit)
    return out


def next_session(calendar: SessionCalendar, day: date) -> date:
    """The first exchange session strictly after ``day``."""
    cursor = day
    for _ in range(14):
        cursor += timedelta(days=1)
        if calendar.is_session(cursor):
            return cursor
    raise UsageError(f"calendar has no session within 14 days after {day.isoformat()}")


def scan_events(
    inputs: Sequence[EventInputs],
    calendar: SessionCalendar,
    *,
    as_of: date,
    exit_k: int,
    expiry: ExpiryRule,
    spread: SpreadRule,
    universe: UniverseConfig,
    history_start: date,
    macro_dates: frozenset[date] | None = None,
    norms: ScoreNorms | None = None,
) -> list[EventOutcome]:
    """Events whose entry session, were it the next one after ``as_of``, falls in T-15..T-5.

    One row per such event. The decision reads only sessions up to ``as_of``; the fill is
    not observable yet, so rows are ``indicative`` (design 5). Events already released,
    or whose next-session offset is outside the entry window, are not rows.
    """
    entry_day = next_session(calendar, as_of)
    by_security: dict[str, list[EventInputs]] = defaultdict(list)
    for inp in inputs:
        by_security[inp.security_id].append(inp)
    cache: ReplayCache = {}
    rows: list[EventOutcome] = []
    for inp in sorted(inputs, key=lambda i: (release_date(i.latest), i.security_id)):
        released = release_date(inp.latest)
        if released <= as_of:
            continue
        k = sum(
            1
            for n in range((released - entry_day).days)
            if calendar.is_session(entry_day + timedelta(days=n))
        )
        if not ENTRY_MIN <= k <= ENTRY_MAX or exit_k >= k:
            continue
        rows.append(
            evaluate_event(
                inp,
                by_security[inp.security_id],
                Rule(k, exit_k, expiry=expiry, spread=spread),
                calendar,
                universe=universe,
                history_start=history_start,
                macro_dates=macro_dates,
                norms=norms,
                cache=cache,
                scan=True,
            )
        )
    return rows


def mean_or_none(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


# --- partitions, grid and calibration -------------------------------------------


def split_events(
    inputs: Sequence[EventInputs], calendar: SessionCalendar
) -> tuple[SplitEvent, ...]:
    """Widest holding interval per event (T-15 to T-1) for purging, whatever the cell."""
    out: list[SplitEvent] = []
    for inp in inputs:
        version = inp.latest
        released = release_date(version)
        out.append(
            SplitEvent(
                inp.event_id,
                season_of(released),
                t_minus(calendar, version, ENTRY_MAX),
                t_minus(calendar, version, 1),
            )
        )
    return tuple(sorted(out, key=lambda e: (e.entry_day, e.event_id)))


@dataclass(frozen=True)
class Blocks:
    """Which events select, which are held out, and how that was decided."""

    mode: TrainingMode
    regime_start: date
    selection: tuple[str, ...]
    heldout: tuple[str, ...]
    purged: tuple[str, ...]
    excluded: tuple[str, ...]
    boundaries: tuple[Boundary, ...]
    note: str | None = None


def assign_blocks(
    events: Sequence[SplitEvent], *, training: TrainingMode, regime_start: date
) -> Blocks:
    """Divide events into a selection pool and one untouched held-out block (design 4.4).

    ``current-regime``: nothing before ``regime_start`` is used; the remaining seasons
    split chronologically into train, validation and a test season, with the last season
    held out. If there are too few seasons the split falls back to no validation season,
    then to no held-out block at all (stated in ``note``). ``pre-regime``: events before
    the start select, and the regime window is the held-out block.
    """
    part: RegimePartition = regime_partition(events, training=training, regime_start=regime_start)
    if training == "pre-regime":
        note = None if part.heldout else "no events fall inside the regime window"
        return Blocks(
            training,
            regime_start,
            part.training,
            part.heldout,
            part.purged,
            part.excluded,
            (),
            note,
        )
    pool = [e for e in events if e.event_id in set(part.training)]
    for validation in (1, 0):
        try:
            split: SeasonSplit = purged_split(pool, test_seasons=1, validation_seasons=validation)
        except UsageError:
            continue
        return Blocks(
            training,
            regime_start,
            (*split.train, *split.validation),
            split.test,
            split.purged,
            part.excluded,
            split.boundaries,
            None if validation else "too few seasons for a validation season",
        )
    return Blocks(
        training,
        regime_start,
        part.training,
        (),
        (),
        part.excluded,
        (),
        "too few seasons for a held-out block; every number is in-sample",
    )


@dataclass(frozen=True)
class GridEvaluation:
    sweep: SweepResult
    blocks: Blocks
    event_ids: tuple[str, ...]
    best_rule: Rule | None
    heldout_mean: float | None
    heldout_n: int
    calibration: tuple[CalibrationRow, ...]
    best_outcomes: tuple[EventOutcome, ...]
    cell_rules: Mapping[str, Rule]


def evaluate_grid(
    inputs: Sequence[EventInputs],
    grid: Mapping[str, Mapping[str, str]],
    calendar: SessionCalendar,
    *,
    universe: UniverseConfig,
    history_start: date,
    training: TrainingMode,
    regime_start: date,
    seed: int,
    resamples: int,
    block_length: int,
    exploration: bool,
    macro_dates: frozenset[date] | None = None,
) -> GridEvaluation:
    """Every cell on identical events, best cell on the selection pool, held-out scored once.

    ``returns[cell]`` has one entry per event in a shared order: the net return on
    debit if the cell traded it and it resolved, else ``None``. The p-value of the best
    selection-pool cell comes from ``run_sweep`` on the selection events only; the
    held-out events are read once, for that cell (design 4.3, 4.4).
    """
    events = split_events(inputs, calendar)
    blocks = assign_blocks(events, training=training, regime_start=regime_start)
    order = [
        i.event_id for i in sorted(inputs, key=lambda i: (release_date(i.latest), i.security_id))
    ]
    pool = frozenset(blocks.selection)
    rules = {cid: Rule.from_cell(p) for cid, p in grid.items()}
    outcomes: dict[str, list[EventOutcome]] = {}
    returns: dict[str, list[float | None]] = {}
    cache: ReplayCache = {}
    for cid, rule in rules.items():
        cell = evaluate_cell(
            inputs,
            rule,
            calendar,
            universe=universe,
            history_start=history_start,
            macro_dates=macro_dates,
            norm_ids=pool,
            cache=cache,
        )
        by_id = {o.event_id: o for o in cell}
        outcomes[cid] = cell
        returns[cid] = [
            by_id[e].return_on_debit if by_id[e].status == "resolved" else None for e in order
        ]
    sel_idx = [i for i, e in enumerate(order) if e in pool]
    if not sel_idx:
        raise UsageError(
            "no events fall in the selection pool",
            hint="widen the window, or check --training and --regime-start",
        )
    selection = {cid: [vals[i] for i in sel_idx] for cid, vals in returns.items()}
    sweep = run_sweep(
        selection,
        blocks.boundaries,
        seed=seed,
        block_length=min(block_length, len(sel_idx)),
        resamples=resamples,
        exploration=exploration,
    )
    heldout_idx = [i for i, e in enumerate(order) if e in set(blocks.heldout)]
    heldout_mean: float | None = None
    calibration: tuple[CalibrationRow, ...] = ()
    best_rule = rules.get(sweep.best_cell) if sweep.best_cell else None
    best_outcomes: tuple[EventOutcome, ...] = ()
    if sweep.best_cell is not None:
        best_outcomes = tuple(outcomes[sweep.best_cell])
        if heldout_idx:
            block = HeldOutBlock({cid: [returns[cid][i] for i in heldout_idx] for cid in returns})
            heldout_mean = block.score_once(sweep.best_cell)
            calibration = held_out_calibration(best_outcomes, blocks.heldout, blocks.selection)
    return GridEvaluation(
        sweep,
        blocks,
        tuple(order),
        best_rule,
        heldout_mean,
        sum(1 for i in heldout_idx if returns[sweep.best_cell or ""][i] is not None)
        if sweep.best_cell
        else 0,
        calibration,
        best_outcomes,
        rules,
    )


def held_out_calibration(
    outcomes: Sequence[EventOutcome],
    heldout: Sequence[str],
    training: Sequence[str],
) -> tuple[CalibrationRow, ...]:
    """Score deciles against realized net return on debit, held-out resolved events only."""
    held = set(heldout)
    rows: list[Scored] = []
    for o in outcomes:
        ret = o.return_on_debit
        if (
            o.event_id in held
            and o.score is not None
            and o.status == "resolved"
            and ret is not None
        ):
            rows.append(Scored(o.event_id, o.score.score, ret))
    if not rows:
        return ()
    return calibration_table(rows, training)

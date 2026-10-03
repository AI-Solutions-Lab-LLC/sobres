"""Fetch the sessions an event replay needs and hand them to ``core`` (0018 C2a).

For each confirmed-or-estimated event the replay reads the 16 sessions before the
release (T-16 to T-1: the signal cutoff of a T-15 entry through the last exit). For each
session this collects the underlying close and a call chain on the expiries the two
expiry rules pick, limited to the strikes nearest that session's close. Quotes are
requested under one ``RequestBudget``; when it runs out the collection stops at that
point, says so, and every event still shows what it did get (OD12): a missing session
becomes ``no_cutoff_data`` or an unresolved exit, never a filled-in number.

A provider failure on one name (its retries exhausted on a timeout or a throttle, or any
other ``ProviderError``) skips that name's events with reason ``rate_limited`` or
``provider_error`` and the collection goes on (0027). Only when every name failed does the
last error propagate.

This module fetches and shapes data. It does no policy: gates, fills and scoring live
in ``sobres.core.options.pipeline``.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from sobres.core.errors import ProviderError, RateLimitedError
from sobres.core.options.calendar import SessionCalendar, release_date, t_minus
from sobres.core.options.models import EarningsEventVersion, OptionContract, UniverseMember
from sobres.core.options.pipeline import ENTRY_MAX, EventInputs
from sobres.core.options.strategy import (
    EXPIRY_MIN_DAYS,
    ChainQuote,
    ExpiryRule,
    SessionSnapshot,
    select_expiry,
)
from sobres.data.options.base import OptionsDataSource, RequestBudget

STRIKE_WIDTH = 3
"""Strikes kept per expiry on each side of the one nearest the underlying, plus that one."""
STRIKE_BAND = 0.30
"""Contracts are read from ``(1 - band) x`` the lowest to ``(1 + band) x`` the highest close
of the event's sessions; ``STRIKE_WIDTH`` strikes each side of the money sit well inside."""
EXPIRY_LOOKAHEAD_DAYS = 45
"""Days past release + ``EXPIRY_MIN_DAYS`` still read: longer than a monthly cycle, so the
expiry either rule picks is always in the window, even on a chain with no weeklies."""
CLOSE_LOOKBACK_DAYS = 380
"""Calendar days of underlying closes read for the trend and 52-week features."""

Closes = Callable[[str, date, date], Sequence[tuple[date, float]]]


@dataclass
class Collected:
    inputs: list[EventInputs] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)
    requests_spent: int = 0
    truncated: str | None = None
    """The budget message when collection stopped early."""
    failed: dict[str, str] = field(default_factory=dict)
    """Names whose provider reads failed, with the error, after collection (0027)."""


def group_versions(
    versions: Sequence[EarningsEventVersion],
) -> dict[tuple[str, str], tuple[EarningsEventVersion, ...]]:
    grouped: dict[tuple[str, str], list[EarningsEventVersion]] = defaultdict(list)
    for v in versions:
        grouped[(v.security_id, v.fiscal_quarter)].append(v)
    return {k: tuple(sorted(vs, key=lambda v: v.version)) for k, vs in sorted(grouped.items())}


def _windows(
    versions: Sequence[EarningsEventVersion], calendar: SessionCalendar
) -> tuple[list[date], date]:
    """Sessions T-16..T-1 for every distinct release date of the event, and the latest."""
    sessions: set[date] = set()
    releases = sorted({release_date(v) for v in versions})
    for v in versions:
        for k in range(1, ENTRY_MAX + 2):
            sessions.add(t_minus(calendar, v, k))
    return sorted(sessions), releases[-1]


def _chain_contracts(
    contracts: Sequence[OptionContract], releases: Sequence[date]
) -> list[OptionContract]:
    """Calls on the expiries either rule picks for any of the event's release dates."""
    calls = [c for c in contracts if c.right == "C"]
    expiries = {c.expiry for c in calls}
    wanted: set[date] = set()
    for released in releases:
        rules: tuple[ExpiryRule, ...] = ("after_14d", "first_after")
        for rule in rules:
            picked = select_expiry(expiries, released, rule)
            if picked is not None:
                wanted.add(picked)
    return [c for c in calls if c.expiry in wanted]


def _nearest_strikes(contracts: Sequence[OptionContract], close: float) -> list[OptionContract]:
    """Per expiry, the strike nearest ``close`` (ties lower) and ``STRIKE_WIDTH`` each side."""
    by_expiry: dict[date, list[OptionContract]] = defaultdict(list)
    for c in contracts:
        by_expiry[c.expiry].append(c)
    kept: list[OptionContract] = []
    for group in by_expiry.values():
        strikes = sorted({c.strike for c in group})
        centre = min(range(len(strikes)), key=lambda i: (abs(strikes[i] - close), strikes[i]))
        lo, hi = max(0, centre - STRIKE_WIDTH), min(len(strikes), centre + STRIKE_WIDTH + 1)
        chosen = set(strikes[lo:hi])
        kept.extend(c for c in group if c.strike in chosen)
    return kept


def collect_event_inputs(
    options: OptionsDataSource,
    versions: Sequence[EarningsEventVersion],
    members: Mapping[str, UniverseMember],
    calendar: SessionCalendar,
    closes: Closes,
    budget: RequestBudget,
    *,
    progress: Callable[[float, str], None] | None = None,
) -> Collected:
    """One ``EventInputs`` per ``(security, quarter)`` whose name is in ``members``."""
    out = Collected()
    groups = group_versions(versions)
    total = max(len(groups), 1)
    contract_cache: dict[tuple[str, date], list[OptionContract]] = {}
    close_cache: dict[str, dict[date, float]] = {}
    stopped = False
    reasons: dict[str, str] = {}
    last_error: ProviderError | None = None
    for index, ((security, quarter), event_versions) in enumerate(groups.items()):
        key = f"{security}-{quarter}"
        member = members.get(security)
        if member is None:
            out.skipped[key] = "not_in_universe"
            continue
        if stopped:
            out.skipped[key] = "request_budget_exhausted"
            continue
        if security in reasons:
            out.skipped[key] = reasons[security]
            continue
        try:
            stopped = _collect_one(
                out,
                options,
                groups,
                (security, quarter),
                event_versions,
                member,
                calendar,
                closes,
                budget,
                contract_cache,
                close_cache,
            )
        except ProviderError as exc:
            last_error = exc
            reasons[security] = (
                "rate_limited" if isinstance(exc, RateLimitedError) else "provider_error"
            )
            out.failed[security] = str(exc)
            out.skipped[key] = reasons[security]
            continue
        if progress is not None:
            progress((index + 1) / total, f"collected {key}")
    if last_error is not None and not out.inputs:
        raise last_error
    return out


def _collect_one(
    out: Collected,
    options: OptionsDataSource,
    groups: Mapping[tuple[str, str], tuple[EarningsEventVersion, ...]],
    event: tuple[str, str],
    event_versions: tuple[EarningsEventVersion, ...],
    member: UniverseMember,
    calendar: SessionCalendar,
    closes: Closes,
    budget: RequestBudget,
    contract_cache: dict[tuple[str, date], list[OptionContract]],
    close_cache: dict[str, dict[date, float]],
) -> bool:
    """Collect one event into ``out``; True when the request budget stopped the collection."""
    security, quarter = event
    stopped = False
    sessions, latest_release = _windows(event_versions, calendar)
    if security not in close_cache:
        span_start = min(
            _windows(v, calendar)[0][0] for (s, _), v in groups.items() if s == security
        )
        span_end = max(_windows(v, calendar)[1] for (s, _), v in groups.items() if s == security)
        close_cache[security] = dict(
            closes(security, span_start - timedelta(days=CLOSE_LOOKBACK_DAYS), span_end)
        )
    history = close_cache[security]
    releases = sorted({release_date(v) for v in event_versions})
    first = sessions[0]
    listed = contract_cache.get((security, first))
    if listed is None:
        around = [history[d] for d in sessions if d in history]
        listed = contract_cache[(security, first)] = _chain_contracts(
            options.contracts(
                security,
                first,
                expiry_from=releases[0] + timedelta(days=1),
                expiry_to=releases[-1] + timedelta(days=EXPIRY_MIN_DAYS + EXPIRY_LOOKAHEAD_DAYS),
                strike_min=min(around) * (1 - STRIKE_BAND) if around else None,
                strike_max=max(around) * (1 + STRIKE_BAND) if around else None,
            ),
            releases,
        )
    snapshots: dict[date, SessionSnapshot] = {}
    for session in sessions:
        close = history.get(session)
        if close is None or not listed:
            continue
        wanted = _nearest_strikes([c for c in listed if c.expiry >= session], close)
        by_id = {c.vendor_id: c for c in wanted}
        batch = options.eod_quotes(sorted(by_id), session, budget)
        out.requests_spent += batch.requests_spent
        chain = tuple(
            ChainQuote(by_id[o.quote.contract_id], o.quote)
            for o in batch.observations
            if o.quote.contract_id in by_id
        )
        if chain:
            snapshots[session] = SessionSnapshot(session, close, chain)
        if batch.checkpoint is not None:
            out.truncated = batch.checkpoint.reason
            stopped = True
            break
    trend = tuple((d, c) for d, c in sorted(history.items()) if d <= latest_release)
    out.inputs.append(EventInputs(security, quarter, event_versions, member, snapshots, trend))
    return stopped

"""The max in-the-money call strategy's rules (0031 design 3, 4 and 6).

Pure: strikes, quotes and prices in, choices and decisions out.

* **Contract** (D12): always 0028's Largest ITM, ``max { K : K < close }`` compared in cents.
  A strike equal to the close is at the money, not in the money, and is never bought.
* **Spread gate** (D2): ``round(100 * ask) - round(100 * bid) <= 5`` on a valid quote, for the
  Largest ITM, the Smallest OTM and the bought contract (which is the Largest ITM).
* **Levels** (D7), fixed at entry and never recomputed: with ``target`` the 0028 Target Call
  Price and ``P0`` the entry price, the max projected profit is ``M = target - P0``, the
  take-profit level ``P0 + 0.75 M`` and the stop level ``0.70 P0``. ``M <= 0`` is no entry.
* **Decisions**: at each check, the first of take-profit (price at or above its level), stop
  (at or below its level) or the time exit at ``S-1`` 15:00, else hold.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from sobres.core.options.calendar import SessionCalendar
from sobres.core.options.pricing import bs_call

MAX_SPREAD_CENTS = 5
"""The owner's liquidity gate: a bid-ask spread of $0.05 or less, in cents (D2)."""
TAKE_PROFIT_SHARE = 0.75
"""Share of the max projected profit at which the position is sold (D7)."""
STOP_LOSS = 0.30
"""Loss on the entry price at which the position is sold (D7)."""
GATED_GROUPS: tuple[str, ...] = ("Largest ITM", "Smallest OTM")
"""The two bracket calls the gate tests; the bought contract is the Largest ITM."""

STALE_AFTER = timedelta(minutes=15)
"""A quote older than this at a check is labelled ``stale`` (0031 MX11)."""

Action = Literal["hold", "take_profit", "stop_loss", "time_exit"]
SkipReason = Literal["spread_wide", "no_projected_profit", "no_quote"]
Quote = tuple[float | None, float | None]


def cents(price: float) -> int:
    return round(100 * price)


def max_itm_strike(strikes: Iterable[float], close: float) -> float | None:
    """The highest strike strictly below ``close`` in cents; None when there is none (MX3).

    The same strike as 0028's Largest ITM (``scan_report.bracket``).
    """
    below = [float(k) for k in strikes if cents(float(k)) < cents(close)]
    return max(below) if below else None


def spread_ok(bid: float | None, ask: float | None) -> bool:
    """A valid quote (positive bid, ask at or above bid) at most $0.05 wide, in cents."""
    if bid is None or ask is None or bid <= 0 or ask < bid:
        return False
    return cents(ask) - cents(bid) <= MAX_SPREAD_CENTS


def failed_groups(
    quotes: Mapping[str, tuple[float | None, float | None] | None],
) -> list[str]:
    """The gated groups whose quote fails the $0.05 gate; a missing group fails (MX4)."""
    failed: list[str] = []
    for group in GATED_GROUPS:
        q = quotes.get(group)
        if q is None or not spread_ok(*q):
            failed.append(group)
    return failed


@dataclass(frozen=True)
class Levels:
    """Exit levels fixed at entry (D7). Prices per share."""

    target: float
    entry: float
    max_profit: float
    take_profit: float
    stop: float


def levels(
    target: float,
    entry: float,
    *,
    take_profit_share: float = TAKE_PROFIT_SHARE,
    stop_loss: float = STOP_LOSS,
) -> Levels | None:
    """The levels for an entry at ``entry`` against ``target``; None when ``M <= 0`` (MX8).

    ``M = target - entry``, take-profit ``entry + share * M``, stop ``(1 - loss) * entry``.
    Worked example (design 6): target 6.00, entry 4.00 gives M 2.00, take-profit 5.50 and
    stop 2.80.
    """
    max_profit = target - entry
    if entry <= 0 or max_profit <= 0:
        return None
    return Levels(
        target,
        entry,
        max_profit,
        entry + take_profit_share * max_profit,
        (1.0 - stop_loss) * entry,
    )


@dataclass(frozen=True)
class Decision:
    action: Action
    price: float | None
    overshoot: float | None = None
    """How far past its level an exit price was, per share; 0 when it was exactly at it."""


_EPS = 1e-9


def decide(lv: Levels, price: float | None, *, final_check: bool) -> Decision:
    """The decision at one check (MX6, MX7, MX9).

    ``final_check`` is the 15:00 ET check on ``S-1``, which exits whatever the price. A
    missing price holds, except at the final check, which still exits (and records no price).
    """
    if price is not None:
        if price >= lv.take_profit - _EPS:
            return Decision("take_profit", price, max(0.0, price - lv.take_profit))
        if price <= lv.stop + _EPS:
            return Decision("stop_loss", price, max(0.0, lv.stop - price))
    if final_check:
        return Decision("time_exit", price)
    return Decision("hold", price)


def target_price(
    *, spot: float, strike: float, years_target: float, rate: float, target_iv: float | None
) -> float | None:
    """0028's Target Call Price: Black-Scholes at the target IV on the target date, with the
    spot held at the scan date's close (0028 design 4; 0031 D7 fixes it at entry).

    None when there is no target IV or it is not positive (``Invalid Target IV``).
    """
    if target_iv is None or target_iv <= 0:
        return None
    return bs_call(spot, strike, years_target, rate, target_iv).value


@dataclass(frozen=True)
class EntryDecision:
    """``enter`` or ``skip`` at the report's close, the entry (0031 D13, MX4, MX8)."""

    action: Literal["enter", "skip"]
    reason: SkipReason | None = None
    group: str | None = None
    """The bracket call that failed the gate or had no quote."""
    mid: float | None = None
    """``P0``: the Largest ITM's closing mid, the entry price the levels use."""
    ask: float | None = None
    levels: Levels | None = None


def entry_decision(target: float | None, quotes: Mapping[str, Quote | None]) -> EntryDecision:
    """The entry decision from the Largest ITM and Smallest OTM closing quotes (MX4, MX8).

    In order: a missing or invalid quote is ``no_quote``; a quote wider than $0.05 is
    ``spread_wide``; a target not above the Largest ITM's mid is ``no_projected_profit``;
    otherwise ``enter`` at that mid, with the levels fixed from it.
    """
    for group in GATED_GROUPS:
        q = quotes.get(group)
        if q is None or q[0] is None or q[1] is None or q[0] <= 0 or q[1] < q[0]:
            return EntryDecision("skip", "no_quote", group)
    for group in GATED_GROUPS:
        bid, ask = quotes[group] or (None, None)
        if not spread_ok(bid, ask):
            return EntryDecision("skip", "spread_wide", group)
    bid, ask = quotes["Largest ITM"] or (None, None)
    assert bid is not None and ask is not None
    mid = (bid + ask) / 2.0
    lv = None if target is None else levels(target, mid)
    if lv is None:
        return EntryDecision("skip", "no_projected_profit", None, mid, ask)
    return EntryDecision("enter", None, None, mid, ask, lv)


def stale(quoted_at: datetime | None, at: datetime) -> bool:
    """A quote more than 15 minutes from the check time, or none at all (MX11)."""
    return quoted_at is None or abs(at - quoted_at) > STALE_AFTER


REFERENCE_MIN_SESSIONS = 10
"""The liquidity scan's reference expiry is at least this many sessions out (0031 A7)."""


def standard_monthly(expiry: date, calendar: SessionCalendar) -> bool:
    """The standard monthly expiry: the month's third Friday, or the session before it when
    that Friday is an exchange holiday (OCC expiration calendar)."""
    first = expiry.replace(day=1)
    friday = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
    if not calendar.is_session(friday):
        friday = calendar.session_before(friday, 1)
    return expiry == friday


def reference_expiry(
    expiries: Iterable[date], scan_day: date, calendar: SessionCalendar
) -> date | None:
    """The earliest standard monthly expiry 10 or more sessions after ``scan_day`` (A7)."""
    found = [
        e
        for e in set(expiries)
        if standard_monthly(e, calendar)
        and calendar.sessions_between(scan_day, e) >= REFERENCE_MIN_SESSIONS
    ]
    return min(found) if found else None

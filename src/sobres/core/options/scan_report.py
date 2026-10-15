"""The daily pre-earnings report (``options scan-report``, 0028): pure rules and row assembly.

What sits here, all of it I/O-free:

- the strike bracket on the report's expiry (Largest ITM, Smallest OTM, exact ATM);
- the dividend rule over ``[run date, expiry]`` (declared, projected, unavailable);
- each prior event's ramp window and IV, measured at the same session offsets as the
  report (11 sessions and 1 session before the reaction session);
- the Exclude Reason vocabulary, its order, and the row it produces.

Prices come from :mod:`sobres.core.options.pricing`. Fetching, the rate lookup and the
file write are the adapter's job (``sobres.cli.commands.options``).
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from itertools import pairwise
from typing import Any, Literal

from sobres.core.options.calendar import REPORT_OFFSET, SessionCalendar
from sobres.core.options.features import RampHistory
from sobres.core.options.max_itm import GATED_GROUPS, entry_decision, failed_groups, spread_ok
from sobres.core.options.models import DividendSchedule
from sobres.core.options.pricing import bs_call, implied_vol

GROUPS: tuple[str, ...] = ("ATM", "Largest ITM", "Smallest OTM")
FIELDS: tuple[str, ...] = (
    "Call Description",
    "Call Price",
    "Call IV",
    "Target IV",
    "Target Call Price",
)
BASE_COLUMNS: tuple[str, ...] = (
    "Ticker",
    "Market Cap",
    "Last Closing Price",
    "Earnings Date",
    "Before Open/ After Close",
)
EXCLUDE_REASON = "Exclude Reason"
TARGET_OFFSET = 1
"""Sessions before the reaction session at which the target price is valued (0028 D16)."""

INSUFFICIENT_HISTORY = "Insufficient History"
DIVIDEND = "Dividend"
DIVIDEND_DATA_UNAVAILABLE = "Dividend Data Unavailable"
NO_EXPIRY = "No Expiry"
PROVIDER_ERROR = "Provider Error"
NO_STRIKE = "No Strike"
NO_QUOTE = "No Quote"
IV_UNAVAILABLE = "IV Unavailable"
INVALID_TARGET_IV = "Invalid Target IV"
SPREAD_WIDE = "Spread Wide"
"""0031's $0.05 gate failed on a quoted bracket call; it blanks nothing (MXR2)."""
BUY_GROUP = "Largest ITM"
"""The contract 0031 buys: always the highest strike below the close (D12)."""
ROW_REASONS: tuple[str, ...] = (
    INSUFFICIENT_HISTORY,
    DIVIDEND,
    DIVIDEND_DATA_UNAVAILABLE,
    NO_EXPIRY,
    PROVIDER_ERROR,
)
GROUP_REASONS: tuple[str, ...] = (
    NO_STRIKE,
    NO_QUOTE,
    IV_UNAVAILABLE,
    INVALID_TARGET_IV,
    SPREAD_WIDE,
)
REASON_SEPARATOR = "; "

DIVIDEND_LOOKBACK_DAYS = 456
"""About 15 months: a name needs two ex-dates in this span for a next one to be projected."""
DIVIDEND_HISTORY_DAYS = 730
"""24 months of past ex-dates are read; none in that span means the name pays none."""
DIVIDEND_INTERVALS_FROM = 4
"""The projection uses the median interval between the last four ex-dates."""
DIVIDEND_SLACK_DAYS = 7
"""A projected ex-date counts as ``[next - 7 days, next + 7 days]``."""
DECLARED_SLACK_DAYS = 1
"""A declared ex-date also covers the day after it: yfinance converts the vendor's midnight
timestamp through UTC and reports the day before the exchange's ex-date (MSFT 2026-08-20
reads as 2026-08-19), so a date one day before the run date may be the run date itself."""

DividendBasis = Literal["declared", "projected"]
IvSource = Literal["inverted", "vendor"]


def flat_columns() -> list[str]:
    """The report's columns with group-prefixed option fields (``ATM Call Price``)."""
    return [
        *BASE_COLUMNS,
        *(f"{g} {f}" for g in GROUPS for f in FIELDS),
        EXCLUDE_REASON,
    ]


def reason_vocabulary() -> list[str]:
    """Every Exclude Reason spelling the report may produce, in their fixed order."""
    return [*ROW_REASONS, *(f"{r}: {g}" for r in GROUP_REASONS for g in GROUPS)]


def order_reasons(reasons: Iterable[str]) -> list[str]:
    """Reasons in vocabulary order: row reasons first, then group reasons by kind and group."""
    rank = {r: i for i, r in enumerate(reason_vocabulary())}
    return sorted(set(reasons), key=lambda r: rank[r])


# --- contract selection ---------------------------------------------------------


@dataclass(frozen=True)
class Bracket:
    """Strikes around the close on one expiry; ``None`` where there is none."""

    atm: float | None
    largest_itm: float | None
    smallest_otm: float | None

    def strike(self, group: str) -> float | None:
        return {
            "ATM": self.atm,
            "Largest ITM": self.largest_itm,
            "Smallest OTM": self.smallest_otm,
        }[group]


def _cents(value: float) -> int:
    return round(100 * value)


def bracket(strikes: Iterable[float], spot: float) -> Bracket:
    """Largest ITM ``max(K < S)``, Smallest OTM ``min(K > S)``, ATM ``K == S`` to the cent.

    Strikes and the close are compared in cents, so a 100.00 close against a 100 strike is
    at the money and neither in nor out of it (0028 D1).
    """
    s = _cents(spot)
    listed = sorted({float(k) for k in strikes})
    below = [k for k in listed if _cents(k) < s]
    above = [k for k in listed if _cents(k) > s]
    at = [k for k in listed if _cents(k) == s]
    return Bracket(
        at[0] if at else None,
        below[-1] if below else None,
        above[0] if above else None,
    )


# --- dividends ------------------------------------------------------------------


@dataclass(frozen=True)
class DividendCheck:
    reason: str | None
    basis: DividendBasis | None = None
    projected: date | None = None


def projected_ex_date(history: Sequence[date], after: date) -> date | None:
    """Next ex-date: the last one plus the median interval between the last four.

    When that date is already more than a week before ``after`` (a payment the history
    has not caught up with), the interval is added again until it is not.
    """
    dates = sorted(set(history))[-DIVIDEND_INTERVALS_FROM:]
    if len(dates) < 2:
        return None
    gaps = [(b - a).days for a, b in pairwise(dates)]
    step = timedelta(days=round(statistics.median(gaps)))
    if step.days <= 0:
        return None
    nxt = dates[-1] + step
    while nxt + timedelta(days=DIVIDEND_SLACK_DAYS) < after:
        nxt += step
    return nxt


def dividend_check(
    schedule: DividendSchedule | None, run_date: date, expiry: date
) -> DividendCheck:
    """Whether an ex-dividend date falls in ``[run_date, expiry]`` (0028 D4, D13).

    1. A declared ex-date on or after the run date (one day of slack, see
       ``DECLARED_SLACK_DAYS``) decides: inside the window is ``Dividend`` (declared),
       after it is no dividend.
    2. Otherwise two or more ex-dates in the last 15 months project the next one; its
       week either side meeting the window is ``Dividend`` (projected).
    3. A read that failed (``schedule`` is None), or a payer with past ex-dates whose next
       one cannot be projected, is ``Dividend Data Unavailable``. A name is never assumed
       to pay none.
    4. No ex-date in 24 months: no dividend.
    """
    if schedule is None:
        return DividendCheck(DIVIDEND_DATA_UNAVAILABLE)
    slack = timedelta(days=DECLARED_SLACK_DAYS)
    upcoming = sorted(d for d in schedule.declared if d + slack >= run_date)
    if upcoming:
        if upcoming[0] <= expiry:
            return DividendCheck(DIVIDEND, "declared")
        return DividendCheck(None)
    past = sorted(
        d for d in schedule.history if run_date - timedelta(days=DIVIDEND_HISTORY_DAYS) <= d
    )
    if not past:
        return DividendCheck(None)
    recent = [d for d in past if d >= run_date - timedelta(days=DIVIDEND_LOOKBACK_DAYS)]
    nxt = projected_ex_date(past, run_date) if len(recent) >= 2 else None
    if nxt is None:
        return DividendCheck(DIVIDEND_DATA_UNAVAILABLE)
    slack = timedelta(days=DIVIDEND_SLACK_DAYS)
    if nxt - slack <= expiry and nxt + slack >= run_date:
        return DividendCheck(DIVIDEND, "projected", nxt)
    return DividendCheck(None, projected=nxt)


def ex_date_between(schedule: DividendSchedule | None, start: date, end: date) -> bool | None:
    """Whether a known past ex-date falls in ``[start, end]``; None when unknown."""
    if schedule is None:
        return None
    return any(start <= d <= end for d in (*schedule.history, *schedule.declared))


# --- prior events and the ramp --------------------------------------------------


def ramp_window(calendar: SessionCalendar, reaction: date) -> tuple[date, date]:
    """``(entry, target)`` sessions for an event: 11 and 1 sessions before its reaction."""
    return (
        calendar.session_before(reaction, REPORT_OFFSET),
        calendar.session_before(reaction, TARGET_OFFSET),
    )


@dataclass(frozen=True)
class PriorRamp:
    """One prior event's IV at both ends of its window, with where the IV came from."""

    release: date
    session: str
    entry: date
    target: date
    contract_id: str | None
    iv_entry: float | None
    iv_target: float | None
    source: IvSource | None
    note: str | None = None

    @property
    def ramp(self) -> float | None:
        if self.iv_entry is None or self.iv_target is None:
            return None
        return 100.0 * (self.iv_target - self.iv_entry)


def prior_iv(
    *,
    mid: float | None,
    spot: float,
    strike: float,
    years: float,
    rate: float,
    dividend_in_window: bool | None,
    vendor_iv: float | None,
) -> tuple[float | None, IvSource]:
    """A prior quote's IV: inverted from the mid with no dividend in the window, else the
    vendor's (0028 design 5)."""
    if dividend_in_window is False and mid is not None:
        return implied_vol(mid, spot, strike, years, rate).value, "inverted"
    return vendor_iv, "vendor"


# --- the row --------------------------------------------------------------------


@dataclass(frozen=True)
class GroupQuote:
    """The close quote of one bracket contract."""

    contract_id: str
    strike: float
    bid: float | None
    ask: float | None
    vendor_iv: float | None = None


@dataclass(frozen=True)
class RowInputs:
    """Everything one report row needs, already fetched."""

    ticker: str
    market_cap: float | None
    close: float
    release: date
    session: str
    run_date: date
    target_date: date
    years_now: float
    years_target: float
    rate: float
    ramp: RampHistory | None
    dividend: DividendCheck
    expiry: date | None = None
    bracket: Bracket | None = None
    quotes: Mapping[str, GroupQuote] = field(default_factory=dict)
    provider_error: bool = False


@dataclass(frozen=True)
class GroupResult:
    group: str
    strike: float | None
    contract_id: str | None = None
    description: str | None = None
    bid: float | None = None
    ask: float | None = None
    price: float | None = None
    iv: float | None = None
    target_iv: float | None = None
    target_price: float | None = None
    vendor_iv: float | None = None
    reason: str | None = None


@dataclass(frozen=True)
class ReportRow:
    ticker: str
    market_cap: float | None
    close: float | None
    release: date
    session: str
    expiry: date | None
    groups: tuple[GroupResult, ...]
    reasons: tuple[str, ...]

    @property
    def excluded(self) -> bool:
        return bool(self.reasons)

    def values(self) -> dict[str, Any]:
        """The flat row: the five base columns, fifteen option fields, Exclude Reason."""
        out: dict[str, Any] = {
            "Ticker": self.ticker,
            "Market Cap": None if self.market_cap is None else round(self.market_cap),
            "Last Closing Price": self.close,
            "Earnings Date": self.release.isoformat(),
            "Before Open/ After Close": "BO" if self.session == "BMO" else "AC",
        }
        for g in self.groups:
            out[f"{g.group} Call Description"] = g.description
            out[f"{g.group} Call Price"] = g.price
            out[f"{g.group} Call IV"] = g.iv
            out[f"{g.group} Target IV"] = g.target_iv
            out[f"{g.group} Target Call Price"] = g.target_price
        out[EXCLUDE_REASON] = REASON_SEPARATOR.join(self.reasons) or None
        return out


def describe(ticker: str, expiry: date, strike: float) -> str:
    """``AAPL 2026-11-06 105 C``: the underlying, the expiry, the strike and the right."""
    return f"{ticker} {expiry.isoformat()} {strike:g} C"


def _blank(group: str, strike: float | None = None) -> GroupResult:
    return GroupResult(group, strike)


def _group(inp: RowInputs, group: str, median_ramp: float) -> GroupResult:
    assert inp.bracket is not None and inp.expiry is not None
    strike = inp.bracket.strike(group)
    if strike is None:
        reason = None if group == "ATM" else f"{NO_STRIKE}: {group}"
        return GroupResult(group, None, reason=reason)
    q = inp.quotes.get(group)
    if q is None or q.bid is None or q.ask is None or q.bid <= 0 or q.ask < q.bid:
        return GroupResult(
            group,
            strike,
            None if q is None else q.contract_id,
            None,
            None if q is None else q.bid,
            None if q is None else q.ask,
            vendor_iv=None if q is None else q.vendor_iv,
            reason=f"{NO_QUOTE}: {group}",
        )
    mid = (q.bid + q.ask) / 2.0
    base = GroupResult(
        group,
        strike,
        q.contract_id,
        describe(inp.ticker, inp.expiry, strike),
        q.bid,
        q.ask,
        mid,
        vendor_iv=q.vendor_iv,
    )
    iv = implied_vol(mid, inp.close, strike, inp.years_now, inp.rate).value
    if iv is None:
        return _with(base, reason=f"{IV_UNAVAILABLE}: {group}")
    target_iv = iv + median_ramp / 100.0
    if target_iv <= 0:
        return _with(base, iv=iv, reason=f"{INVALID_TARGET_IV}: {group}")
    target = bs_call(inp.close, strike, inp.years_target, inp.rate, target_iv).value
    return _with(base, iv=iv, target_iv=target_iv, target_price=target)


def _with(g: GroupResult, **changes: Any) -> GroupResult:
    return replace(g, **changes)


def assemble_row(inp: RowInputs) -> ReportRow:
    """One report row (0028 design 7).

    A row reason (provider error, insufficient history, dividend, unavailable dividend
    data, no expiry) blanks every option field and stops evaluation. Otherwise each group
    is filled independently and adds its own reason. The first five columns are always
    filled.
    """

    def row(reasons: Sequence[str], groups: Sequence[GroupResult] | None = None) -> ReportRow:
        return ReportRow(
            inp.ticker,
            inp.market_cap,
            inp.close,
            inp.release,
            inp.session,
            inp.expiry,
            tuple(groups) if groups is not None else tuple(_blank(g) for g in GROUPS),
            tuple(order_reasons(reasons)),
        )

    if inp.provider_error:
        return row([PROVIDER_ERROR])
    if inp.ramp is None or inp.ramp.status != "ok" or inp.ramp.median_ramp is None:
        return row([INSUFFICIENT_HISTORY])
    if inp.dividend.reason is not None:
        return row([inp.dividend.reason])
    if inp.expiry is None or inp.bracket is None:
        return row([NO_EXPIRY])
    groups = [_group(inp, g, inp.ramp.median_ramp) for g in GROUPS]
    reasons = [g.reason for g in groups if g.reason]
    reasons += [f"{SPREAD_WIDE}: {g}" for g in _wide(groups)]
    return row(reasons, groups)


def _wide(groups: Sequence[GroupResult]) -> list[str]:
    """Gated groups whose quote is there but wider than $0.05 (0031 MX4, MXR2).

    A missing strike or quote already has its own reason; it also fails the gate (see
    ``buy``), but is not named twice.
    """
    by_group = {g.group: g for g in groups}
    wide: list[str] = []
    for name in GATED_GROUPS:
        g = by_group.get(name)
        if g is None or g.bid is None or g.ask is None or g.bid <= 0 or g.ask < g.bid:
            continue  # missing or invalid: already ``No Strike`` or ``No Quote``
        if not spread_ok(g.bid, g.ask):
            wide.append(name)
    return wide


def buy(row: ReportRow) -> dict[str, Any]:
    """The entry decision at the run date's close for ``row`` (0031 MXR2, MX4, MX8, D13).

    The report is for that day's purchases: the max in-the-money call (always the Largest
    ITM) is bought at the close's mid when both bracket calls quote within $0.05 and the
    target is above that mid. ``candidate`` says whether to buy; ``reason`` says why not
    (``excluded`` for a row reason, else ``no_quote``, ``spread_wide`` or
    ``no_projected_profit``), with the levels fixed from the entry when it is a candidate.
    A row blanked by a row reason, or with no strike below the close, is ``excluded``.
    """
    g = next((x for x in row.groups if x.group == BUY_GROUP), None)
    if g is None or g.strike is None:
        return {
            "group": BUY_GROUP,
            "contract": None,
            "strike": None,
            "target_price": None,
            "gate_failures": list(GATED_GROUPS),
            "candidate": False,
            "reason": "excluded",
            "entry_price": None,
            "take_profit": None,
            "stop": None,
        }
    quotes = {
        x.group: (None if x.bid is None or x.ask is None else (x.bid, x.ask)) for x in row.groups
    }
    decision = entry_decision(g.target_price, quotes)
    excluded = any(r in ROW_REASONS for r in row.reasons)
    lv = decision.levels
    return {
        "group": BUY_GROUP,
        "contract": g.contract_id,
        "strike": g.strike,
        "target_price": g.target_price,
        "gate_failures": failed_groups(quotes),
        "candidate": not excluded and decision.action == "enter",
        "reason": "excluded" if excluded else decision.reason,
        "entry_price": decision.mid,
        "take_profit": None if lv is None else lv.take_profit,
        "stop": None if lv is None else lv.stop,
    }


def provider_error_row(
    ticker: str, market_cap: float | None, close: float | None, release: date, session: str
) -> ReportRow:
    """A name whose provider reads failed: the first five columns and ``Provider Error``
    (0028 SR17, the 0027 per-name degrade)."""
    return ReportRow(
        ticker,
        market_cap,
        close,
        release,
        session,
        None,
        tuple(_blank(g) for g in GROUPS),
        (PROVIDER_ERROR,),
    )


def projected_return(group: GroupResult) -> float | None:
    """``Target Call Price / Call Price - 1``: the call's change to the target date with the
    spot unchanged and only the IV ramping. A scenario, not a probability of profit (SR29)."""
    if group.price is None or group.target_price is None or group.price <= 0:
        return None
    return group.target_price / group.price - 1.0


def best_projected_return(row: ReportRow) -> float | None:
    """The highest projected return among the row's priced groups, or None."""
    found = [r for g in row.groups if (r := projected_return(g)) is not None]
    return max(found) if found else None


def rank_key(row: ReportRow) -> tuple[int, float, date, str]:
    """Ranked rows first, best projected return first; the rest by earnings date, ticker."""
    best = best_projected_return(row)
    if best is None:
        return (1, 0.0, row.release, row.ticker)
    return (0, -best, row.release, row.ticker)


def sort_rows(rows: Iterable[ReportRow]) -> list[ReportRow]:
    """The report's order (0028 SR29): by projected return, unranked rows last."""
    return sorted(rows, key=rank_key)


def excluded_by_reason(rows: Iterable[ReportRow]) -> dict[str, int]:
    """Rows per Exclude Reason, each reason counted once per row, in vocabulary order."""
    counts: dict[str, int] = {}
    for r in rows:
        for reason in r.reasons:
            counts[reason] = counts.get(reason, 0) + 1
    return {r: counts[r] for r in order_reasons(counts)}

"""``max-itm-call`` v1: the 0031 max in-the-money call, replayed (0031 design 10 and 11).

Per confirmed event with reaction session ``S`` (0028 ``reaction_session``):

* the **contract** is the Largest ITM call on the ``after_10bd`` expiry at the ``S-11`` report
  close (0028's timing: T-11 for a release before the open, T-10 after the close), and the
  **target** is 0028's Target Call Price for it from that close (the loader computes both from
  report-date data only);
* the **entry** is at the close of ``S - entry_offset`` (as-is 11: the report's own close, D13),
  at that close's mark;
* the **exits** are checked at 12:00 and 15:00 ET each session after the entry through the
  15:00 check on ``S-1`` (the time exit), with the levels of
  :mod:`sobres.core.options.max_itm` fixed at entry. A level seen at a check fills at that
  check's mark (design 10: the check happens during trading);
* a **mark** is the closing mid at a close, and at a 12:00 or 15:00 check the mid of the NBBO
  at or before it, else the last trade at or before it. Without intraday data every exit check
  is a session's close, and every trade says ``daily_close``.

Fills (A6): the mark plus $0.025 on entry and minus $0.025 on exit, plus 0018's $0.65 per
contract per side; levels compare marks, not fills. Sizing (D11): the fewest whole contracts
whose premium is at least $1,000, commissions on top. No sleeve, cap or cash limit applies.

Known answer (design 10): entry mark 4.00, take-profit seen at 5.50: fills 4.025 and 5.475,
``(5.475 - 4.025) * 100 - 2 * 0.65 = 143.70`` per contract; a stop at 2.80 gives
``(2.775 - 4.025) * 100 - 1.30 = -126.30``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from sobres.core.backtest_lab.params import Params, ParamSpec
from sobres.core.backtest_lab.trades import (
    COMMISSION,
    MULTIPLIER,
    EventOutcome,
    TradeRecord,
    combine,
    option_trade_pnl,
)
from sobres.core.options.max_itm import STOP_LOSS, TAKE_PROFIT_SHARE, decide, levels

NAME = "max-itm-call"
VERSION = 1
SCAN_OFFSET = 11
"""Sessions before the reaction session of the report close that fixes contract and target."""
HALF_SPREAD = 0.025
"""Half the gate's $0.05 maximum spread: the worst ask and bid the gate allows (A6)."""
MIN_PREMIUM_CENTS = 100_000
"""$1,000: the least premium a trade buys (D11)."""
INTRADAY_CHECKS: tuple[str, ...] = ("12:00", "15:00")
DAILY_CHECK = "close"

PriceBasis = Literal["intraday", "daily_close"]
CheckKey = tuple[date, str]
"""A check: its session and ``12:00``, ``15:00`` or, with daily closes, ``close``."""


@dataclass(frozen=True)
class Mark:
    price: float
    source: str
    """``nbbo`` (a mid), ``last_trade`` or ``daily_close``."""


@dataclass(frozen=True)
class MaxItmEvent:
    """Everything the replay may read for one event. ``sessions`` runs ``S-11`` to ``S-1``."""

    event_id: str
    ticker: str
    release: date
    season: str
    reaction: date
    sessions: tuple[date, ...]
    contract_id: str | None = None
    strike: float | None = None
    target: float | None = None
    marks: Mapping[CheckKey, Mark] = field(default_factory=dict)
    price_basis: PriceBasis = "intraday"
    exclusion: str | None = None
    sector: str | None = None

    def offset(self, k: int) -> date | None:
        """The session ``k`` sessions before the reaction session, if loaded."""
        i = len(self.sessions) - k
        return self.sessions[i] if 0 <= i < len(self.sessions) else None


PARAMS: tuple[ParamSpec, ...] = (
    ParamSpec(
        "take_profit_share",
        "float",
        TAKE_PROFIT_SHARE,
        "Share of the max projected profit (target minus entry) at which the call is sold.",
        low=0.50,
        high=1.00,
        step=0.05,
    ),
    ParamSpec(
        "stop_loss",
        "float",
        STOP_LOSS,
        "Loss on the entry price at which the call is sold.",
        low=0.20,
        high=0.50,
        step=0.05,
    ),
    ParamSpec(
        "entry_offset",
        "int",
        11,
        "Entry at a close, sessions before the reaction session; 11 is the report's own close "
        "(T-11 BO / T-10 AC). At most 11: the contract and target come from that close.",
        low=9,
        high=11,
        step=1,
    ),
    ParamSpec(
        "fill",
        "categorical",
        "half_spread",
        "Cost: the mark plus or minus half the gate's $0.05 spread (honest default), or the "
        "raw mark (a labelled sensitivity).",
        choices=("half_spread", "mid_raw"),
    ),
)


def mark_of(bid: float, ask: float, source: str) -> Mark:
    """A check's price (D10): the NBBO's mid, or a last trade's price (``bid == ask``)."""
    return Mark((bid + ask) / 2.0, source)


def contracts_for(fill: float) -> int:
    """The fewest whole contracts whose premium ``100 * n * fill`` is at least $1,000 (MX18).

    In cents, so binary floating point never adds a contract: ``n = ceil(100000 / c)`` with
    ``c = round(10000 * fill)`` the premium of one contract in cents.
    """
    cents = round(MULTIPLIER * 100 * fill)
    if cents <= 0:
        raise ValueError("a fill must be positive")
    return -(-MIN_PREMIUM_CENTS // cents)


def checks(event: MaxItmEvent, entry_day: date) -> list[CheckKey]:
    """The entry at ``entry_day``'s close, then every exit check through the time exit."""
    after = [d for d in event.sessions if d > entry_day]
    if event.price_basis == "daily_close":
        exits = [(d, DAILY_CHECK) for d in after]
    else:
        exits = [(d, t) for d in after for t in INTRADAY_CHECKS]
    return [(entry_day, DAILY_CHECK), *exits]


def leg_label(basis: PriceBasis) -> str:
    """Every trade names its price basis (0031 MX14)."""
    return f"ITM:{basis}"


def simulate(event: MaxItmEvent, params: Params) -> EventOutcome:
    """Replay one event under ``params``. Pure: same event and params, same outcome."""

    def outcome(
        status: str, reason: str | None, trades: Sequence[TradeRecord] = ()
    ) -> EventOutcome:
        if status == "excluded":
            return EventOutcome(
                event.event_id, event.ticker, event.release, event.season, None,
                "excluded", reason, tuple(trades), event.sector,
            )  # fmt: skip
        return combine(
            event.event_id, event.ticker, event.release, event.season, trades, event.sector
        )

    if event.exclusion is not None:
        return outcome("excluded", event.exclusion)
    if event.contract_id is None or event.target is None:
        return outcome("excluded", "no_target")
    entry_day = event.offset(int(params["entry_offset"]))
    if entry_day is None:
        return outcome("excluded", "window_outside_loaded_sessions")
    keys = checks(event, entry_day)
    entry = event.marks.get(keys[0])
    if entry is None:
        return outcome("excluded", "no_entry_price")
    lv = levels(
        event.target,
        entry.price,
        take_profit_share=float(params["take_profit_share"]),
        stop_loss=float(params["stop_loss"]),
    )
    if lv is None:
        return outcome("excluded", "no_projected_profit")
    half = HALF_SPREAD if params["fill"] == "half_spread" else 0.0
    fill_in = entry.price + half
    n = contracts_for(fill_in)
    scan = event.offset(SCAN_OFFSET) or event.sessions[0]

    def trade(**kw: object) -> TradeRecord:
        fields: dict[str, object] = {
            "event_id": event.event_id,
            "ticker": event.ticker,
            "release": event.release,
            "season": event.season,
            "leg": leg_label(event.price_basis),
            "instrument_id": event.contract_id,
            "cutoff": scan,
            "entry_date": entry_day,
            "exit_date": None,
            "entry_price": fill_in,
            "exit_price": None,
            "fees": COMMISSION * n,
            "net_pnl": None,
            "return_on_debit": None,
            "exit_rule": None,
            "status": "unresolved",
            "target_price": event.target,
            "debit": MULTIPLIER * n * fill_in + COMMISSION * n,
        }
        fields.update(kw)
        return TradeRecord(**fields)  # type: ignore[arg-type]

    skipped = 0
    exits = keys[1:]
    for i, key in enumerate(exits):
        final = i == len(exits) - 1
        mark = event.marks.get(key)
        if mark is None:
            if final:  # 0030's missing-exit loss bound applies to an unresolved trade
                return outcome("unresolved", None, [trade(reason="no_exit_price")])
            skipped += 1
            continue
        decision = decide(lv, mark.price, final_check=final)
        if decision.action == "hold":
            continue
        fill_out = max(0.0, mark.price - half)
        pnl, fees, debit = option_trade_pnl(fill_in, fill_out, n)
        reason = f"skipped {skipped} checks with no price" if skipped else None
        return outcome(
            "resolved",
            None,
            [
                trade(
                    exit_date=key[0],
                    exit_price=fill_out,
                    fees=fees,
                    net_pnl=pnl,
                    return_on_debit=pnl / debit,
                    exit_rule=decision.action,
                    status="resolved",
                    reason=reason,
                    debit=debit,
                )
            ],
        )
    return outcome("unresolved", None, [trade(reason="no_exit_check")])


def simulate_all(events: Sequence[MaxItmEvent], params: Params) -> list[EventOutcome]:
    return [simulate(e, params) for e in events]


# --- dollar results of sized trades (0031 MX19) --------------------------------------------


@dataclass(frozen=True)
class SizedTrade:
    event_id: str
    ticker: str
    entry_date: date
    exit_date: date
    contracts: int
    premium: float
    pnl: float

    @property
    def return_on_premium(self) -> float:
        return self.pnl / self.premium


@dataclass(frozen=True)
class SizedSummary:
    trades: tuple[SizedTrade, ...]
    total_premium: float
    total_pnl: float
    peak_open_trades: int
    peak_premium: float

    @property
    def premium_weighted_return(self) -> float | None:
        """Total dollar P&L over total premium: trades weigh by what they cost."""
        return None if not self.total_premium else self.total_pnl / self.total_premium


def sized_trades(outcomes: Sequence[EventOutcome]) -> SizedSummary:
    """Each resolved trade's contracts, premium and P&L, and their totals and peaks (MX19).

    A trade's contract count is ``fees / (2 * $0.65)``; its premium is ``100 * n * fill``,
    commissions excluded (A8). The peaks count trades open on the same session, entry and
    exit sessions included.
    """
    found: list[SizedTrade] = []
    for o in outcomes:
        for t in o.trades:
            if t.status != "resolved" or not t.leg.startswith("ITM:"):
                continue
            if t.entry_date is None or t.exit_date is None or t.entry_price is None:
                continue
            n = round(t.fees / (2 * COMMISSION))
            premium = MULTIPLIER * n * t.entry_price
            found.append(
                SizedTrade(
                    t.event_id, t.ticker, t.entry_date, t.exit_date, n, premium, t.net_pnl or 0.0
                )
            )
    days = sorted({d for t in found for d in (t.entry_date, t.exit_date)})
    peak_trades, peak_premium = 0, 0.0
    for day in days:
        live = [t for t in found if t.entry_date <= day <= t.exit_date]
        peak_trades = max(peak_trades, len(live))
        peak_premium = max(peak_premium, sum(t.premium for t in live))
    return SizedSummary(
        tuple(found),
        sum(t.premium for t in found),
        sum(t.pnl for t in found),
        peak_trades,
        peak_premium,
    )

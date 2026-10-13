"""``buy-and-hold``: an equity strategy on the same harness (0030 design 1, BH16).

Per event (a ticker and a start session), buy ``shares`` at the close of the session after
the cutoff and sell at the close ``hold_sessions`` later. No commission by default: the
harness proves it is not options-only, and the costs are a parameter.
Known answer: 10 shares at 100.00 sold at 110.00, no commission: pnl 100.00, return 0.10.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from sobres.core.backtest_lab.params import Params, ParamSpec
from sobres.core.backtest_lab.trades import EventOutcome, TradeRecord, combine
from sobres.core.backtest_lab.view import PointInTimeView

NAME = "buy-and-hold"
VERSION = 1


@dataclass(frozen=True)
class EquityEvent:
    event_id: str
    ticker: str
    season: str
    cutoff: date
    sessions: tuple[date, ...]  # cutoff first
    closes: Mapping[date, float]


PARAMS: tuple[ParamSpec, ...] = (
    ParamSpec("hold_sessions", "int", 20, "Sessions held after the entry fill.",
              low=1, high=250, step=1),
    ParamSpec("shares", "int", 10, "Shares bought.", low=1, high=10_000, step=1),
    ParamSpec("commission", "float", 0.0, "Dollars per side.", low=0.0, high=10.0, step=1.0),
)  # fmt: skip


def simulate(event: EquityEvent, params: Params) -> EventOutcome:
    hold, shares = int(params["hold_sessions"]), int(params["shares"])
    fee = float(params["commission"])
    view = PointInTimeView(event.cutoff, {"close": event.closes})
    after = [d for d in event.sessions if d > event.cutoff]

    def record(**kw: object) -> TradeRecord:
        fields: dict[str, object] = {
            "event_id": event.event_id, "ticker": event.ticker, "release": event.cutoff,
            "season": event.season, "leg": "shares", "instrument_id": event.ticker,
            "cutoff": event.cutoff, "entry_date": None, "exit_date": None,
            "entry_price": None, "exit_price": None, "fees": 0.0, "net_pnl": None,
            "return_on_debit": None, "exit_rule": None, "status": "unresolved",
        }  # fmt: skip
        fields.update(kw)
        return TradeRecord(**fields)  # type: ignore[arg-type]

    if len(after) <= hold:
        trade = record(reason="window_outside_loaded_sessions")
        return combine(event.event_id, event.ticker, event.cutoff, event.season, [trade])
    entry_day, exit_day = after[0], after[hold]
    entry = view.advance(entry_day).get("close", entry_day)
    exit_ = view.advance(exit_day).get("close", exit_day)
    if entry is None or exit_ is None:
        trade = record(reason="no_close")
    else:
        pnl = shares * (exit_ - entry) - 2 * fee
        debit = shares * entry + fee
        trade = record(
            status="resolved", entry_date=entry_day, exit_date=exit_day, entry_price=entry,
            exit_price=exit_, fees=2 * fee, net_pnl=pnl, return_on_debit=pnl / debit,
            exit_rule="scheduled", debit=debit,
        )  # fmt: skip
    return combine(event.event_id, event.ticker, event.cutoff, event.season, [trade])

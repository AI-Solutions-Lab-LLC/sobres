"""``bracket-call`` v1: the 0028 daily scan-report trade, replayed (0030 design 4).

Per confirmed event with reaction session ``S`` (0028 ``reaction_session``), sessions are
counted back from ``S``:

* the **report date** ``S-11`` is when the bracket (largest ITM, smallest OTM call on the
  first expiry 10 or more sessions after the release) is chosen, as the daily report does;
* the **entry fill** is the close of ``S - entry_offset`` (as-is 10, the session after the
  report date), never the report date itself (design 3: fills follow the cutoff);
* the **cutoff** of the entry decision is the session before the entry fill;
* the **scheduled exit** is the close of ``S - exit_offset`` (as-is 1, the 0028 target date).
  A take-profit or stop seen at a close fills at the next close (never the close that
  revealed it), and never later than the scheduled exit.

The 0028 Black-Scholes target price is computed at the report date for each leg:
target IV = the leg's IV at the report-date mid + median ramp / 100, valued at the target
date with the report-date close as spot, Act/252 (0028 design 4).

Every read goes through a :class:`PointInTimeView`, advanced one session at a time.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from sobres.core.backtest_lab.params import Params, ParamSpec
from sobres.core.backtest_lab.trades import EventOutcome, TradeRecord, combine, option_trade_pnl
from sobres.core.backtest_lab.view import PointInTimeView
from sobres.core.options.pricing import bs_call, implied_vol

NAME = "bracket-call"
VERSION = 1
REPORT_OFFSET = 11
"""Sessions before the reaction session at which the 0028 report (and the bracket) is made."""


@dataclass(frozen=True)
class Quote:
    bid: float
    ask: float
    iv: float | None = None
    quoted_at: datetime | None = None
    bid_size: int | None = None
    ask_size: int | None = None
    source: str = ""

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def valid(self) -> bool:
        return (
            math.isfinite(self.bid)
            and math.isfinite(self.ask)
            and self.bid > 0
            and self.ask >= self.bid
            and (self.bid_size is None or self.bid_size > 0)
            and (self.ask_size is None or self.ask_size > 0)
        )


@dataclass(frozen=True)
class Leg:
    group: str  # "ITM" | "OTM"
    contract_id: str
    strike: float
    quotes: Mapping[date, Quote]


@dataclass(frozen=True)
class BracketEvent:
    """Everything the strategy may read for one event, keyed by session.

    ``sessions`` runs from the report date ``S-11`` to ``S-1`` inclusive, oldest first.
    ``years`` maps each session to Act/252 time to expiry. ``exclusion`` names a data
    problem found while loading (no expiry, no history); such an event is never traded.
    """

    event_id: str
    ticker: str
    release: date
    season: str
    reaction: date
    sessions: tuple[date, ...]
    closes: Mapping[date, float]
    legs: tuple[Leg, ...] = ()
    expiry: date | None = None
    years: Mapping[date, float] = field(default_factory=dict)
    rate: float = 0.0
    median_ramp: float | None = None
    dividend_in_window: bool | None = False
    exclusion: str | None = None
    sector: str | None = None

    def offset(self, k: int) -> date | None:
        """The session ``k`` sessions before the reaction session, if loaded."""
        i = len(self.sessions) - k
        return self.sessions[i] if 0 <= i < len(self.sessions) else None


PARAMS: tuple[ParamSpec, ...] = (
    ParamSpec(
        "leg",
        "categorical",
        "bracket",
        "Calls bought: both bracket legs, or one.",
        choices=("bracket", "itm", "otm"),
    ),
    ParamSpec(
        "entry_offset",
        "int",
        10,
        "Entry fill, sessions before the reaction session.",
        low=6,
        high=10,
        step=1,
    ),
    ParamSpec(
        "exit_offset",
        "int",
        1,
        "Scheduled exit, sessions before the reaction session.",
        low=1,
        high=3,
        step=1,
    ),
    ParamSpec(
        "fill",
        "categorical",
        "ask_bid",
        "Cost assumption: ask in and bid out, mid, or mid plus or minus a quarter of the spread.",
        choices=("ask_bid", "mid", "mid_quarter_spread"),
    ),
    ParamSpec(
        "take_profit",
        "categorical",
        "none",
        "Close-evaluated early exit.",
        choices=("none", "bs_target", "+50%", "+100%"),
    ),
    ParamSpec(
        "stop_loss",
        "categorical",
        "none",
        "Close-evaluated stop on the exit mark.",
        choices=("none", "-30%", "-50%"),
    ),
    ParamSpec(
        "min_ramp_points",
        "categorical",
        "none",
        "Enter only when the median ramp of the "
        "last three events is at least this many IV points. none: no ramp gate, as the "
        "0028 report (it keeps negative ramps).",
        choices=("none", "0.0", "1.0", "2.0", "3.0", "4.0", "5.0"),
    ),
    ParamSpec(
        "max_rel_spread",
        "categorical",
        "none",
        "Skip a leg whose cutoff spread over mid is wider than this.",
        choices=("none", "0.10", "0.25"),
    ),
    ParamSpec(
        "dividend_policy",
        "categorical",
        "exclude",
        "exclude: skip names with an "
        "ex-dividend date before expiry (0028). include: trade them, no target price.",
        choices=("exclude", "include"),
    ),
    ParamSpec(
        "expiry_rule",
        "categorical",
        "after_10bd",
        "Expiry rule of the bracket (fixed in v1: other rules need other contracts loaded).",
        choices=("after_10bd",),
    ),
)


def _entry_price(q: Quote, fill: str) -> float:
    if fill == "mid":
        return q.mid
    if fill == "mid_quarter_spread":
        return q.mid + 0.25 * (q.ask - q.bid)
    return q.ask


def _exit_price(q: Quote, fill: str) -> float:
    if fill == "mid":
        return q.mid
    if fill == "mid_quarter_spread":
        return q.mid - 0.25 * (q.ask - q.bid)
    return q.bid


def target_price(event: BracketEvent, leg: Leg) -> float | None:
    """0028's Black-Scholes target for ``leg``, from report-date information only."""
    report = event.offset(REPORT_OFFSET)
    target = event.offset(1)
    if report is None or target is None or event.median_ramp is None:
        return None
    if event.dividend_in_window is not False:
        return None
    q = leg.quotes.get(report)
    spot = event.closes.get(report)
    years_now, years_target = event.years.get(report), event.years.get(target)
    if q is None or not q.valid or spot is None or years_now is None or years_target is None:
        return None
    iv = implied_vol(q.mid, spot, leg.strike, years_now, event.rate).value
    if iv is None:
        return None
    target_iv = iv + event.median_ramp / 100.0
    if target_iv <= 0:
        return None
    return bs_call(spot, leg.strike, years_target, event.rate, target_iv).value


def _trade(event: BracketEvent, leg: Leg, p: Params, target: float | None) -> TradeRecord:
    entry_k, exit_k = int(p["entry_offset"]), int(p["exit_offset"])
    entry_day, exit_day = event.offset(entry_k), event.offset(exit_k)
    cutoff = event.offset(entry_k + 1)

    def base(**kw: object) -> TradeRecord:
        fields: dict[str, object] = {
            "event_id": event.event_id,
            "ticker": event.ticker,
            "release": event.release,
            "season": event.season,
            "leg": leg.group,
            "instrument_id": leg.contract_id,
            "cutoff": cutoff or event.sessions[0],
            "entry_date": None,
            "exit_date": None,
            "entry_price": None,
            "exit_price": None,
            "fees": 0.0,
            "net_pnl": None,
            "return_on_debit": None,
            "exit_rule": None,
            "status": "excluded",
            "target_price": target,
        }
        fields.update(kw)
        return TradeRecord(**fields)  # type: ignore[arg-type]

    if entry_day is None or exit_day is None or cutoff is None or exit_k >= entry_k:
        return base(reason="window_outside_loaded_sessions")
    series = {"quote": leg.quotes}
    view = PointInTimeView(cutoff, series)
    gate = view.get("quote", cutoff)
    if p["max_rel_spread"] != "none":
        if gate is None or not gate.valid:
            return base(reason="no_cutoff_quote")
        if (gate.ask - gate.bid) / gate.mid > float(p["max_rel_spread"]):
            return base(reason="spread_wide")
    view = view.advance(entry_day)
    q_in = view.get("quote", entry_day)
    if q_in is None or not q_in.valid:
        return base(reason="no_entry_quote")
    fill = str(p["fill"])
    entry = _entry_price(q_in, fill)
    stop = {"none": None, "-30%": 0.70, "-50%": 0.50}[str(p["stop_loss"])]
    take = str(p["take_profit"])
    level: float | None = {"none": None, "+50%": 1.5 * entry, "+100%": 2.0 * entry}.get(take)
    if take == "bs_target":
        level = target
    days = [d for d in event.sessions if entry_day < d <= exit_day]
    pending: str | None = None  # a trigger seen at a close fills at a later close (design 3)
    for day in days:
        view = view.advance(day)
        q = view.get("quote", day)
        if q is None or not q.valid:
            if day == exit_day or pending is not None:
                return base(
                    status="unresolved",
                    reason="no_exit_quote",
                    entry_date=entry_day,
                    entry_price=entry,
                    debit=100 * entry + 0.65,
                    fees=0.65,
                )
            continue
        mark = _exit_price(q, fill)
        rule = pending or ("scheduled" if day == exit_day else None)
        if rule is not None:
            pnl, fees, debit = option_trade_pnl(entry, mark)
            return base(
                status="resolved",
                entry_date=entry_day,
                exit_date=day,
                entry_price=entry,
                exit_price=mark,
                fees=fees,
                net_pnl=pnl,
                return_on_debit=pnl / debit,
                exit_rule=rule,
                debit=debit,
            )
        if level is not None and mark >= level:
            pending = "take_profit"
        elif stop is not None and mark <= stop * entry:
            pending = "stop"
    return base(
        status="unresolved",
        reason="no_exit_quote",
        entry_date=entry_day,
        entry_price=entry,
        debit=100 * entry + 0.65,
        fees=0.65,
    )


def simulate(event: BracketEvent, params: Params) -> EventOutcome:
    """Replay one event under ``params``. Pure: same event and params, same outcome."""

    def excluded(reason: str) -> EventOutcome:
        return EventOutcome(
            event.event_id,
            event.ticker,
            event.release,
            event.season,
            None,
            "excluded",
            reason,
            (),
            event.sector,
        )

    if event.exclusion is not None:
        return excluded(event.exclusion)
    if params["dividend_policy"] == "exclude":
        if event.dividend_in_window is None:
            return excluded("dividend_data_unavailable")
        if event.dividend_in_window:
            return excluded("dividend")
    if event.median_ramp is None:
        return excluded("insufficient_history")
    gate = params["min_ramp_points"]
    if gate != "none" and event.median_ramp < float(gate):
        return excluded("ramp_below_minimum")
    wanted = {"bracket": ("ITM", "OTM"), "itm": ("ITM",), "otm": ("OTM",)}[str(params["leg"])]
    legs = [leg for leg in event.legs if leg.group in wanted]
    if len(legs) != len(wanted):
        return excluded("no_strike")
    if params["dividend_policy"] == "include" and params["take_profit"] == "bs_target":
        return excluded("invalid_dividend_target_combination")
    trades = [_trade(event, leg, params, target_price(event, leg)) for leg in legs]
    # Both legs must be fillable before any debit is paid. Never turn a bracket into
    # an accidental one-leg trade when its partner lacks an entry quote.
    if len(trades) > 1 and any(t.entry_date is None for t in trades):
        return excluded("atomic_entry_unavailable")
    return combine(event.event_id, event.ticker, event.release, event.season, trades, event.sector)


def simulate_all(events: Sequence[BracketEvent], params: Params) -> list[EventOutcome]:
    return [simulate(e, params) for e in events]

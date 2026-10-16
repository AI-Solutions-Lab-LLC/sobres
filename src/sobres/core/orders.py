"""Order rules for US stocks, ETFs and single-leg listed options (0032).

Pure: an ``OrderSpec`` in, a list of problems out. The parameter models of
``trade order`` and ``trade replace`` call these from their model validators, so
an order the venue would refuse is refused before any request leaves.

The rules are the published ones for the one supported broker's Trading API,
checked 2026-10-16:

- Orders: https://docs.alpaca.markets/docs/orders-at-alpaca (time-in-force table,
  extended hours, bracket, OCO, OTO, trailing stop)
- Create an order: https://docs.alpaca.markets/reference/postorder (types and
  classes per asset class, ``notional``, ``extended_hours``, ``trail_*``)
- Options: https://docs.alpaca.markets/docs/options-trading (whole contracts, no
  notional, ``day`` or ``gtc``, no extended hours, market/limit/stop/stop_limit)
- Fractional: https://docs.alpaca.markets/docs/fractional-trading (``day`` only)
- Replace: https://docs.alpaca.markets/reference/patchorderbyorderid-1
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

ORDER_TYPES: tuple[str, ...] = ("market", "limit", "stop", "stop_limit", "trailing_stop")
ORDER_CLASSES: tuple[str, ...] = ("simple", "bracket", "oco", "oto")
TIME_IN_FORCE: tuple[str, ...] = ("day", "gtc", "opg", "cls", "ioc", "fok")
OPTION_ORDER_TYPES: tuple[str, ...] = ("market", "limit", "stop", "stop_limit")
OPTION_TIME_IN_FORCE: tuple[str, ...] = ("day", "gtc")
AUCTION_OR_IMMEDIATE: tuple[str, ...] = ("opg", "cls", "ioc", "fok")
"""Market and limit orders only (the time-in-force table)."""
OPTION_MULTIPLIER = 100
"""Shares per standard US equity option contract."""

# OCC option symbol: root (1-6), YYMMDD, C/P, strike x 1000 in 8 digits.
_OCC = re.compile(r"^[A-Z]{1,6}\d{6}[CP]\d{8}$")


def is_option_symbol(symbol: str) -> bool:
    """True for an OCC contract symbol such as ``DXCM261120C00090000``."""
    return bool(_OCC.match(symbol.strip().upper()))


@dataclass(frozen=True)
class OrderSpec:
    symbol: str
    side: str
    type: str = "limit"
    time_in_force: str = "day"
    qty: float | None = None
    notional: float | None = None
    limit_price: float | None = None
    stop_price: float | None = None
    trail_price: float | None = None
    trail_percent: float | None = None
    extended_hours: bool = False
    order_class: str = "simple"
    take_profit: float | None = None
    """``take_profit.limit_price``."""
    stop_loss: float | None = None
    """``stop_loss.stop_price``."""
    stop_loss_limit: float | None = None
    """``stop_loss.limit_price``: makes the stop-loss leg a stop-limit order."""

    @property
    def is_option(self) -> bool:
        return is_option_symbol(self.symbol)

    @property
    def fractional(self) -> bool:
        return self.qty is not None and not float(self.qty).is_integer()


def order_problems(s: OrderSpec) -> list[str]:
    """Every rule the order breaks, in a fixed order; empty when it may be submitted."""
    out: list[str] = []
    if s.type not in ORDER_TYPES:
        out.append(f"type must be one of {', '.join(ORDER_TYPES)}")
    if s.order_class not in ORDER_CLASSES:
        out.append(f"order class must be one of {', '.join(ORDER_CLASSES)}")
    if s.time_in_force not in TIME_IN_FORCE:
        out.append(f"time in force must be one of {', '.join(TIME_IN_FORCE)}")
    if out:
        return out

    # Size: exactly one of qty and notional.
    if (s.qty is None) == (s.notional is None):
        out.append("give exactly one of --qty or --notional")

    # Prices each type needs, and no price it does not use.
    needs_limit = s.type in ("limit", "stop_limit") and s.order_class != "oco"
    needs_stop = s.type in ("stop", "stop_limit")
    if needs_limit and s.limit_price is None:
        out.append(f"a {s.type} order needs --limit-price")
    if not needs_limit and s.limit_price is not None:
        out.append(
            "an OCO order carries its prices in --take-profit and --stop-loss, not --limit-price"
            if s.order_class == "oco"
            else f"--limit-price does not apply to a {s.type} order"
        )
    if needs_stop and s.stop_price is None:
        out.append(f"a {s.type} order needs --stop-price")
    if not needs_stop and s.stop_price is not None:
        out.append(f"--stop-price does not apply to a {s.type} order")
    trails = [x for x in (s.trail_price, s.trail_percent) if x is not None]
    if s.type == "trailing_stop" and len(trails) != 1:
        out.append("a trailing_stop order needs exactly one of --trail-price or --trail-percent")
    elif s.type != "trailing_stop" and trails:
        out.append(f"--trail-price / --trail-percent do not apply to a {s.type} order")

    # Time in force by type.
    if s.time_in_force in AUCTION_OR_IMMEDIATE and s.type not in ("market", "limit"):
        out.append(f"time in force {s.time_in_force} takes market or limit orders only")
    if s.type == "trailing_stop" and s.time_in_force not in ("day", "gtc"):
        out.append("a trailing_stop order takes time in force day or gtc")

    # Extended hours: limit, day or gtc, a single order.
    if s.extended_hours:
        if s.type != "limit":
            out.append("--extended-hours needs a limit order")
        if s.time_in_force not in ("day", "gtc"):
            out.append("--extended-hours needs time in force day or gtc")
        if s.order_class != "simple":
            out.append(f"--extended-hours does not apply to a {s.order_class} order")

    # Notional and fractional quantities.
    if s.notional is not None:
        if s.type != "market" or s.time_in_force != "day":
            out.append("--notional takes a market order with time in force day")
        if s.order_class != "simple":
            out.append("--notional takes a simple order")
    if s.fractional and not s.is_option:
        if s.time_in_force != "day":
            out.append("a fractional --qty takes time in force day")
        if s.type == "trailing_stop":
            out.append("a fractional --qty does not apply to a trailing_stop order")
        if s.order_class != "simple":
            out.append("a fractional --qty takes a simple order")

    # Options: single-leg, whole contracts.
    if s.is_option:
        if s.type not in OPTION_ORDER_TYPES:
            out.append(f"options take {', '.join(OPTION_ORDER_TYPES)} orders, not {s.type}")
        if s.time_in_force not in OPTION_TIME_IN_FORCE:
            out.append("options take time in force day or gtc")
        if s.extended_hours:
            out.append("options do not trade in extended hours")
        if s.notional is not None:
            out.append("options take --qty in whole contracts, not --notional")
        if s.fractional:
            out.append("options take whole contracts")
        if s.order_class != "simple":
            out.append("a single-leg option order is a simple order")

    out.extend(_class_problems(s))
    return out


def _class_problems(s: OrderSpec) -> list[str]:
    out: list[str] = []
    legs = s.take_profit is not None or s.stop_loss is not None or s.stop_loss_limit is not None
    if s.stop_loss_limit is not None and s.stop_loss is None:
        out.append("--stop-loss-limit needs --stop-loss")
    if s.order_class == "simple":
        if legs:
            out.append("--take-profit / --stop-loss need --order-class bracket, oco or oto")
        return out
    if s.type == "trailing_stop":
        out.append(f"a trailing_stop order is a simple order, not {s.order_class}")
    if s.order_class in ("bracket", "oco") and (s.take_profit is None or s.stop_loss is None):
        out.append(f"a {s.order_class} order needs --take-profit and --stop-loss")
    if s.order_class == "oto" and (s.take_profit is None) == (s.stop_loss is None):
        out.append("an oto order needs exactly one of --take-profit or --stop-loss")
    if s.order_class == "oco" and s.type != "limit":
        out.append("an oco order is type limit")
    if s.order_class in ("bracket", "oco", "oto") and s.time_in_force not in ("day", "gtc"):
        out.append(f"a {s.order_class} order takes time in force day or gtc")
    if s.take_profit is not None and s.stop_loss is not None:
        # The exits protect a long position when a bracket buys, or when an OCO (which is
        # itself the exit) sells: then the take-profit sits above the stop-loss.
        long = (s.side == "buy") != (s.order_class == "oco")
        if long and not s.take_profit > s.stop_loss:
            out.append(f"for a {s.side} {s.order_class}, --take-profit must be above --stop-loss")
        if not long and not s.take_profit < s.stop_loss:
            out.append(f"for a {s.side} {s.order_class}, --take-profit must be below --stop-loss")
    return out


def replace_problems(
    *,
    qty: float | None,
    limit_price: float | None,
    stop_price: float | None,
    trail: float | None,
    time_in_force: str | None,
) -> list[str]:
    """Rules for a replace request: something must change, and to a known value."""
    out: list[str] = []
    if all(v is None for v in (qty, limit_price, stop_price, trail, time_in_force)):
        out.append(
            "give at least one of --qty, --limit-price, --stop-price, --trail, --time-in-force"
        )
    if time_in_force is not None and time_in_force not in TIME_IN_FORCE:
        out.append(f"time in force must be one of {', '.join(TIME_IN_FORCE)}")
    return out


def offset_limit_price(price: float, side: str, offset_bps: float) -> float:
    """A limit ``offset_bps`` basis points through ``price``: above it to buy, below to sell.

    Rounded away from the market to the minimum price increment, one cent at or above
    $1.00 and $0.0001 below it (SEC Rule 612, 17 CFR 242.612), so the limit is never
    less marketable than asked.
    """
    tick = 0.01 if price >= 1.0 else 0.0001
    if side == "buy":
        raw = price * (1 + offset_bps / 10_000)
        steps = math.ceil(round(raw / tick, 6))
    else:
        raw = price * (1 - offset_bps / 10_000)
        steps = math.floor(round(raw / tick, 6))
    return round(steps * tick, 4)

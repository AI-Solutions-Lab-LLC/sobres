"""Order rules and the limit offset, against the broker's published rules (0032).

Scenarios: OT17 Limit offset rounds away from the market.
"""

from __future__ import annotations

import pytest

from sobres.core.orders import (
    OrderSpec,
    is_option_symbol,
    offset_limit_price,
    order_problems,
    replace_problems,
)

OPT = "DXCM261120C00090000"


def test_ot17_limit_offset_rounds_away_from_the_market() -> None:
    """Scenario: OT17 Limit offset rounds away from the market."""
    # Hand-computed: 100 x 1.001 = 100.1; 50 x 0.999 = 49.95; 0.5 x 1.001 = 0.5005 (sub-dollar
    # tick 0.0001); 12.34 x 1.001 = 12.35234, rounded up to the cent = 12.36.
    assert offset_limit_price(100.0, "buy", 10) == 100.10
    assert offset_limit_price(50.0, "sell", 10) == 49.95
    assert offset_limit_price(0.5, "buy", 10) == 0.5005
    assert offset_limit_price(12.34, "buy", 10) == 12.36
    assert offset_limit_price(12.34, "sell", 10) == 12.32  # 12.32766 rounded down
    assert offset_limit_price(100.0, "buy", 0) == 100.0
    assert offset_limit_price(3.4, "sell", 0) == 3.4


def test_occ_symbols() -> None:
    assert is_option_symbol(OPT) and is_option_symbol("spy261218p00500000")
    assert not is_option_symbol("AAPL") and not is_option_symbol("BRK.B")


def _ok(**kw: object) -> None:
    spec = OrderSpec(**{"symbol": "AAPL", "side": "buy", "qty": 1.0, **kw})  # type: ignore[arg-type]
    assert order_problems(spec) == [], spec


def _bad(fragment: str, **kw: object) -> None:
    spec = OrderSpec(**{"symbol": "AAPL", "side": "buy", "qty": 1.0, **kw})  # type: ignore[arg-type]
    problems = order_problems(spec)
    assert any(fragment in p for p in problems), (fragment, problems)


def test_every_documented_valid_combination_passes() -> None:
    _ok(type="market")
    _ok(type="limit", limit_price=99.0)
    _ok(type="stop", stop_price=95.0, time_in_force="gtc")
    _ok(type="stop_limit", stop_price=95.0, limit_price=94.0)
    _ok(type="trailing_stop", trail_percent=5.0, time_in_force="gtc")
    _ok(type="trailing_stop", trail_price=2.0)
    for tif in ("opg", "cls", "ioc", "fok"):
        _ok(type="limit", limit_price=99.0, time_in_force=tif)
        _ok(type="market", time_in_force=tif)
    _ok(type="limit", limit_price=99.0, extended_hours=True, time_in_force="gtc")
    _ok(type="market", qty=None, notional=250.0)
    _ok(type="limit", limit_price=99.0, qty=0.5)
    _ok(type="limit", limit_price=100.0, order_class="bracket", take_profit=110.0, stop_loss=95.0)
    _ok(
        type="market",
        order_class="bracket",
        take_profit=110.0,
        stop_loss=95.0,
        stop_loss_limit=94.0,
        time_in_force="gtc",
    )
    _ok(side="sell", type="limit", order_class="oco", take_profit=110.0, stop_loss=95.0)
    _ok(type="limit", limit_price=100.0, order_class="oto", stop_loss=95.0)
    _ok(symbol=OPT, type="limit", limit_price=3.4)
    _ok(symbol=OPT, type="stop_limit", stop_price=3.0, limit_price=2.9, time_in_force="gtc")


def test_every_documented_invalid_combination_is_named() -> None:
    _bad(
        "must be below --stop-loss",
        type="limit",
        order_class="oco",
        take_profit=110.0,
        stop_loss=95.0,
    )
    _bad("exactly one of --qty or --notional", qty=None)
    _bad("exactly one of --qty or --notional", type="market", notional=10.0)
    _bad("needs --limit-price", type="limit")
    _bad("needs --stop-price", type="stop")
    _bad("does not apply to a market", type="market", limit_price=1.0)
    _bad("exactly one of --trail-price or --trail-percent", type="trailing_stop")
    _bad(
        "exactly one of --trail-price",
        type="trailing_stop",
        trail_price=1.0,
        trail_percent=1.0,
    )
    _bad("takes market or limit orders only", type="stop", stop_price=1.0, time_in_force="ioc")
    _bad("day or gtc", type="trailing_stop", trail_price=1.0, time_in_force="opg")
    _bad("--extended-hours needs a limit order", type="market", extended_hours=True)
    _bad("day or gtc", type="limit", limit_price=1.0, extended_hours=True, time_in_force="ioc")
    _bad("--notional takes a market order", type="limit", limit_price=1.0, qty=None, notional=5.0)
    _bad("fractional --qty takes time in force day", type="market", qty=0.5, time_in_force="gtc")
    _bad(
        "above --stop-loss",
        type="limit",
        limit_price=1.0,
        order_class="bracket",
        take_profit=90.0,
        stop_loss=95.0,
    )
    _bad(
        "below --stop-loss",
        side="sell",
        type="limit",
        limit_price=1.0,
        order_class="bracket",
        take_profit=110.0,
        stop_loss=95.0,
    )
    _bad(
        "needs --take-profit and --stop-loss",
        type="market",
        order_class="bracket",
        take_profit=110.0,
    )
    _bad(
        "an oco order is type limit",
        type="market",
        order_class="oco",
        take_profit=110.0,
        stop_loss=95.0,
    )
    _bad("exactly one of --take-profit or --stop-loss", type="market", order_class="oto")
    _bad("need --order-class", type="market", take_profit=110.0)
    _bad(
        "--stop-loss-limit needs --stop-loss",
        type="market",
        order_class="oto",
        take_profit=110.0,
        stop_loss_limit=90.0,
    )
    _bad(
        "is a simple order", type="trailing_stop", trail_price=1.0, order_class="oto", stop_loss=1.0
    )
    for kw, fragment in (
        ({"type": "trailing_stop", "trail_price": 1.0}, "options take market"),
        ({"type": "market", "qty": None, "notional": 100.0}, "not --notional"),
        ({"type": "limit", "limit_price": 1.0, "extended_hours": True}, "extended hours"),
        ({"type": "limit", "limit_price": 1.0, "qty": 1.5}, "whole contracts"),
        ({"type": "limit", "limit_price": 1.0, "time_in_force": "ioc"}, "day or gtc"),
        (
            {
                "type": "limit",
                "limit_price": 1.0,
                "order_class": "bracket",
                "take_profit": 5.0,
                "stop_loss": 0.5,
            },
            "single-leg option order is a simple order",
        ),
    ):
        _bad(fragment, symbol=OPT, **kw)


def test_replace_needs_a_change() -> None:
    none = {"qty": None, "limit_price": None, "stop_price": None, "trail": None}
    assert replace_problems(**none, time_in_force=None)
    assert replace_problems(**none, time_in_force="gtc") == []
    assert replace_problems(**{**none, "limit_price": 3.6}, time_in_force=None) == []


@pytest.mark.parametrize("bad", ["weird", "GTC"])
def test_unknown_time_in_force_is_refused(bad: str) -> None:
    assert order_problems(OrderSpec("AAPL", "buy", "market", bad, qty=1.0))

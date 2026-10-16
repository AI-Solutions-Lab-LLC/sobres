"""``trade order`` / ``open-orders`` / ``replace`` / ``cancel`` and limit rebalances (0032).

End to end against the synthetic paper account, offline. A test moves a price by writing
``marks`` into the simulator's persisted state, the way a market would move it.

Scenarios: OT1 Limit option buy rests, then fills on replace; OT2 Market only when named;
OT3 Stop and stop-limit orders trigger on the mark; OT4 Trailing stop takes exactly one
trail; OT5 Bracket buy with take-profit and stop-loss; OT6 OCO and OTO rules; OT7 Notional
and fractional stock orders; OT8 Extended hours take a limit order; OT9 Option restrictions
hold before any request; OT10 Time in force by order type; OT11 Cross-field rules fail
validation; OT12 Declined confirmation submits nothing; OT13 Live and HTTP are gated; OT14
Open orders include orders placed elsewhere; OT15 Replace needs a change and an open order;
OT16 Cancel an open order; OT18 Rebalance with limit orders; OT19 Close with a limit price.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from sobres.data.brokers.fake import FakeBroker

OPT = "DXCM261120C00090000"
STATE = "fixture.alpaca.state"
SAVE = ["portfolio", "save", "core", "--tickers", "AAPL", "MSFT", "--weights", "0.6", "0.4"]


def _json(result: Any) -> dict[str, Any]:
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)


def _order(cli: Callable[..., Any], *args: str) -> Any:
    return cli("trade", "order", *args, "--yes", "--format", "json")


def _rows(cli: Callable[..., Any], *args: str) -> list[dict[str, Any]]:
    return _json(cli("trade", *args, "--format", "json"))["rows"]


def _mark(make_context: Callable[..., Any], **marks: float) -> None:
    ctx = make_context()
    state = ctx.storage.kv.get(STATE)
    state["marks"] = {**(state.get("marks") or {}), **marks}
    ctx.storage.kv.set(STATE, state)


def _cash(cli: Callable[..., Any]) -> float:
    return float(_json(cli("trade", "positions", "--format", "json"))["cash"])


def _posts(make_context: Callable[..., Any]) -> int:
    state = make_context().storage.kv.get(STATE) or {"orders": []}
    return len(state["orders"])


def test_ot1_limit_option_buy_rests_then_fills_on_replace(cli: Callable[..., Any]) -> None:
    """Scenario: OT1 Limit option buy rests, then fills on replace."""
    cash0 = _cash(cli)
    done = _json(
        _order(cli, OPT, "--side", "buy", "--qty", "1", "--type", "limit", "--limit-price", "3.40")
    )
    assert done["submitted"] == 1 and done["environment"] == "paper"
    row = done["rows"][0]
    assert row["symbol"] == OPT and row["status"] == "new" and row["filled_quantity"] == 0.0
    oid = row["order_id"]
    recorded = _rows(cli, "orders", "--open")
    assert [(o["order_id"], o["status"]) for o in recorded] == [(oid, "new")]
    listed = _rows(cli, "open-orders")
    assert [(o["order_id"], o["type"], o["limit_price"], o["origin"]) for o in listed] == [
        (oid, "limit", 3.4, "sobres")
    ]
    assert _cash(cli) == cash0
    replaced = _json(
        cli("trade", "replace", oid, "--limit-price", "3.60", "--yes", "--format", "json")
    )
    old, new = replaced["rows"]
    assert old["order_id"] == oid and old["status"] == "cancelled"
    assert new["order_id"] != oid and new["status"] == "filled"
    assert new["filled_avg_price"] == 3.5 and new["filled_quantity"] == 1.0
    assert _cash(cli) == pytest.approx(cash0 - 350.0)
    assert _rows(cli, "open-orders") == []
    status = _json(cli("trade", "status", "--format", "json"))
    assert status["still_unresolved"] == 0


def test_ot2_market_only_when_named(cli: Callable[..., Any], make_context: Any) -> None:
    """Scenario: OT2 Market only when named."""
    bare = cli("trade", "order", "AAPL", "--side", "buy", "--qty", "1", "--yes")
    assert bare.exit_code == 2 and "--limit-price" in bare.stderr
    assert _posts(make_context) == 0
    done = _json(_order(cli, "AAPL", "--side", "buy", "--qty", "1", "--type", "market"))
    assert done["rows"][0]["status"] == "filled" and done["rows"][0]["filled_avg_price"] == 100.0


def test_ot3_stop_and_stop_limit_trigger_on_the_mark(
    cli: Callable[..., Any], make_context: Any
) -> None:
    """Scenario: OT3 Stop and stop-limit orders trigger on the mark."""
    _json(_order(cli, "AAPL", "--side", "buy", "--qty", "10", "--type", "market"))
    stop = _json(
        _order(cli, "AAPL", "--side", "sell", "--qty", "3", "--type", "stop", "--stop-price", "95")
    )["rows"][0]
    stop_limit = _json(
        _order(
            cli,
            "AAPL",
            "--side",
            "sell",
            "--qty",
            "3",
            "--type",
            "stop_limit",
            "--stop-price",
            "95",
            "--limit-price",
            "94",
        )
    )["rows"][0]
    assert stop["status"] == stop_limit["status"] == "new"
    _mark(make_context, AAPL=94.5)
    status = {r["order_id"]: r for r in _rows(cli, "status")}
    assert status[stop["order_id"]]["status"] == "filled"
    assert status[stop_limit["order_id"]]["status"] == "filled"
    assert status[stop["order_id"]]["filled_avg_price"] == 94.5
    # Past the stop-limit's limit: a stop still fills, the stop-limit rests.
    _mark(make_context, AAPL=93.0)
    stop_args = ["AAPL", "--side", "sell", "--qty", "1", "--type", "stop", "--stop-price", "95"]
    stop2 = _json(_order(cli, *stop_args))["rows"][0]
    sl2 = _json(
        _order(
            cli,
            *stop_args[:-4],
            "--type",
            "stop_limit",
            "--stop-price",
            "95",
            "--limit-price",
            "94",
        )
    )["rows"][0]
    assert stop2["status"] == "filled" and stop2["filled_avg_price"] == 93.0
    assert sl2["status"] == "new"
    status = {r["order_id"]: r for r in _rows(cli, "status")}
    assert status[sl2["order_id"]]["status"] == "new"


def test_ot4_trailing_stop_takes_exactly_one_trail(
    cli: Callable[..., Any], make_context: Any
) -> None:
    """Scenario: OT4 Trailing stop takes exactly one trail."""
    base = ["AAPL", "--side", "sell", "--qty", "1", "--type", "trailing_stop"]
    both = cli("trade", "order", *base, "--trail-price", "2", "--trail-percent", "5", "--yes")
    neither = cli("trade", "order", *base, "--yes")
    assert both.exit_code == neither.exit_code == 2 and "--trail-percent" in both.stderr
    assert _posts(make_context) == 0
    _json(_order(cli, "AAPL", "--side", "buy", "--qty", "1", "--type", "market"))
    done = _json(_order(cli, *base, "--trail-percent", "5", "--time-in-force", "gtc"))
    assert done["rows"][0]["status"] == "new"
    listed = _rows(cli, "open-orders")
    assert [(o["type"], o["time_in_force"]) for o in listed] == [("trailing_stop", "gtc")]


def test_ot5_bracket_buy_with_take_profit_and_stop_loss(
    cli: Callable[..., Any], make_context: Any
) -> None:
    """Scenario: OT5 Bracket buy with take-profit and stop-loss."""
    bracket = ["--order-class", "bracket", "--take-profit", "110", "--stop-loss", "95"]
    entry = _json(
        _order(cli, "AAPL", "--side", "buy", "--qty", "5", "--limit-price", "100", *bracket)
    )["rows"][0]
    assert entry["status"] == "filled" and entry["filled_avg_price"] == 100.0
    exits = _rows(cli, "open-orders")
    assert sorted((o["side"], o["type"], o["status"], o["origin"]) for o in exits) == [
        ("sell", "limit", "new", "external"),
        ("sell", "stop", "new", "external"),
    ]
    _mark(make_context, AAPL=111.0)
    assert _rows(cli, "open-orders") == []
    state = make_context().storage.kv.get(STATE)
    legs = {o["type"]: o["status"] for o in state["orders"] if o.get("leg")}
    assert legs == {"limit": "filled", "stop": "canceled"}
    position = _rows(cli, "positions")
    assert position == [] or position[0]["quantity"] == 0.0
    wrong = cli(
        "trade",
        "order",
        "AAPL",
        "--side",
        "buy",
        "--qty",
        "1",
        "--limit-price",
        "100",
        "--order-class",
        "bracket",
        "--take-profit",
        "90",
        "--stop-loss",
        "95",
        "--yes",
    )
    assert wrong.exit_code == 2 and "above --stop-loss" in wrong.stderr


def test_ot6_oco_and_oto_rules(cli: Callable[..., Any], make_context: Any) -> None:
    """Scenario: OT6 OCO and OTO rules."""
    legs = ["--take-profit", "110", "--stop-loss", "95"]
    for bad in (
        ["--type", "market", "--order-class", "oco", *legs],
        ["--order-class", "oco", "--take-profit", "110"],
        ["--limit-price", "100", "--order-class", "oto", *legs],
        ["--limit-price", "100", "--order-class", "oto"],
    ):
        out = cli("trade", "order", "AAPL", "--side", "sell", "--qty", "1", *bad, "--yes")
        assert out.exit_code == 2, bad
    assert _posts(make_context) == 0
    _json(_order(cli, "AAPL", "--side", "buy", "--qty", "4", "--type", "market"))
    oco = _json(_order(cli, "AAPL", "--side", "sell", "--qty", "4", "--order-class", "oco", *legs))
    assert oco["rows"][0]["status"] == "new"
    oto = _json(
        _order(
            cli,
            "MSFT",
            "--side",
            "buy",
            "--qty",
            "2",
            "--limit-price",
            "49",
            "--order-class",
            "oto",
            "--stop-loss",
            "45",
        )
    )
    assert oto["rows"][0]["status"] == "new"
    # The OTO's stop-loss is held until its entry fills (the broker lists it as accepted).
    working = {(o["symbol"], o["type"], o["status"]) for o in _rows(cli, "open-orders")}
    assert working == {
        ("AAPL", "limit", "new"),
        ("AAPL", "stop", "new"),
        ("MSFT", "limit", "new"),
        ("MSFT", "stop", "accepted"),
    }


def test_ot7_notional_and_fractional_stock_orders(
    cli: Callable[..., Any], make_context: Any
) -> None:
    """Scenario: OT7 Notional and fractional stock orders."""
    done = _json(_order(cli, "AAPL", "--side", "buy", "--notional", "250", "--type", "market"))
    row = done["rows"][0]
    assert row["status"] == "filled" and row["filled_quantity"] == 2.5 and row["quantity"] == 2.5
    assert _rows(cli, "orders")[0]["quantity"] == 2.5
    limit = cli(
        "trade", "order", "AAPL", "--side", "buy", "--notional", "250", "--limit-price", "99"
    )
    gtc = cli(
        "trade",
        "order",
        "AAPL",
        "--side",
        "buy",
        "--qty",
        "0.5",
        "--limit-price",
        "99",
        "--time-in-force",
        "gtc",
    )
    assert limit.exit_code == 2 and "--notional takes a market order" in limit.stderr
    assert gtc.exit_code == 2 and "fractional" in gtc.stderr
    assert _posts(make_context) == 1


def test_ot8_extended_hours_take_a_limit_order(cli: Callable[..., Any], make_context: Any) -> None:
    """Scenario: OT8 Extended hours take a limit order."""
    base = ["AAPL", "--side", "buy", "--qty", "1", "--extended-hours", "--yes"]
    for bad in (
        ["--type", "market"],
        ["--limit-price", "99", "--time-in-force", "ioc"],
        [
            "--limit-price",
            "99",
            "--order-class",
            "bracket",
            "--take-profit",
            "110",
            "--stop-loss",
            "95",
        ],
    ):
        out = cli("trade", "order", *base, *bad)
        assert out.exit_code == 2 and "--extended-hours" in out.stderr, bad
    _json(
        _order(
            cli,
            "AAPL",
            "--side",
            "buy",
            "--qty",
            "1",
            "--limit-price",
            "99",
            "--extended-hours",
            "--time-in-force",
            "gtc",
        )
    )
    sent = make_context().storage.kv.get(STATE)["orders"][-1]
    assert sent["extended_hours"] is True and sent["time_in_force"] == "gtc"


@pytest.mark.parametrize(
    ("args", "rule"),
    [
        (["--type", "trailing_stop", "--trail-percent", "5"], "options take market"),
        (["--type", "market", "--notional", "100"], "not --notional"),
        (["--limit-price", "3.4", "--extended-hours"], "extended hours"),
        (["--qty", "1.5", "--limit-price", "3.4"], "whole contracts"),
        (["--limit-price", "3.4", "--time-in-force", "ioc"], "day or gtc"),
        (
            [
                "--limit-price",
                "3.4",
                "--order-class",
                "bracket",
                "--take-profit",
                "5",
                "--stop-loss",
                "3",
            ],
            "simple order",
        ),
    ],
)
def test_ot9_option_restrictions_hold_before_any_request(
    args: list[str], rule: str, cli: Callable[..., Any], make_context: Any
) -> None:
    """Scenario: OT9 Option restrictions hold before any request."""
    size = [] if "--qty" in args or "--notional" in args else ["--qty", "1"]
    out = cli("trade", "order", OPT, "--side", "buy", *size, *args, "--yes")
    assert out.exit_code == 2 and rule in out.stderr, out.stderr
    assert _posts(make_context) == 0


def test_ot10_time_in_force_by_order_type(cli: Callable[..., Any], make_context: Any) -> None:
    """Scenario: OT10 Time in force by order type."""
    for kind in (
        ["--type", "stop", "--stop-price", "95"],
        ["--type", "stop_limit", "--stop-price", "95", "--limit-price", "94"],
    ):
        for tif in ("ioc", "fok", "opg", "cls"):
            out = cli(
                "trade",
                "order",
                "AAPL",
                "--side",
                "sell",
                "--qty",
                "1",
                *kind,
                "--time-in-force",
                tif,
                "--yes",
            )
            assert out.exit_code == 2 and "market or limit orders only" in out.stderr
    bracket = cli(
        "trade",
        "order",
        "AAPL",
        "--side",
        "buy",
        "--qty",
        "1",
        "--limit-price",
        "99",
        "--order-class",
        "bracket",
        "--take-profit",
        "110",
        "--stop-loss",
        "95",
        "--time-in-force",
        "ioc",
        "--yes",
    )
    assert bracket.exit_code == 2 and "day or gtc" in bracket.stderr
    assert _posts(make_context) == 0
    _json(
        _order(
            cli,
            "AAPL",
            "--side",
            "buy",
            "--qty",
            "1",
            "--limit-price",
            "99",
            "--time-in-force",
            "opg",
        )
    )
    assert make_context().storage.kv.get(STATE)["orders"][-1]["time_in_force"] == "opg"


def test_ot11_cross_field_rules_fail_validation(make_context: Callable[..., Any]) -> None:
    """Scenario: OT11 Cross-field rules fail validation."""
    from pydantic import ValidationError

    from sobres.cli.commands.trade import OrderParams, order
    from sobres.core.errors import UsageError

    with pytest.raises(ValidationError) as caught:
        OrderParams(symbol="AAPL", side="sell", qty=1, type="stop", trail_price=1.0)
    text = str(caught.value)
    assert "needs --stop-price" in text and "--trail-price / --trail-percent" in text
    broker = FakeBroker({"AAPL": 100.0})  # declares market orders only
    ctx = make_context(sources={"broker": broker})
    with pytest.raises(UsageError, match="takes market orders, not limit"):
        order(OrderParams(symbol="AAPL", side="buy", qty=1, limit_price=99.0, yes=True), ctx)
    assert broker.submitted == []


def test_ot12_declined_confirmation_submits_nothing(
    cli: Callable[..., Any], make_context: Any
) -> None:
    """Scenario: OT12 Declined confirmation submits nothing."""
    out = cli(
        "trade", "order", "AAPL", "--side", "buy", "--qty", "1", "--limit-price", "99", input="n\n"
    )
    assert out.exit_code == 2 and "order cancelled" in out.stderr
    assert "buy 1 AAPL, limit, limit 99, day" in out.stderr
    assert _rows(cli, "orders") == [] and _posts(make_context) == 0
    oid = _json(_order(cli, "AAPL", "--side", "buy", "--qty", "1", "--limit-price", "99"))["rows"][
        0
    ]["order_id"]
    no_replace = cli("trade", "replace", oid, "--limit-price", "98", input="n\n")
    no_cancel = cli("trade", "cancel", oid, input="n\n")
    assert no_replace.exit_code == no_cancel.exit_code == 2
    listed = _rows(cli, "open-orders")
    assert [(o["order_id"], o["limit_price"], o["status"]) for o in listed] == [(oid, 99.0, "new")]


def test_ot13_live_and_http_are_gated(
    cli: Callable[..., Any], make_context: Callable[..., Any]
) -> None:
    """Scenario: OT13 Live and HTTP are gated."""
    from sobres.cli.commands.trade import (
        CancelParams,
        OrderParams,
        ReplaceParams,
        cancel,
        order,
        replace_,
    )
    from sobres.core.errors import UsageError

    live = cli(
        "trade",
        "order",
        "AAPL",
        "--side",
        "buy",
        "--qty",
        "1",
        "--limit-price",
        "99",
        "--live",
        "--yes",
    )
    assert live.exit_code == 3 and "SOBRES_TRADING_LIVE_ENABLED=true" in live.stderr
    ctx = make_context(surface="api", sources={"broker": FakeBroker({"AAPL": 100.0})})
    with pytest.raises(UsageError, match="terminal"):
        order(OrderParams(symbol="AAPL", side="buy", qty=1, limit_price=99.0), ctx)
    with pytest.raises(UsageError, match="terminal"):
        replace_(ReplaceParams(order="x", limit_price=1.0), ctx)
    with pytest.raises(UsageError, match="terminal"):
        cancel(CancelParams(order="x"), ctx)
    assert _rows(cli, "orders") == []


def test_ot14_open_orders_include_orders_placed_elsewhere(
    cli: Callable[..., Any], make_context: Any
) -> None:
    """Scenario: OT14 Open orders include orders placed elsewhere."""
    _json(_order(cli, "MSFT", "--side", "buy", "--qty", "2", "--limit-price", "48"))
    from sobres.data.fixtures import FixtureAlpacaSource
    from tests.conftest import FIXTURES

    ctx = make_context()
    source = FixtureAlpacaSource(
        FIXTURES, state=ctx.storage.kv.get(STATE), on_change=lambda s: ctx.storage.kv.set(STATE, s)
    )
    body = {
        "symbol": "NVDA",
        "side": "buy",
        "qty": "1",
        "type": "limit",
        "limit_price": "110",
        "time_in_force": "gtc",
        "client_order_id": "placed-in-the-web-app",
    }
    status, _ = source.request("POST", "https://paper-api.alpaca.markets/v2/orders", json=body)
    assert status == 200
    before = _posts(make_context)
    listed = {o["symbol"]: o for o in _rows(cli, "open-orders")}
    assert listed["MSFT"]["origin"] == "sobres" and listed["NVDA"]["origin"] == "external"
    assert listed["NVDA"]["limit_price"] == 110.0 and listed["NVDA"]["time_in_force"] == "gtc"
    assert _posts(make_context) == before


def test_ot15_replace_needs_a_change_and_an_open_order(cli: Callable[..., Any]) -> None:
    """Scenario: OT15 Replace needs a change and an open order."""
    filled = _json(_order(cli, "AAPL", "--side", "buy", "--qty", "1", "--type", "market"))
    oid = filled["rows"][0]["order_id"]
    nothing = cli("trade", "replace", oid, "--yes")
    assert nothing.exit_code == 2 and "give at least one of" in nothing.stderr
    done = cli("trade", "replace", oid, "--limit-price", "98", "--yes")
    assert done.exit_code == 2 and "only an open order is replaced" in done.stderr
    assert len(_rows(cli, "orders")) == 1


def test_ot16_cancel_an_open_order(cli: Callable[..., Any]) -> None:
    """Scenario: OT16 Cancel an open order."""
    oid = _json(_order(cli, "AAPL", "--side", "buy", "--qty", "1", "--limit-price", "90"))["rows"][
        0
    ]["order_id"]
    cancelled = _json(cli("trade", "cancel", oid, "--yes", "--format", "json"))
    assert cancelled["rows"][0]["status"] == "cancelled"
    assert {o["order_id"]: o["status"] for o in _rows(cli, "orders")}[oid] == "cancelled"
    assert _rows(cli, "open-orders") == []
    filled = _json(_order(cli, "AAPL", "--side", "buy", "--qty", "1", "--type", "market"))
    fid = filled["rows"][0]["broker_order_id"]
    as_is = _json(cli("trade", "cancel", fid, "--yes", "--format", "json"))
    assert as_is["rows"][0]["status"] == "filled"


def test_ot18_rebalance_with_limit_orders(cli: Callable[..., Any]) -> None:
    """Scenario: OT18 Rebalance with limit orders."""
    cli(*SAVE)
    market = _json(cli("trade", "preview", "core", "--budget", "1000", "--format", "json"))
    flags = ["--type", "limit", "--limit-offset-bps", "10"]
    limit = _json(cli("trade", "preview", "core", "--budget", "1000", *flags, "--format", "json"))
    assert [(r["symbol"], r["quantity"], r["limit_price"]) for r in limit["rows"]] == [
        ("AAPL", 6.0, 100.10),
        ("MSFT", 8.0, 50.05),
    ]
    assert limit["plan_hash"] != market["plan_hash"]
    assert limit["next_step"].endswith(
        f"--plan {limit['plan_hash']} --type limit --limit-offset-bps 10"
    )
    lone = cli("trade", "preview", "core", "--budget", "1000", "--limit-offset-bps", "10")
    no_offset = cli("trade", "preview", "core", "--budget", "1000", "--type", "limit")
    assert lone.exit_code == no_offset.exit_code == 2
    wrong_plan = cli(
        "trade",
        "execute",
        "core",
        "--budget",
        "1000",
        "--plan",
        market["plan_hash"],
        *flags,
        "--yes",
    )
    assert wrong_plan.exit_code == 2 and "plan changed" in wrong_plan.stderr
    done = _json(
        cli(
            "trade",
            "execute",
            "core",
            "--budget",
            "1000",
            "--plan",
            limit["plan_hash"],
            *flags,
            "--yes",
            "--format",
            "json",
        )
    )
    assert [(r["symbol"], r["status"]) for r in done["rows"]] == [
        ("AAPL", "filled"),
        ("MSFT", "filled"),
    ]


def test_ot19_close_with_a_limit_price(cli: Callable[..., Any]) -> None:
    """Scenario: OT19 Close with a limit price."""
    _json(_order(cli, "AAPL", "--side", "buy", "--qty", "6", "--type", "market"))
    no_price = cli("trade", "close", "AAPL", "--type", "limit", "--yes")
    assert no_price.exit_code == 2 and "--limit-price" in no_price.stderr
    done = _json(
        cli(
            "trade",
            "close",
            "AAPL",
            "--type",
            "limit",
            "--limit-price",
            "101",
            "--yes",
            "--format",
            "json",
        )
    )
    assert done["rows"][0]["status"] == "new" and done["rows"][0]["quantity"] == 6.0
    listed = _rows(cli, "open-orders")
    assert [(o["side"], o["type"], o["limit_price"], o["origin"]) for o in listed] == [
        ("sell", "limit", 101.0, "sobres")
    ]

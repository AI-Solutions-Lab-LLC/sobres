"""Alpaca request bodies for every order shape (0032), against the documented JSON.

Sources: https://docs.alpaca.markets/reference/postorder,
https://docs.alpaca.markets/reference/patchorderbyorderid-1,
https://docs.alpaca.markets/docs/orders-at-alpaca (checked 2026-10-16).

Scenarios: OT20 Request bodies.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sobres.data.brokers.alpaca import AlpacaBroker
from sobres.data.brokers.base import OrderRequest, ReplaceRequest
from sobres.data.fixtures import FixtureAlpacaSource

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class Recording(FixtureAlpacaSource):
    def __init__(self) -> None:
        super().__init__(FIXTURES)
        self.bodies: list[tuple[str, str, Any]] = []

    def request(
        self, method: str, url: str, *, params: dict[str, Any] | None = None, json: Any = None
    ) -> tuple[int, Any]:
        if method in ("POST", "PATCH"):
            self.bodies.append((method, url.split(".markets", 1)[-1], json))
        return super().request(method, url, params=params, json=json)


def test_ot20_request_bodies() -> None:
    """Scenario: OT20 Request bodies."""
    source = Recording()
    broker = AlpacaBroker(source, "paper")
    broker.submit_order(
        OrderRequest(
            "b-1",
            "AAPL",
            "buy",
            5.0,
            order_type="limit",
            time_in_force="gtc",
            limit_price=99.5,
            order_class="bracket",
            take_profit=110.0,
            stop_loss=95.0,
            stop_loss_limit=94.5,
        )
    )
    broker.submit_order(
        OrderRequest("t-1", "AAPL", "sell", 1.0, order_type="trailing_stop", trail_percent=5.0)
    )
    broker.submit_order(OrderRequest("n-1", "MSFT", "buy", 0.0, notional=250.0))
    rest = broker.submit_order(
        OrderRequest("r-1", "MSFT", "buy", 2.0, order_type="limit", limit_price=40.0)
    )
    new = broker.replace_order(rest.id, ReplaceRequest("r-2", limit_price=41.25, quantity=3.0))
    assert [b[2] for b in source.bodies] == [
        {
            "symbol": "AAPL",
            "side": "buy",
            "type": "limit",
            "time_in_force": "gtc",
            "client_order_id": "b-1",
            "qty": "5",
            "limit_price": "99.5",
            "order_class": "bracket",
            "take_profit": {"limit_price": "110"},
            "stop_loss": {"stop_price": "95", "limit_price": "94.5"},
        },
        {
            "symbol": "AAPL",
            "side": "sell",
            "type": "trailing_stop",
            "time_in_force": "day",
            "client_order_id": "t-1",
            "qty": "1",
            "trail_percent": "5",
        },
        {
            "symbol": "MSFT",
            "side": "buy",
            "type": "market",
            "time_in_force": "day",
            "client_order_id": "n-1",
            "notional": "250",
        },
        {
            "symbol": "MSFT",
            "side": "buy",
            "type": "limit",
            "time_in_force": "day",
            "client_order_id": "r-1",
            "qty": "2",
            "limit_price": "40",
        },
        {"client_order_id": "r-2", "qty": "3", "limit_price": "41.25"},
    ]
    assert source.bodies[-1][:2] == ("PATCH", f"/v2/orders/{rest.id}")
    assert new.id != rest.id and new.client_order_id == "r-2" and new.limit_price == 41.25
    assert broker.get_order(rest.id).status == "cancelled"  # type: ignore[union-attr]
    assert {o.client_order_id for o in broker.open_orders()} >= {"r-2", "t-1"}


def test_ot20_a_refused_order_is_recorded_as_rejected(cli: Any) -> None:
    """Scenario: OT20 Request bodies (a 422 is recorded as rejected with its message)."""
    import json

    out = cli(
        "trade",
        "order",
        "ZZZZ261120C00010000",
        "--side",
        "buy",
        "--qty",
        "1",
        "--limit-price",
        "1",
        "--yes",
        "--format",
        "json",
    )
    assert out.exit_code == 0, out.stderr
    doc = json.loads(out.stdout)
    assert doc["rejected"] == 1 and doc["rows"][0]["status"] == "rejected"

"""Provider sources that replay recorded payloads from ``tests/fixtures/``.

Each source reads exactly what ``scripts/record_fixtures.py`` writes and feeds
it to the same parser the live source feeds, so the offline suite exercises the
real parsing path. ``SOBRES_FIXTURE_DIR`` points a whole run at a directory of
them — the test suite and CI's clean-install smoke test use that.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from sobres.core.errors import InsufficientDataError, ProviderError, UnknownTickerError
from sobres.data.yfinance_provider import RawHistory


class FixtureYahooSource:
    """``<dir>/yfinance/<TICKER>.csv`` plus ``<dir>/yfinance/meta.json``."""

    def __init__(self, root: Path) -> None:
        self.root = root / "yfinance"
        self.calls: list[tuple[str, date, date]] = []

    def history(self, ticker: str, start: date, end: date) -> RawHistory:
        self.calls.append((ticker, start, end))
        path = self.root / f"{ticker.upper()}.csv"
        meta_root = self.root
        if not path.exists():
            # The explicitly separated synthetic corpus (a market proxy); its meta says so.
            synthetic = self.root.parent / "synthetic" / "yfinance"
            path = synthetic / f"{ticker.upper()}.csv"
            meta_root = synthetic
        if not path.exists():
            raise UnknownTickerError(ticker, provider="yfinance")
        frame = pd.read_csv(path, index_col=0)
        # CSV timestamps retain numeric offsets, which vary over DST. Parse
        # each independently and preserve its local date, just as the live
        # provider does; converting through UTC would shift some market dates.
        frame.index = pd.DatetimeIndex(
            [pd.Timestamp(value).tz_localize(None) for value in frame.index], name="Date"
        ).normalize()
        frame = frame.loc[str(start) : str(end)]
        meta_all = json.loads((meta_root / "meta.json").read_text(encoding="utf-8"))
        meta = dict(meta_all.get("tickers", {}).get(ticker.upper(), {}))
        if meta_root is not self.root:
            meta["synthetic"] = True
        return RawHistory(frame=frame, currency=meta.get("currency"), meta=meta)

    def fundamentals(self, ticker: str) -> dict[str, Any] | None:
        """Recorded fundamentals, or the explicitly separated synthetic fixture corpus."""
        path = self.root / "fundamentals.json"
        if not path.exists():
            path = self.root.parent / "synthetic" / "yfinance" / "fundamentals.json"
        if not path.exists():
            return None
        docs = json.loads(path.read_text(encoding="utf-8")).get("tickers", {})
        info = docs.get(ticker.upper())
        return dict(info) if info else None

    def dividends(self, ticker: str) -> dict[str, list[str]]:
        """Recorded ex-dividend dates from ``<dir>/yfinance_dividends/dividends.json`` (0028)."""
        path = self.root.parent / "yfinance_dividends" / "dividends.json"
        docs = json.loads(path.read_text(encoding="utf-8")).get("tickers", {})
        if ticker.upper() not in docs:
            raise UnknownTickerError(ticker, provider="yfinance")
        doc = docs[ticker.upper()]
        return {"history": list(doc["history"]), "declared": list(doc["declared"])}


class FixtureFredSource:
    """``<dir>/fred/<SERIES>.json`` — the API's JSON response body."""

    def __init__(self, root: Path) -> None:
        self.root = root / "fred"
        self.calls: list[tuple[str, date, date]] = []

    def observations(self, series_id: str, start: date, end: date) -> list[dict[str, Any]]:
        self.calls.append((series_id, start, end))
        path = self.root / f"{series_id.upper()}.json"
        if not path.exists():
            path = self.root.parent / "synthetic" / "fred" / f"{series_id.upper()}.json"
        if not path.exists():
            raise UnknownTickerError(series_id, provider="fred")
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload.get("observations")
        if not isinstance(rows, list):
            raise ProviderError("fixture has no 'observations' list", provider="fred")
        return [r for r in rows if start.isoformat() <= r["date"] <= end.isoformat()]


class FixtureEcbSource:
    """``<dir>/ecb/<CCY>.csv`` — the SDMX csvdata body."""

    def __init__(self, root: Path) -> None:
        self.root = root / "ecb"
        self.calls: list[tuple[str, date, date]] = []

    def csv(self, currency: str, start: date, end: date) -> str:
        self.calls.append((currency, start, end))
        path = self.root / f"{currency.upper()}.csv"
        if not path.exists():
            raise ProviderError(
                f"the ECB publishes no reference rate for {currency}", provider="ecb"
            )
        lines = path.read_text(encoding="utf-8").splitlines()
        header, rows = lines[0], lines[1:]
        columns = header.split(",")
        period = columns.index("TIME_PERIOD")
        kept = [r for r in rows if start.isoformat() <= r.split(",")[period] <= end.isoformat()]
        return "\n".join([header, *kept]) + "\n"


class FixtureKenFrenchSource:
    """``<dir>/ken_french/<FILE_STEM>.CSV`` — the CSV inside the published zip."""

    def __init__(self, root: Path) -> None:
        self.root = root / "ken_french"
        self.calls: list[str] = []

    def csv_text(self, file_stem: str) -> str:
        self.calls.append(file_stem)
        path = self.root / f"{file_stem}.CSV"
        if not path.exists():
            raise ProviderError(f"no fixture for {file_stem}", provider="ken_french")
        return path.read_text(encoding="utf-8")


class FixtureDocumentSource:
    """``<dir>/<provider>/<COUNTRY>.<ext>``: one raw document per country (WB, OECD, BIS)."""

    def __init__(self, root: Path, provider: str, ext: str) -> None:
        self.root = root / provider
        self.provider = provider
        self.ext = ext
        self.calls: list[str] = []

    def payload(self, country: str) -> str:
        self.calls.append(country)
        path = self.root / f"{country.upper()}.{self.ext}"
        if not path.exists():
            raise InsufficientDataError(
                f"{self.provider} has no series for {country}",
                hint="check the ISO 3166-1 alpha-3 code",
            )
        return path.read_text(encoding="utf-8")


def fixture_source(provider: str, root: Path) -> Any:
    sources: dict[str, Any] = {
        "yfinance": FixtureYahooSource,
        "fred": FixtureFredSource,
        "ecb": FixtureEcbSource,
        "ken_french": FixtureKenFrenchSource,
        "worldbank": lambda r: FixtureDocumentSource(r, "worldbank", "json"),
        "oecd": lambda r: FixtureDocumentSource(r, "oecd", "csv"),
        "bis": lambda r: FixtureDocumentSource(r, "bis", "csv"),
    }
    return sources[provider](root)


class FixtureAlpacaSource:
    """``<dir>/synthetic/alpaca/*.json`` — a simulated paper account in Alpaca's shapes.

    Market orders fill at once at the fixture quote; resting orders fill when the mark
    crosses them (0032, see ``_evaluate``); positions, orders, fills and
    cash update in ``state`` (a plain dict the caller persists between processes, so
    successive CLI invocations see one account). It is explicitly synthetic and says
    so in ``meta.json``; the parser it feeds is the production one.
    """

    def __init__(
        self,
        root: Path,
        *,
        state: dict[str, Any] | None = None,
        on_change: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.root = root / "synthetic" / "alpaca"
        self._on_change = on_change
        self.calls: list[tuple[str, str]] = []
        self.timeout_next_post = False
        base = json.loads((self.root / "account.json").read_text(encoding="utf-8"))
        self.state: dict[str, Any] = state or {
            "cash": float(base["cash"]),
            "positions": {},  # symbol -> {"qty", "avg"}
            "orders": [],
            "fills": [],
            "flows": [],
            "seq": 0,
        }
        self._account = base
        self._quotes = json.loads((self.root / "quotes.json").read_text(encoding="utf-8"))
        contracts = self.root / "contracts.json"
        self._contracts: dict[str, Any] = (
            json.loads(contracts.read_text(encoding="utf-8")) if contracts.exists() else {}
        )
        # The instant this simulated account represents: the newest quote it can
        # serve. A caller that stamps snapshots with the wall clock instead would
        # see these quotes age past any staleness threshold, and the simulator
        # would stop working on a date nobody picked. `clock` is read by
        # AlpacaBroker, which prefers a source's own time over the wall clock.
        self.as_of = max(
            datetime.fromisoformat(str(doc["trade"]["t"]).replace("Z", "+00:00"))
            for doc in self._quotes.values()
        )

    def _save(self) -> None:
        if self._on_change is not None:
            self._on_change(self.state)

    def _order_doc(self, order: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in order.items() if not k.startswith("_")}

    def request(
        self, method: str, url: str, *, params: dict[str, Any] | None = None, json: Any = None
    ) -> tuple[int, Any]:
        self.calls.append((method, url))
        path = url.split(".markets", 1)[-1]
        params = params or {}
        if self._evaluate():  # a moved mark may have crossed a resting order
            self._save()
        if method == "GET" and path == "/v2/account":
            positions = self.state["positions"]
            equity = self.state["cash"] + sum(
                p["qty"] * self._price(sym) * self._multiplier(sym) for sym, p in positions.items()
            )
            return 200, {
                **self._account,
                "cash": f"{self.state['cash']:.2f}",
                "buying_power": f"{self.state['cash']:.2f}",
                "equity": f"{equity:.2f}",
            }
        if method == "GET" and path == "/v2/positions":
            out = []
            for sym, p in sorted(self.state["positions"].items()):
                if p["qty"] == 0:
                    continue
                price = self._price(sym)
                out.append(
                    {
                        "symbol": sym,
                        "qty": str(p["qty"]),
                        "avg_entry_price": str(p["avg"]),
                        "current_price": str(price),
                        "market_value": str(p["qty"] * price * self._multiplier(sym)),
                        "unrealized_pl": str((price - p["avg"]) * p["qty"] * self._multiplier(sym)),
                    }
                )
            return 200, out
        if method == "GET" and path.startswith("/v2/stocks/") and path.endswith("/trades/latest"):
            symbol = path.split("/")[3].upper()
            doc = self._quotes.get(symbol)
            if not doc:
                return 404, {"message": "symbol not found"}
            # The simulated clock advances with every order, so a new preview after a
            # fill carries a new quote time (and therefore a new plan hash), as in life.
            stamped = {**doc, "trade": {**doc["trade"], "t": self._stamp(doc["trade"]["t"])}}
            return 200, stamped
        if method == "POST" and path == "/v2/orders":
            return self._submit(json or {})
        if method == "GET" and path == "/v2/orders":
            working = [o for o in self.state["orders"] if o["status"] in self._OPEN]
            return 200, [self._order_doc(o) for o in working]
        if method == "PATCH" and path.startswith("/v2/orders/"):
            return self._replace(path.rsplit("/", 1)[-1], json or {})
        if method == "GET" and path == "/v2/orders:by_client_order_id":
            cid = params.get("client_order_id")
            for order in self.state["orders"]:
                if order["client_order_id"] == cid:
                    return 200, self._order_doc(order)
            return 404, {"message": "order not found"}
        if method in ("GET", "DELETE") and path.startswith("/v2/orders/"):
            oid = path.rsplit("/", 1)[-1]
            for order in self.state["orders"]:
                if order["id"] == oid:
                    if method == "DELETE" and order["status"] in self._OPEN:
                        order["status"] = "canceled"
                        for leg in self.state["orders"]:
                            if leg.get("parent_id") == oid and leg["status"] in self._OPEN:
                                leg["status"] = "canceled"
                        self._save()
                        return 204, None
                    return (200, self._order_doc(order)) if method == "GET" else (204, None)
            return 404, {"message": "order not found"}
        if method == "GET" and path == "/v2/account/activities":
            kinds = str(params.get("activity_types", "")).split(",")
            after = str(params.get("after", "")).replace("+00:00", "Z")
            docs: list[dict[str, Any]] = []
            if "FILL" in kinds:
                docs.extend(self.state["fills"])
            for flow in self.state["flows"]:
                if flow["activity_type"] in kinds:
                    docs.append(flow)
            if after:
                docs = [d for d in docs if str(d.get("transaction_time") or d.get("date")) > after]
            return 200, docs
        return 404, {"message": f"no fixture route for {method} {path}"}

    def _stamp(self, base: str) -> str:
        from datetime import datetime, timedelta

        when = datetime.fromisoformat(base.replace("Z", "+00:00"))
        return (when + timedelta(seconds=int(self.state.get("seq", 0)))).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )

    def _price(self, symbol: str) -> float:
        return self._mark(symbol.upper()) or 0.0

    # ------------------------------------------------------------- order book
    # Market orders fill at once at the mark. Limit, stop and stop-limit orders rest
    # until the mark crosses them; a test moves the mark with ``state["marks"]``.
    # Trailing stops rest (a static mark never trails). Bracket and OTO legs are
    # held until the entry fills; OCO legs work at once; a filled leg cancels its
    # sibling. Options fill whole contracts at the contract's mark x 100.

    _OPEN = ("new", "accepted", "partially_filled", "held")

    def _mark(self, symbol: str) -> float | None:
        marks = self.state.get("marks") or {}
        if symbol in marks:
            return float(marks[symbol])
        if symbol in self._quotes:
            return float(self._quotes[symbol]["trade"]["p"])
        contract = self._contracts.get(symbol)
        return float(contract["mark"]) if contract else None

    def _multiplier(self, symbol: str) -> float:
        return 100.0 if symbol in self._contracts else 1.0

    @staticmethod
    def _crosses(order: dict[str, Any], price: float) -> bool:
        buy = order["side"] == "buy"
        kind = order.get("type", "market")
        limit = float(order["limit_price"]) if order.get("limit_price") else None
        stop = float(order["stop_price"]) if order.get("stop_price") else None
        if kind == "market":
            return True
        if kind == "trailing_stop":
            return False
        if kind in ("stop", "stop_limit") and stop is not None:
            triggered = price >= stop if buy else price <= stop
            if not triggered:
                return False
        if kind in ("limit", "stop_limit") and limit is not None:
            return price <= limit if buy else price >= limit
        return True

    def _fill(self, order: dict[str, Any], price: float) -> None:
        symbol = order["symbol"]
        qty = float(order["qty"])
        notional = order.pop("_notional", None)
        if notional is not None:
            qty = round(float(notional) / price, 9)
            order["qty"] = str(qty)
        mult = self._multiplier(symbol)
        pos = self.state["positions"].setdefault(symbol, {"qty": 0.0, "avg": 0.0})
        when = self._stamp("2026-09-16T20:00:00.000000Z")
        if order["side"] == "buy":
            cost = qty * price * mult
            if cost > self.state["cash"] + 1e-9:
                order["status"] = "rejected"
                return
            self.state["cash"] -= cost
            new_qty = pos["qty"] + qty
            pos["avg"] = (pos["qty"] * pos["avg"] + qty * price) / new_qty
            pos["qty"] = new_qty
        else:
            if qty > pos["qty"] + 1e-9:
                order["status"] = "rejected"
                return
            self.state["cash"] += qty * price * mult
            pos["qty"] -= qty
        order.update(status="filled", filled_qty=str(qty), filled_avg_price=str(price))
        order["updated_at"] = when
        self.state["fills"].append(
            {
                "activity_type": "FILL",
                "id": f"{when}::{order['id']}",
                "order_id": order["id"],
                "symbol": symbol,
                "side": order["side"],
                "qty": str(qty),
                "price": str(price),
                "transaction_time": when,
                "type": "fill",
            }
        )

    def _evaluate(self) -> bool:
        """Fill every working order the mark crosses; wake and cancel legs. True on change."""
        any_change = False
        changed = True
        while changed:
            changed = False
            for order in self.state["orders"]:
                if order["status"] not in ("new", "accepted"):
                    continue
                price = self._mark(order["symbol"])
                if price is None or not self._crosses(order, price):
                    continue
                self._fill(order, price)
                changed = any_change = True
                if order["status"] != "filled":
                    continue
                for other in self.state["orders"]:
                    if other is order or other["status"] not in self._OPEN:
                        continue
                    if other.get("parent_id") == order["id"]:
                        other["status"] = "new"  # the entry filled: its exits start working
                    elif order.get("parent_id") and other.get("parent_id") == order["parent_id"]:
                        other["status"] = "canceled"  # one exit filled: the other is cancelled
                    elif other.get("oco_of") == order["id"] or order.get("oco_of") == other["id"]:
                        other["status"] = "canceled"
        return any_change

    def _new_order(self, body: dict[str, Any], **extra: Any) -> dict[str, Any]:
        self.state["seq"] += 1
        oid = f"synthetic-order-{self.state['seq']:04d}"
        when = self._stamp("2026-09-16T20:00:00.000000Z")
        order: dict[str, Any] = {
            "id": oid,
            "client_order_id": body.get("client_order_id") or f"synthetic-cid-{oid}",
            "symbol": str(body.get("symbol", "")).upper(),
            "side": body.get("side"),
            "qty": str(float(body.get("qty") or 0)),
            "notional": body.get("notional"),
            "filled_qty": "0",
            "filled_avg_price": None,
            "status": "new",
            "type": body.get("type", "market"),
            "time_in_force": body.get("time_in_force", "day"),
            "order_class": body.get("order_class") or "simple",
            "limit_price": body.get("limit_price"),
            "stop_price": body.get("stop_price"),
            "trail_price": body.get("trail_price"),
            "trail_percent": body.get("trail_percent"),
            "extended_hours": bool(body.get("extended_hours", False)),
            "submitted_at": when,
            "updated_at": when,
            **extra,
        }
        if body.get("notional") is not None:
            order["_notional"] = body["notional"]
        self.state["orders"].append(order)
        return order

    def _submit(self, body: dict[str, Any]) -> tuple[int, Any]:
        symbol = str(body.get("symbol", "")).upper()
        if self._mark(symbol) is None:
            return 422, {"code": 40010001, "message": f"asset {symbol} not found"}
        if any(o["client_order_id"] == body.get("client_order_id") for o in self.state["orders"]):
            return 422, {"code": 40010001, "message": "client_order_id must be unique"}
        if body.get("type") == "trailing_stop" and not (
            body.get("trail_price") or body.get("trail_percent")
        ):
            return 422, {"code": 40010001, "message": "trail_price or trail_percent is required"}
        order_class = body.get("order_class") or "simple"
        exit_side = "sell" if body.get("side") == "buy" else "buy"
        if order_class == "oco":
            # The take-profit limit is the order; the stop-loss is its working sibling.
            entry = self._new_order({**body, "limit_price": body["take_profit"]["limit_price"]})
            loss = body["stop_loss"]
            self._new_order(
                {
                    "symbol": symbol,
                    "side": body.get("side"),
                    "qty": body.get("qty"),
                    "type": "stop_limit" if loss.get("limit_price") else "stop",
                    "time_in_force": body.get("time_in_force"),
                    "stop_price": loss.get("stop_price"),
                    "limit_price": loss.get("limit_price"),
                },
                oco_of=entry["id"],
                leg=True,
            )
        else:
            entry = self._new_order(body)
            legs = []
            if body.get("take_profit"):
                legs.append({"type": "limit", "limit_price": body["take_profit"]["limit_price"]})
            if body.get("stop_loss"):
                loss = body["stop_loss"]
                legs.append(
                    {
                        "type": "stop_limit" if loss.get("limit_price") else "stop",
                        "stop_price": loss.get("stop_price"),
                        "limit_price": loss.get("limit_price"),
                    }
                )
            for leg in legs:
                self._new_order(
                    {
                        "symbol": symbol,
                        "side": exit_side,
                        "qty": body.get("qty"),
                        "time_in_force": body.get("time_in_force"),
                        **leg,
                    },
                    parent_id=entry["id"],
                    leg=True,
                    status="held",
                )
        self._evaluate()
        self._save()
        if self.timeout_next_post:
            self.timeout_next_post = False
            raise TimeoutError("ReadTimeout")
        return 200, self._order_doc(entry)

    def _replace(self, oid: str, body: dict[str, Any]) -> tuple[int, Any]:
        old = next((o for o in self.state["orders"] if o["id"] == oid), None)
        if old is None:
            return 404, {"message": "order not found"}
        if old["status"] not in self._OPEN:
            return 422, {"code": 42210000, "message": f"order is {old['status']}, not open"}
        cid = body.get("client_order_id")
        if cid and any(o["client_order_id"] == cid for o in self.state["orders"]):
            return 422, {"code": 40010001, "message": "client_order_id must be unique"}
        fields = {k: v for k, v in old.items() if not k.startswith("_")}
        fields.update(
            {
                "qty": body.get("qty", old["qty"]),
                "limit_price": body.get("limit_price", old.get("limit_price")),
                "stop_price": body.get("stop_price", old.get("stop_price")),
                "time_in_force": body.get("time_in_force", old["time_in_force"]),
                "client_order_id": cid,
            }
        )
        if "trail" in body:
            key = "trail_percent" if old.get("trail_percent") else "trail_price"
            fields[key] = body["trail"]
        for key in ("id", "submitted_at", "updated_at", "filled_qty", "filled_avg_price"):
            fields.pop(key, None)
        extra = {k: fields.pop(k) for k in ("parent_id", "leg", "oco_of") if k in fields}
        status = fields.pop("status")
        new = self._new_order(fields, replaces=old["id"], **extra)
        new["status"] = status
        old["status"] = "replaced"
        old["replaced_by"] = new["id"]
        for other in self.state["orders"]:
            if other.get("parent_id") == old["id"]:
                other["parent_id"] = new["id"]
        self._evaluate()
        self._save()
        return 200, self._order_doc(new)

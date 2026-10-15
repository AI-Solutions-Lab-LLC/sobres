"""A MockTransport that serves the synthetic Massive fixtures by path (no network)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "massive"
KEY = "SENTINEL-massive-key-0018"
NOW = datetime(2026, 10, 21, 1, 0, tzinfo=UTC)
TIMEOUT = 0
"""A ``fail`` entry that raises ``httpx.ReadTimeout`` instead of answering (0027)."""


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


CONTRACT_BOUNDS: dict[str, Callable[[dict[str, Any], str], bool]] = {
    "expiration_date.gte": lambda r, v: str(r["expiration_date"]) >= v,
    "expiration_date.lte": lambda r, v: str(r["expiration_date"]) <= v,
    "strike_price.gte": lambda r, v: float(r["strike_price"]) >= float(v),
    "strike_price.lte": lambda r, v: float(r["strike_price"]) <= float(v),
}
"""The reference endpoint's range filters, applied as the live API applies them."""


class MassiveFixtureServer:
    """Routes a request to a fixture; ``fail`` overrides a path prefix with a status."""

    def __init__(
        self, fail: dict[str, list[int]] | None = None, *, earnings_pages: bool = False
    ) -> None:
        self.earnings_pages = earnings_pages
        self.requests: list[httpx.Request] = []
        self.fail = {k: list(v) for k, v in (fail or {}).items()}

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        for prefix, statuses in self.fail.items():
            if path.startswith(prefix) and statuses:
                status = statuses.pop(0)
                if status == TIMEOUT:
                    raise httpx.ReadTimeout("timed out", request=request)
                if status != 200:
                    return httpx.Response(status, json={"status": "ERROR"}, request=request)
        if path == "/v3/reference/options/contracts":
            return self._contracts(request)
        if path.startswith("/v3/quotes/"):
            return self._intraday("quotes", request)
        if path.startswith("/v3/trades/"):
            return self._intraday("trades", request)
        if path.startswith("/v3/snapshot/options/"):
            return self._json(f"snapshot_{path.rsplit('/', 1)[1].removeprefix('O:')}.json", request)
        if path == "/benzinga/v1/earnings":
            return self._earnings(request)
        return httpx.Response(404, json={}, request=request)

    def _contracts(self, request: httpx.Request) -> httpx.Response:
        """Like the real endpoint: expiry and strike bounds filter rows on every page."""
        params = request.url.params
        if params.get("cursor") == "page2":
            name = "contracts_page2.json"
        elif params.get("expired") == "true":
            name = "contracts_expired.json"
        else:
            name = "contracts_page1.json"
        body = dict(load(name))
        bounds = {k: v for k, v in params.items() if k in CONTRACT_BOUNDS}
        if bounds:
            body["results"] = [
                r
                for r in body["results"]  # type: ignore[attr-defined]
                if all(CONTRACT_BOUNDS[k](r, v) for k, v in bounds.items())
            ]
            if body.get("next_url"):  # the real next_url carries the original query
                query = "&".join(f"{k}={v}" for k, v in bounds.items())
                body["next_url"] = f"{body['next_url']}&{query}"
        return httpx.Response(200, json=body, request=request)

    def _earnings(self, request: httpx.Request) -> httpx.Response:
        """Like the real endpoint: ``ticker.any_of`` filters rows, ``cursor`` picks the page."""
        if self.earnings_pages:
            pages = load("benzinga_earnings_pages.json")["pages"]
            body = dict(pages[request.url.params.get("cursor", "1")])  # type: ignore[index]
        else:
            body = dict(load("earnings.json"))
        wanted = request.url.params.get("ticker.any_of")
        if wanted:
            keep = set(wanted.split(","))
            body["results"] = [r for r in body["results"] if r["ticker"] in keep]  # type: ignore[attr-defined]
            if body.get("next_url"):  # the real next_url carries the original query
                body["next_url"] = f"{body['next_url']}&ticker.any_of={wanted}"
        return httpx.Response(200, json=body, request=request)

    @staticmethod
    def _intraday(kind: str, request: httpx.Request) -> httpx.Response:
        """Like the real endpoints: the newest row at or before ``timestamp.lte`` (0031).

        Quotes come from ``intraday.json`` and the end-of-day ``quotes_<ticker>.json``
        together, so a close read sees the same payload as before and a noon read does not
        see a quote stamped later that day.
        """
        ticker = request.url.path.rsplit("/", 1)[1]
        rows = list(load("intraday.json")[kind].get(ticker, []))  # type: ignore[attr-defined]
        if kind == "quotes":
            eod = FIXTURES / f"quotes_{ticker.removeprefix('O:')}.json"
            if eod.is_file():
                rows += load(eod.name)["results"]  # type: ignore[arg-type]
        lte = int(request.url.params.get("timestamp.lte", str(2**63 - 1)))
        found = sorted(
            (r for r in rows if int(r["sip_timestamp"]) <= lte),
            key=lambda r: int(r["sip_timestamp"]),
            reverse=True,
        )
        return httpx.Response(200, json={"status": "OK", "results": found[:1]}, request=request)

    @staticmethod
    def _json(name: str, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=load(name), request=request)


def _ticker(path: str) -> str:
    """The options ticker without ``O:``, which Windows forbids in a filename."""
    return path.rsplit("/", 1)[1].removeprefix("O:")


def underlying_close(underlying: str, session: date) -> float:
    return 101.3

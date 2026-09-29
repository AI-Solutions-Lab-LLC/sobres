"""A MockTransport that serves the synthetic Massive fixtures by path (no network)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "massive"
KEY = "SENTINEL-massive-key-0018"
NOW = datetime(2026, 10, 21, 1, 0, tzinfo=UTC)


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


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
                if status != 200:
                    return httpx.Response(status, json={"status": "ERROR"}, request=request)
        if path == "/v3/reference/options/contracts":
            if request.url.params.get("cursor") == "page2":
                return self._json("contracts_page2.json", request)
            if request.url.params.get("expired") == "true":
                return self._json("contracts_expired.json", request)
            return self._json("contracts_page1.json", request)
        if path.startswith("/v3/quotes/"):
            return self._json(f"quotes_{path.rsplit('/', 1)[1].removeprefix('O:')}.json", request)
        if path.startswith("/v3/snapshot/options/"):
            return self._json(f"snapshot_{path.rsplit('/', 1)[1].removeprefix('O:')}.json", request)
        if path == "/benzinga/v1/earnings":
            return self._earnings(request)
        return httpx.Response(404, json={}, request=request)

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
    def _json(name: str, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=load(name), request=request)


def _ticker(path: str) -> str:
    """The options ticker without ``O:``, which Windows forbids in a filename."""
    return path.rsplit("/", 1)[1].removeprefix("O:")


def underlying_close(underlying: str, session: date) -> float:
    return 101.3

"""Massive key validation (0020).

Scenarios: Massive key verified with one request; 0023 EC2 The ticker filter is on the
request; EC3 Fifty-one tickers are two requests; EC4 Multi-page responses are followed to
the end; EC5 Guard message is specific.
"""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from sobres.core.errors import ProviderError
from sobres.data.massive import BASE_URL, validate_api_key
from sobres.data.options.base import RequestBudget
from sobres.data.options.massive import (
    MassiveBenzingaEarnings,
    MassiveOptionsSource,
    _MassiveClient,
)
from sobres.settings import get_setting
from tests.data.massive_transport import NOW, MassiveFixtureServer, underlying_close

KEY = "SENTINEL-massive-key-0020"


def _client(status: int, seen: list[httpx.Request], exc: Exception | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if exc is not None:
            raise exc
        return httpx.Response(status, json={"results": []})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_massive_key_is_sent_in_a_header_never_the_url() -> None:
    seen: list[httpx.Request] = []
    outcome = validate_api_key(KEY, client=_client(200, seen))
    assert outcome.ok and outcome.message == "Massive accepted the key"
    assert len(seen) == 1
    request = seen[0]
    assert str(request.url).startswith(BASE_URL + "/")
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request.url)


def test_massive_rejection_and_outage_never_raise() -> None:
    for status in (401, 403, 429):
        outcome = validate_api_key(KEY, client=_client(status, []))
        assert not outcome.ok and f"HTTP {status}" in outcome.message
        assert KEY not in outcome.message
    down = validate_api_key(KEY, client=_client(200, [], exc=httpx.ConnectError("boom")))
    assert not down.ok and down.message == "could not reach Massive (ConnectError)"


def test_massive_setting_is_a_verifiable_secret() -> None:
    setting = get_setting("massive_api_key")
    assert setting.env == "SOBRES_MASSIVE_API_KEY"
    assert setting.secret and not setting.advanced
    assert setting.validate_live is not None
    assert "https://massive.com/dashboard/keys" in (setting.obtain or "")


WINDOW = (date(2026, 10, 1), date(2026, 10, 31))


def _earnings(server: MassiveFixtureServer) -> MassiveBenzingaEarnings:
    return MassiveBenzingaEarnings(
        "SENTINEL-key", client=server.client(), clock=lambda: NOW, sleep=lambda _s: None
    )


def _earnings_requests(server: MassiveFixtureServer) -> list[httpx.Request]:
    return [r for r in server.requests if r.url.path == "/benzinga/v1/earnings"]


def test_ec2_the_ticker_filter_is_on_the_request() -> None:
    server = MassiveFixtureServer()
    _earnings(server).events(*WINDOW, tickers=["JPM", "BAC", "C"])
    (request,) = _earnings_requests(server)
    params = request.url.params
    assert params["ticker.any_of"] == "BAC,C,JPM"
    assert params["limit"] == "10000" and params["sort"] == "date.asc"
    assert params["date.gte"] == "2026-10-01" and params["date.lte"] == "2026-10-31"


def test_no_ticker_filter_sends_no_ticker_parameter() -> None:
    server = MassiveFixtureServer()
    _earnings(server).events(*WINDOW)
    (request,) = _earnings_requests(server)
    assert "ticker.any_of" not in request.url.params


def test_ec3_fifty_one_tickers_make_two_requests() -> None:
    names = [f"T{n:02d}" for n in range(51)]
    server = MassiveFixtureServer()
    _earnings(server).events(*WINDOW, tickers=names)
    sent = [r.url.params["ticker.any_of"].split(",") for r in _earnings_requests(server)]
    assert [len(chunk) for chunk in sent] == [50, 1]
    assert sorted(name for chunk in sent for name in chunk) == names


def test_chunked_versions_are_numbered_as_one_request_would() -> None:
    """Chunking is by ticker, so every version of an event stays in one chunk."""
    server = MassiveFixtureServer(earnings_pages=True)
    whole = _earnings(server).events(*WINDOW)
    chunked = _earnings(MassiveFixtureServer(earnings_pages=True)).events(
        *WINDOW, tickers=["JPM", "BAC", "WFC"] + [f"X{n}" for n in range(60)]
    )
    assert {(e.security_id, e.version) for e in chunked} == {
        (e.security_id, e.version) for e in whole
    }
    assert sorted(e.version for e in whole if e.security_id == "JPM") == [1, 2]


def test_ec4_pages_follows_every_next_url_and_returns_all_rows() -> None:
    server = MassiveFixtureServer(earnings_pages=True)
    api = _MassiveClient(
        "SENTINEL-key", provider="massive-benzinga", client=server.client(), sleep=lambda _s: None
    )
    budget = RequestBudget()
    rows = api.pages(
        "/benzinga/v1/earnings",
        {"limit": 10_000},
        dataset="earnings calendar",
        entitlement_hint="",
        budget=budget,
    )
    assert [r["benzinga_id"] for r in rows] == [
        "syn-jpm-1",
        "syn-bac-1",
        "syn-jpm-2",
        "syn-wfc-1",
        "syn-bac-2",
    ]
    assert budget.spent == 3 and len(_earnings_requests(server)) == 3


def test_contract_pages_still_ask_for_1000() -> None:
    server = MassiveFixtureServer()
    source = MassiveOptionsSource(
        "SENTINEL-key",
        underlying_close=underlying_close,
        client=server.client(),
        clock=lambda: NOW,
        sleep=lambda _s: None,
    )
    source.contracts("XYZ", date(2026, 10, 20))
    first = next(r for r in server.requests if r.url.path.endswith("/options/contracts"))
    assert first.url.params["limit"] == "1000"


def _endless_pages() -> httpx.Client:
    """A transport that always answers a full 10,000-row page with a ``next_url``."""
    rows: list[dict[str, str]] = [{} for _ in range(10_000)]

    def handler(request: httpx.Request) -> httpx.Response:
        body = {"results": rows, "next_url": f"{BASE_URL}/benzinga/v1/earnings?cursor=more"}
        return httpx.Response(200, json=body, request=request)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_ec5_page_guard_names_rows_pages_window_and_the_fix() -> None:
    source = MassiveBenzingaEarnings(
        "SENTINEL-key", client=_endless_pages(), clock=lambda: NOW, sleep=lambda _s: None
    )
    with pytest.raises(ProviderError) as exc:
        source.events(date(2025, 1, 20), date(2026, 10, 24))
    text = str(exc.value)
    for expected in (
        "200,000 rows",
        "20 pages",
        "2025-01-20..2026-10-24",
        "all tickers",
        "--horizon-days",
        "--from/--to",
        "--tickers",
    ):
        assert expected in text, expected
    assert "has more than 20 pages" not in text and exc.value.exit_code == 4


# --- 0025: bounded options reads (#167) ------------------------------------------------


def _source(client: httpx.Client) -> MassiveOptionsSource:
    return MassiveOptionsSource(
        "SENTINEL-key",
        underlying_close=underlying_close,
        client=client,
        clock=lambda: NOW,
        sleep=lambda _s: None,
    )


def test_ob1_quotes_take_one_request_per_contract_even_with_a_next_url() -> None:
    """OB1 Quotes are one request per contract: the live endpoint answers ``limit=1`` with
    a ``next_url`` to older quotes; the adapter never follows it, so three contracts are
    three requests and three budget units."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        row = {
            "bid_price": 1.0,
            "ask_price": 1.1,
            "bid_size": 5,
            "ask_size": 6,
            "sip_timestamp": 1792526397000000000,
        }
        more = f"{BASE_URL}{request.url.path}?cursor=older"
        return httpx.Response(200, json={"results": [row], "next_url": more}, request=request)

    ids = ["O:XYZ261120C00105000", "O:XYZ261120P00095000", "O:XYZ261218C00110000"]
    budget = RequestBudget()
    batch = _source(httpx.Client(transport=httpx.MockTransport(handler))).eod_quotes(
        ids, date(2026, 10, 20), budget
    )
    assert len(seen) == 3 and [r.url.path for r in seen] == [f"/v3/quotes/{i}" for i in ids]
    assert all("cursor" not in r.url.params for r in seen)
    assert batch.complete and len(batch.observations) == 3
    assert batch.requests_spent == 3 and budget.spent == 3
    assert [o.requests_spent for o in batch.observations] == [1, 1, 1]


def test_ob1_a_contract_with_no_quote_is_one_request_and_no_observation() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"results": []}, request=request)

    batch = _source(httpx.Client(transport=httpx.MockTransport(handler))).eod_quotes(
        ["O:XYZ261120C00105000"], date(2026, 10, 20), RequestBudget()
    )
    assert len(seen) == 1 and batch.observations == () and batch.requests_spent == 1


def test_ob2_contract_bounds_are_sent_on_every_request() -> None:
    """OB2 Contract reads carry the expiry window and strike band: on each view and page."""
    server = MassiveFixtureServer()
    found = _source(server.client()).contracts(
        "XYZ",
        date(2026, 10, 20),
        expiry_from=date(2026, 11, 1),
        expiry_to=date(2026, 11, 30),
        strike_min=100.0,
        strike_max=120.0,
    )
    assert [c.vendor_id for c in found] == ["O:XYZ261120C00105000"]
    reads = [r for r in server.requests if r.url.path.endswith("/options/contracts")]
    assert len(reads) == 3  # current page 1, its next_url, the expired view
    for request in reads:
        params = request.url.params
        assert params["expiration_date.gte"] == "2026-11-01"
        assert params["expiration_date.lte"] == "2026-11-30"
        assert float(params["strike_price.gte"]) == 100.0
        assert float(params["strike_price.lte"]) == 120.0


def test_ob2_an_unbounded_call_sends_no_bounds() -> None:
    server = MassiveFixtureServer()
    _source(server.client()).contracts("XYZ", date(2026, 10, 20))
    for request in server.requests:
        assert not any(
            k.startswith(("expiration_date.", "strike_price.")) for k in request.url.params
        )


def test_ob2_contract_page_guard_names_the_bounds_asked_for() -> None:
    rows = [{} for _ in range(1000)]

    def handler(request: httpx.Request) -> httpx.Response:
        more = f"{BASE_URL}/v3/reference/options/contracts?cursor=more"
        return httpx.Response(200, json={"results": rows, "next_url": more}, request=request)

    source = _source(httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(ProviderError) as exc:
        source.contracts("XYZ", date(2026, 10, 21), expiry_to=date(2026, 12, 1))
    text = str(exc.value)
    assert "20,000 rows over 20 pages" in text
    assert "XYZ as of 2026-10-21, expiration_date.lte=2026-12-01" in text
    assert "strike band" in text

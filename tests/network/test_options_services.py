"""Live Massive probes for the options research (0018 A2, OD11).

Run deliberately with ``pytest -m network`` using the key from the ``0600`` config file;
excluded from CI. Each probe is bounded (one symbol, one window, one page of results) and
checks the adapter's normalized output, not just an HTTP 200. Nothing here places an order,
changes a subscription or rotates a key, and no raw licensed payload is written to disk.
A denied dataset fails the probe with its diagnostic; a missing key skips with a reason,
and an all-skipped run does not count as verification.

Scenarios: OD11 Offline and live verification have separate gates.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from typer.testing import CliRunner

from sobres.config import resolve
from sobres.data.options.base import RequestBudget
from sobres.data.options.massive import MassiveBenzingaEarnings, MassiveOptionsSource

pytestmark = pytest.mark.network

SYMBOL = "SPY"


def _key() -> str:
    value = resolve().get("massive_api_key")
    if not value:
        pytest.skip("massive_api_key is not set; run: sobres init")
    return str(value)


def _last_close(_underlying: str, _session: date) -> float:
    return 1.0  # the probe reads options data only; the stock close is not under test


def _last_weekday(today: date) -> date:
    day = today - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def test_options_contracts_and_close_quote_normalize() -> None:
    """OD11 Offline and live verification have separate gates: contract discovery, then one
    historical close NBBO for a contract the reference endpoint returned."""
    source = MassiveOptionsSource(_key(), underlying_close=_last_close)
    session = _last_weekday(date.today())
    # SPY lists far more than 20 pages of contracts: read one month near the money (0025).
    contracts = source.contracts(
        SYMBOL, session, expiry_from=session, expiry_to=session + timedelta(days=30),
        strike_min=1.0, strike_max=2_000.0,
    )  # fmt: skip
    assert contracts, "no SPY contracts returned; the reference read is empty or stale"
    assert {c.underlying_id for c in contracts} == {SYMBOL}
    near = min(contracts, key=lambda c: (c.expiry, abs(c.strike - 1)))
    batch = source.eod_quotes([near.vendor_id], session, RequestBudget(limit=4))
    assert batch.requests_spent >= 1
    for observation in batch.observations:
        assert 0 <= observation.quote.bid <= observation.quote.ask
        assert observation.quote.quoted_at.date() <= session + timedelta(days=1)


def test_earnings_windows_historical_and_upcoming() -> None:
    """OD11 Offline and live verification have separate gates: a historical window and the
    next 90 days both return normalized versions, with a bounded date range each."""
    source = MassiveBenzingaEarnings(_key())
    today = date.today()
    history = source.events(today - timedelta(days=120), today - timedelta(days=90))
    upcoming = source.events(today, today + timedelta(days=90))
    assert history, "the historical window returned nothing; the add-on or window is wrong"
    assert all(e.available_at.tzinfo is not None for e in history + upcoming)
    if not upcoming:
        pytest.fail("upcoming window empty: inconclusive, verify a documented known event")


BANKS = [
    "JPM", "BAC", "C", "WFC", "GS", "MS", "USB", "PNC", "TFC", "COF", "SCHW", "BK",
    "STT", "FITB", "HBAN", "RF", "KEY", "CFG", "MTB", "NTRS", "ALLY", "SYF", "AXP",
]  # fmt: skip


def test_scan_twenty_three_banks_completes_live() -> None:
    """0023 C3: the bank scan that failed with 'more than 20 pages' now finishes."""
    source = MassiveBenzingaEarnings(_key())
    today = date.today()
    forward = source.events(today, today + timedelta(days=28), tickers=BANKS)
    history = source.events(date(2025, 1, 20), today, tickers=BANKS)
    assert {v.security_id for v in forward + history} <= set(BANKS)
    assert history, "no history rows for 23 banks since 2025-01-20"


def test_ticker_filter_returns_the_same_versions_as_unfiltered() -> None:
    """0023 C3: does ``ticker.any_of`` keep every vintage the unfiltered query returns?"""
    source = MassiveBenzingaEarnings(_key())
    names = ["JPM", "BAC", "C"]
    day = _last_weekday(date.today())
    start, end = day - timedelta(days=90), day
    unfiltered = [v for v in source.events(start, end) if v.security_id in names]
    filtered = source.events(start, end, tickers=names)
    key = lambda v: (v.security_id, v.fiscal_quarter, v.available_at)  # noqa: E731
    assert sorted(map(key, filtered)) == sorted(map(key, unfiltered))


LIVE_SCAN = ["AAPL", "MSFT", "JPM"]


@pytest.mark.parametrize("ticker", LIVE_SCAN)
def test_ob5_scan_one_large_cap_live_never_hits_a_page_guard(ticker: str) -> None:
    """OB5 A live scan of three large caps completes (#167): ``options scan --tickers <name>``
    on the live feed returns rows or a reasoned skip; quotes and contracts never stop on the
    20-page guard."""
    from sobres.cli.main import app

    _key()
    result = CliRunner().invoke(app, ["options", "scan", "--tickers", ticker, "--format", "json"])
    assert "stopped after" not in result.stderr, result.stderr
    assert result.exit_code == 0, result.stderr
    doc = json.loads(result.stdout)
    assert isinstance(doc["rows"], list)

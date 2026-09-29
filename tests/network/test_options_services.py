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

from datetime import date, timedelta

import pytest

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
    contracts = source.contracts(SYMBOL, session)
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

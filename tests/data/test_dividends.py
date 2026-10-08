"""The ex-dividend port (0028 design 6) over recorded yfinance payloads and the synthetic world.

``tests/fixtures/yfinance_dividends/dividends.json`` was recorded with
``scripts/record_fixtures.py --only dividends``. The expected dates below are read off that
file and the exchange's quarterly pattern, not produced by the adapter.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from sobres.core.errors import ProviderError, RateLimitedError
from sobres.core.options.models import DividendSchedule
from sobres.core.options.scan_report import dividend_check
from sobres.data.cache import ObservationCache
from sobres.data.dividends import DividendSource, schedule_from
from sobres.data.fixtures import FixtureYahooSource
from sobres.data.options.fixture import FixtureOptionsWorld
from sobres.data.ratelimit import RetryPolicy
from sobres.data.storage.base import open_storage
from sobres.data.yfinance_provider import DIVIDENDS_DATASET, YFinanceProvider
from tests.conftest import FIXTURES


class _Counting(FixtureYahooSource):
    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.dividend_calls: list[str] = []

    def dividends(self, ticker: str) -> dict[str, list[str]]:
        self.dividend_calls.append(ticker)
        return super().dividends(ticker)


_OPEN: list[Any] = []


@pytest.fixture(autouse=True)
def _close_storage() -> Iterator[None]:
    yield
    while _OPEN:
        _OPEN.pop().close()


def _provider(tmp_path: Path, clock: datetime, **kwargs: Any) -> tuple[YFinanceProvider, _Counting]:
    source = _Counting(FIXTURES)
    storage = open_storage(f"sqlite:///{(tmp_path / 'c.db').as_posix()}")
    _OPEN.append(storage)
    cache = ObservationCache(storage.observations, clock=lambda: clock)
    return YFinanceProvider(source=source, cache=cache, **kwargs), source


def test_recorded_history_and_declared_dates(tmp_path: Path) -> None:
    provider, _ = _provider(tmp_path, datetime(2026, 10, 7, tzinfo=UTC))
    port: DividendSource = provider
    msft = port.ex_dividends("MSFT", date(2024, 10, 7), date(2026, 10, 7))
    assert msft.history[-4:] == (
        date(2025, 11, 20),
        date(2026, 2, 19),
        date(2026, 5, 21),
        date(2026, 8, 20),
    )
    assert msft.declared == (date(2026, 11, 18),)
    assert all(date(2024, 10, 7) <= d <= date(2026, 10, 7) for d in msft.history)
    # the declared date is a day early (yfinance reads the vendor's midnight through UTC);
    # it still lands inside a window ending on the real ex-date
    check = dividend_check(msft, date(2026, 10, 7), date(2026, 11, 20))
    assert (check.reason, check.basis) == ("Dividend", "declared")
    # AAPL's calendar date is the last, past, ex-date: the rule ignores a declaration before
    # the run date and projects from the history instead
    aapl = port.ex_dividends("AAPL", date(2024, 10, 7), date(2026, 10, 7))
    assert aapl.declared == (date(2026, 8, 9),)
    projected = dividend_check(aapl, date(2026, 10, 7), date(2026, 11, 20))
    assert (projected.reason, projected.basis) == ("Dividend", "projected")


def test_schedule_is_cached_as_a_document_for_one_day(tmp_path: Path) -> None:
    clock = datetime(2026, 10, 7, 21, 0, tzinfo=UTC)
    provider, source = _provider(tmp_path, clock)
    provider.ex_dividends("XOM", date(2024, 10, 7), date(2026, 10, 7))
    provider.ex_dividends("XOM", date(2024, 10, 7), date(2026, 10, 7))
    assert source.dividend_calls == ["XOM"]
    assert provider._cache is not None
    stored = provider._cache.get_document("yfinance", DIVIDENDS_DATASET, "XOM")
    assert stored is not None and stored["ttl_seconds"] == 86_400
    refreshed, again = _provider(tmp_path, clock, refresh=True)
    refreshed.ex_dividends("XOM", date(2024, 10, 7), date(2026, 10, 7))
    assert again.dividend_calls == ["XOM"]  # --refresh reads through


def test_a_failed_read_is_a_provider_error_never_an_empty_schedule(tmp_path: Path) -> None:
    provider, _ = _provider(tmp_path, datetime(2026, 10, 7, tzinfo=UTC), policy=RetryPolicy())
    with pytest.raises(ProviderError) as raised:
        provider.ex_dividends("ZZZZ", date(2024, 10, 7), date(2026, 10, 7))
    assert not isinstance(raised.value, RateLimitedError)
    with pytest.raises(ProviderError):
        schedule_from({"history": ["not-a-date"]}, date(2024, 1, 1), date(2026, 1, 1))


def test_the_synthetic_world_serves_the_same_port(tmp_path: Path) -> None:
    world = FixtureOptionsWorld(FIXTURES)
    assert world.ex_dividends("ALFA", date(2025, 1, 1), date(2026, 10, 1)) == DividendSchedule(
        as_of=date(2026, 10, 1)
    )
    world.doc["dividends"] = {"ALFA": {"history": ["2026-03-02"], "declared": []}, "BRVO": "error"}
    one = world.ex_dividends("ALFA", date(2025, 1, 1), date(2026, 10, 1))
    assert one.history == (date(2026, 3, 2),)
    with pytest.raises(ProviderError):
        world.ex_dividends("BRVO", date(2025, 1, 1), date(2026, 10, 1))

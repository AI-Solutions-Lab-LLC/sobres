"""``YFinanceProvider`` against recorded payloads.

Scenarios: Adjusted close is the default; Provider outage; A requested ticker
does not exist; Partial history; Delisted and renamed tickers; Sub-unit
quotations; Price frames carry currency; Currency is discovered, not assumed;
Recorded payloads; Call sites are vendor-agnostic; Adjusted close is total return.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd
import pytest

from sobres.core.errors import ProviderError, RateLimitedError, UnknownTickerError
from sobres.data.cache import ObservationCache
from sobres.data.fixtures import FixtureYahooSource
from sobres.data.ratelimit import Pacer, RetryPolicy, classify_yfinance
from sobres.data.storage.base import Storage
from sobres.data.yfinance_provider import LiveYahooSource, RawHistory, YFinanceProvider
from tests.data.contracts import contract_test_price_provider

PROVIDERS = {"yfinance": lambda src: YFinanceProvider(source=src)}


@pytest.mark.parametrize("name", sorted(PROVIDERS))
def test_price_provider_contract(name: str, yahoo_source: FixtureYahooSource) -> None:
    contract_test_price_provider(PROVIDERS[name](yahoo_source))


def test_adjusted_close_is_the_default(yahoo_source: FixtureYahooSource) -> None:
    provider = YFinanceProvider(source=yahoo_source)
    adj = provider.get_prices(["AAPL"], date(2020, 8, 1), date(2020, 9, 30))
    close = provider.get_prices(["AAPL"], date(2020, 8, 1), date(2020, 9, 30), field="close")
    assert adj.attrs["field"] == "adj_close" and close.attrs["field"] == "close"
    assert close.attrs["return_kind"] == "price return"
    # Yahoo Close is already split-adjusted. Neither field has a fictitious
    # 75% loss at AAPL's 2020-08-31 split. Adj Close additionally adjusts dividends.
    # Source: https://github.com/ranaroussi/yfinance/issues/687
    raw_move = close["AAPL"].pct_change().loc["2020-08-31"]
    adj_move = adj["AAPL"].pct_change().loc["2020-08-31"]
    assert abs(raw_move) < 0.2 and abs(adj_move) < 0.2
    assert not any(f["rule"] == "implausible-move" for f in close.attrs["flags"])
    # Recorded Close values on either side of the split, in split-adjusted USD.
    assert close.loc["2020-08-28", "AAPL"] == pytest.approx(124.807503)
    assert close.loc["2020-08-31", "AAPL"] == pytest.approx(129.039993)
    # AAPL's 2020-08-07 dividend makes adjusted return exceed price return.
    assert adj["AAPL"].pct_change().loc["2020-08-07"] > close["AAPL"].pct_change().loc["2020-08-07"]
    raw = yahoo_source.history("AAPL", date(2020, 8, 1), date(2020, 9, 30)).frame
    assert list(adj["AAPL"]) == list(raw["Adj Close"])
    assert list(close["AAPL"]) == list(raw["Close"])


def test_recorded_dates_survive_dst_and_include_endpoints(yahoo_source: FixtureYahooSource) -> None:
    """Scenario: Recorded market dates survive timezone changes."""
    for ticker, start, end in (
        ("AAPL", date(2020, 3, 6), date(2020, 3, 9)),
        ("VOD.L", date(2020, 3, 27), date(2020, 3, 30)),
    ):
        raw = yahoo_source.history(ticker, start, end)
        assert list(raw.frame.index.date) == [start, end]
        actual = YFinanceProvider(source=yahoo_source).get_prices([ticker], start, end)
        assert list(actual.index.date) == [start, end]
        assert list(actual[ticker]) == pytest.approx(
            list(raw.frame["Adj Close"] / (100 if ticker == "VOD.L" else 1))
        )


def test_unknown_ticker_raises_naming_symbol(yahoo_source: FixtureYahooSource) -> None:
    provider = YFinanceProvider(source=yahoo_source)
    with pytest.raises(UnknownTickerError) as exc:
        provider.get_prices(["AAPL", "NOPE"], date(2020, 1, 1), date(2020, 1, 31))
    assert exc.value.symbol == "NOPE" and exc.value.exit_code == 4


def test_cached_weekend_extension(yahoo_source: FixtureYahooSource, storage: Storage) -> None:
    """Scenario: Empty calendar tail reuse (0012)."""
    provider = YFinanceProvider(source=yahoo_source, cache=ObservationCache(storage.observations))
    first = provider.get_prices(["aapl"], date(2024, 1, 2), date(2024, 1, 5))
    extended = provider.get_prices(["AAPL"], date(2024, 1, 2), date(2024, 1, 7))
    pd.testing.assert_frame_equal(first, extended)
    assert first.attrs["series_meta"] == extended.attrs["series_meta"]
    assert yahoo_source.calls[-1] == ("AAPL", date(2024, 1, 6), date(2024, 1, 7))
    calls = len(yahoo_source.calls)
    again = provider.get_prices(["AAPL"], date(2024, 1, 2), date(2024, 1, 7))
    pd.testing.assert_frame_equal(extended, again)
    assert len(yahoo_source.calls) == calls


def test_empty_unvalidated_history_is_a_provider_error() -> None:
    provider = YFinanceProvider(source=_Source(RawHistory(pd.DataFrame(), None)))
    with pytest.raises(ProviderError, match="empty history without currency metadata"):
        provider.get_prices(["X"], date(2024, 1, 6), date(2024, 1, 7))


def test_live_empty_window_uses_currency_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    class Ticker:
        def __init__(self, ticker: str) -> None:
            self.ticker = ticker

        def history(self, **kwargs: Any) -> pd.DataFrame:
            raise yfinance.exceptions.YFPricesMissingError(self.ticker, "weekend")

        def get_history_metadata(self) -> dict[str, str]:
            return {"currency": "USD"}

    monkeypatch.setattr(yfinance, "Ticker", Ticker)
    frame = YFinanceProvider().get_prices(["AAPL"], date(2024, 1, 6), date(2024, 1, 7))
    assert frame.empty and frame.attrs["currency"] == "USD"


def test_partial_history_keeps_nan_rows(yahoo_source: FixtureYahooSource) -> None:
    provider = YFinanceProvider(source=yahoo_source)
    frame = provider.get_prices(["AAPL"], date(2014, 12, 1), date(2015, 1, 31))
    # Fixture history starts 2015-01-02; no row is invented before it, and the
    # frame keeps what the provider returned rather than dropping the ticker.
    assert frame.index.min() == pd.Timestamp("2015-01-02")
    frame2 = provider.get_prices(["AAPL"], date(2015, 1, 1), date(2015, 1, 31), field="volume")
    assert frame2.attrs["field"] == "volume"


def test_pence_quoted_listing_normalized(yahoo_source: FixtureYahooSource) -> None:
    provider = YFinanceProvider(source=yahoo_source)
    frame = provider.get_prices(["VOD.L", "AAPL"], date(2020, 1, 1), date(2020, 1, 31))
    assert frame.attrs["currency"] == {"VOD.L": "GBP", "AAPL": "USD"}
    raw = yahoo_source.history("VOD.L", date(2020, 1, 1), date(2020, 1, 31))
    assert raw.currency == "GBp"
    assert frame["VOD.L"].iloc[0] == pytest.approx(raw.frame["Adj Close"].iloc[0] / 100)
    assert frame.attrs["series_meta"]["VOD.L"]["quoted_currency"] == "GBp"


class _Source:
    def __init__(self, raw: RawHistory | Exception) -> None:
        self.raw = raw

    def history(self, ticker: str, start: date, end: date) -> RawHistory:
        if isinstance(self.raw, Exception):
            raise self.raw
        return self.raw


def _raw(currency: str | None, **meta: Any) -> RawHistory:
    index = pd.bdate_range("2020-01-01", periods=3, tz="America/New_York")
    frame = pd.DataFrame(
        {
            "Open": [1.0, 1.0, 1.0],
            "Close": [1.0, 1.1, 1.2],
            "Adj Close": [0.9, 1.0, 1.2],
            "Volume": [1, 1, 1],
        },
        index=index,
    )
    return RawHistory(frame=frame, currency=currency, meta=meta)


def test_missing_currency_metadata_is_a_provider_error() -> None:
    provider = YFinanceProvider(source=_Source(_raw(None)))
    with pytest.raises(ProviderError, match="no currency metadata for X"):
        provider.get_prices(["X"], date(2020, 1, 1), date(2020, 1, 10))


def test_upstream_exception_becomes_provider_error() -> None:
    provider = YFinanceProvider(source=_Source(ProviderError("rate limited", provider="yfinance")))
    with pytest.raises(ProviderError) as exc:
        provider.get_prices(["X"], date(2020, 1, 1), date(2020, 1, 10))
    assert exc.value.exit_code == 4 and "rate limited" in str(exc.value)


def test_missing_column_is_a_shape_error() -> None:
    raw = _raw("USD")
    raw.frame = raw.frame.drop(columns=["Adj Close"])
    provider = YFinanceProvider(source=_Source(raw))
    with pytest.raises(ProviderError, match="no 'Adj Close' column"):
        provider.get_prices(["X"], date(2020, 1, 1), date(2020, 1, 10))


def test_delisted_ticker_records_last_quote_and_reason() -> None:
    provider = YFinanceProvider(source=_Source(_raw("USD", reason="delisted 2020")))
    frame = provider.get_prices(["OLD"], date(2020, 1, 1), date(2020, 6, 30))
    meta = frame.attrs["series_meta"]["OLD"]
    assert meta["last_quote"] == "2020-01-03" and meta["delisted"] is True
    assert meta["reason"] == "delisted 2020"
    assert frame.index.tz is None


def test_tz_aware_vendor_index_is_normalized() -> None:
    provider = YFinanceProvider(source=_Source(_raw("USD")))
    frame = provider.get_prices(["X"], date(2020, 1, 1), date(2020, 1, 3))
    assert frame.index.tz is None and len(frame) == 3


def test_invalid_field_rejected() -> None:
    provider = YFinanceProvider(source=_Source(_raw("USD")))
    with pytest.raises(ValueError):
        provider.get_prices(["X"], date(2020, 1, 1), field="typo")  # type: ignore[arg-type]


def test_live_source_wraps_vendor_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    class _Boom:
        def __init__(self, ticker: str) -> None:
            pass

        def history(self, **kwargs: Any) -> pd.DataFrame:
            raise RuntimeError("no network in tests")

    monkeypatch.setattr(yfinance, "Ticker", _Boom)
    with pytest.raises(ProviderError) as exc:
        LiveYahooSource().history("AAPL", date(2020, 1, 1), date(2020, 1, 2))
    assert "RuntimeError" in str(exc.value) and exc.value.provider == "yfinance"


def test_live_source_reads_currency_from_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    calls: dict[str, Any] = {}

    class _Ticker:
        def __init__(self, ticker: str) -> None:
            calls["ticker"] = ticker

        def history(self, **kwargs: Any) -> pd.DataFrame:
            calls.update(kwargs)
            return _raw("USD").frame

        def get_history_metadata(self) -> dict[str, Any]:
            return {"currency": "GBp"}

    monkeypatch.setattr(yfinance, "Ticker", _Ticker)
    raw = LiveYahooSource().history("VOD.L", date(2020, 1, 1), date(2020, 1, 2))
    assert raw.currency == "GBp" and calls["auto_adjust"] is False
    assert calls["end"] == "2020-01-03"  # inclusive request → exclusive vendor end


class YFRateLimitError(Exception):
    """Same name as the vendor's class; the classifier keys on the name."""


class _Throttling:
    """A source that raises for the first ``fail`` calls of each symbol, then answers."""

    def __init__(self, fail: int, *, error: Exception | None = None) -> None:
        self.fail = fail
        self.error = error
        self.calls: dict[str, int] = {}

    def _tick(self, symbol: str) -> None:
        self.calls[symbol] = self.calls.get(symbol, 0) + 1
        if self.calls[symbol] <= self.fail:
            raise self.error or YFRateLimitError("Too Many Requests. Rate limited.")

    def history(self, ticker: str, start: date, end: date) -> RawHistory:
        self._tick(ticker)
        return _raw("USD")

    def fundamentals(self, ticker: str) -> dict[str, Any] | None:
        self._tick(ticker)
        return {"quoteType": "EQUITY", "sector": "Technology", "marketCap": 5e10}


def _provider(source: Any, waits: list[float] | None = None, **kw: Any) -> YFinanceProvider:
    return YFinanceProvider(
        source=source,
        policy=RetryPolicy(jitter="none"),
        sleep=(waits if waits is not None else []).append,
        **kw,
    )


def test_rate_limited_twice_then_succeeds_with_two_logged_waits(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    """PR8: two throttles then data; two ``provider.retry`` records, stdout untouched."""
    waits: list[float] = []
    source = _Throttling(2)
    with caplog.at_level(logging.WARNING):
        info = _provider(source, waits).get_fundamentals("AAPL")
    assert info is not None and info.sector == "Technology"
    assert waits == [1.0, 2.0] and source.calls["AAPL"] == 3
    records = [r.msg for r in caplog.records if isinstance(r.msg, dict)]
    retries = [r for r in records if r.get("event") == "provider.retry"]
    assert [(r["attempt"], r["attempts"]) for r in retries] == [(1, 5), (2, 5)]
    assert capsys.readouterr().out == ""


def test_a_symbol_refused_after_the_last_attempt_is_not_asked_again() -> None:
    """PR10 (provider half): five attempts, then the symbol is unavailable for the run."""
    waits: list[float] = []
    source = _Throttling(99)
    provider = _provider(source, waits)
    with pytest.raises(RateLimitedError, match="5 attempts") as exc:
        provider.get_fundamentals("BAC")
    assert exc.value.exit_code == 4 and "waited 15s" in str(exc.value)
    assert source.calls["BAC"] == 5
    assert provider.get_fundamentals("BAC") is None
    assert source.calls["BAC"] == 5  # not asked again
    assert provider.refused_symbols == {"BAC"}


def test_a_bad_symbol_still_fails_fast() -> None:
    """PR5: an unknown symbol is not a throttle and is not retried."""
    source = _Throttling(99, error=KeyError("no such symbol"))
    with pytest.raises(KeyError):
        _provider(source).get_fundamentals("NOPE")
    assert source.calls["NOPE"] == 1


def test_a_wrapped_vendor_throttle_is_recognised_through_its_cause() -> None:
    """The live source wraps vendor errors in ProviderError; the cause still names the throttle."""
    try:
        try:
            raise YFRateLimitError("x")
        except YFRateLimitError as inner:
            raise ProviderError("wrapped", provider="yfinance") from inner
    except ProviderError as wrapped:
        assert classify_yfinance(wrapped) is not None


def test_the_pacer_spaces_a_loop_of_lookups() -> None:
    """PR6/PR7: every lookup in a loop goes through the one pacer."""
    now = [0.0]
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        now[0] += seconds

    pacer = Pacer(0.5, clock=lambda: now[0], sleep=sleep, provider="yfinance")
    provider = _provider(_Throttling(0), pacer=pacer)
    for symbol in ("A", "B", "C"):
        provider.get_fundamentals(symbol)
    assert waits == [0.5, 0.5]


def test_ul3_fundamentals_carry_the_listing_venue() -> None:
    """Scenario: UL3 The venue comes with the fundamentals."""
    from sobres.data.yfinance_provider import parse_fundamentals

    info = {
        "sector": "Technology",
        "marketCap": 3.4e12,
        "currency": "USD",
        "exchange": "NMS",
        "fullExchangeName": "NasdaqGS",
    }
    parsed = parse_fundamentals("aapl", info)
    assert parsed.symbol == "AAPL"
    assert parsed.exchange == "NMS" and parsed.exchange_name == "NasdaqGS"
    bare = parse_fundamentals("OLD", {"sector": "Technology", "marketCap": 5e10})
    assert bare.exchange is None and bare.exchange_name is None
    assert "exchange" in parsed.as_dict() and "exchange_name" in parsed.as_dict()


# --- timeouts, the throttle message and the fundamentals cache (0027) ----------------------


def test_rt4_the_live_history_read_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: RT4 A stalled Yahoo read fails fast."""
    import yfinance

    from sobres.data.yfinance_provider import YAHOO_TIMEOUT_S

    calls: dict[str, Any] = {}

    class _Ticker:
        def __init__(self, ticker: str) -> None:
            pass

        def history(self, **kwargs: Any) -> pd.DataFrame:
            calls.update(kwargs)
            return _raw("USD").frame

        def get_history_metadata(self) -> dict[str, Any]:
            return {"currency": "USD"}

    monkeypatch.setattr(yfinance, "Ticker", _Ticker)
    LiveYahooSource().history("AAPL", date(2020, 1, 1), date(2020, 1, 2))
    assert calls["timeout"] == YAHOO_TIMEOUT_S == 30


class Timeout(Exception):  # noqa: N818 - curl_cffi's class name
    """Stands in for ``curl_cffi.requests.exceptions.Timeout``."""


def test_rt5_exhausted_yahoo_retries_say_what_to_do() -> None:
    """Scenario: RT5 Exhausted Yahoo retries say what to do."""
    error = Timeout("Failed to perform, curl: (28) Operation timed out after 30001 milliseconds")
    source = _Throttling(99, error=error)
    with pytest.raises(RateLimitedError) as exc:
        _provider(source).get_fundamentals("NVDA")
    text = str(exc.value)
    assert source.calls["NVDA"] == 5
    assert "Yahoo throttled or stalled the request" in text and "timeout (Timeout)" in text
    assert "5 attempts" in text and "waited 15s" in text
    assert "wait 15 to 60 minutes" in text and "--index" in text and "fewer tickers" in text


class _Counting:
    """A fundamentals source that counts calls per symbol."""

    def __init__(self) -> None:
        self.calls: dict[str, int] = {}

    def history(self, ticker: str, start: date, end: date) -> RawHistory:
        raise AssertionError("fundamentals only")

    def fundamentals(self, ticker: str) -> dict[str, Any] | None:
        self.calls[ticker] = self.calls.get(ticker, 0) + 1
        if ticker == "SPY":
            return None  # the vendor has no fundamentals for an ETF
        return {
            "quoteType": "EQUITY",
            "sector": "Technology",
            "marketCap": 5e10,
            "exchange": "NMS",
            "fullExchangeName": "NasdaqGS",
        }


def test_fc1_fundamentals_are_cached_for_seven_days(storage: Storage) -> None:
    """Scenario: FC1 Fundamentals are read from Yahoo at most once a week."""
    from datetime import UTC, datetime, timedelta

    now = [datetime(2026, 10, 3, 12, tzinfo=UTC)]
    cache = ObservationCache(storage.observations, clock=lambda: now[0])
    source = _Counting()
    first = YFinanceProvider(source=source, cache=cache).get_fundamentals("NVDA")
    again = YFinanceProvider(source=source, cache=cache).get_fundamentals("NVDA")
    assert first is not None and again == first and again.exchange == "NMS"
    assert source.calls["NVDA"] == 1  # the second run made no Yahoo call
    assert YFinanceProvider(source=source, cache=cache).get_fundamentals("SPY") is None
    assert YFinanceProvider(source=source, cache=cache).get_fundamentals("SPY") is None
    assert source.calls["SPY"] == 1  # "the vendor has none" is cached too
    YFinanceProvider(source=source, cache=cache, refresh=True).get_fundamentals("NVDA")
    assert source.calls["NVDA"] == 2  # --refresh reads through
    now[0] += timedelta(days=6, hours=23)
    YFinanceProvider(source=source, cache=cache).get_fundamentals("NVDA")
    assert source.calls["NVDA"] == 2
    now[0] += timedelta(days=1, hours=2)
    YFinanceProvider(source=source, cache=cache).get_fundamentals("NVDA")
    assert source.calls["NVDA"] == 3  # past the TTL the entry is read again
    assert storage.observations.clear_observations("yfinance") > 0  # `cache clear` drops it
    YFinanceProvider(source=source, cache=cache).get_fundamentals("NVDA")
    assert source.calls["NVDA"] == 4

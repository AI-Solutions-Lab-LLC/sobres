"""``YFinanceProvider``: keyless daily prices from Yahoo Finance via ``yfinance``.

The vendor library is confined to ``LiveYahooSource``; the provider itself
works against the small ``YahooSource`` boundary so tests run on recorded
payloads. Adjusted close is the default because it includes dividend adjustments;
Yahoo's Close is already split-adjusted but does not include dividends.

Currency is discovered from the vendor's own metadata, never inferred from an
exchange suffix, and sub-unit quotations (GBp, ZAc, ILA) are normalized to the
major unit in this layer.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import partial
from typing import Any, Protocol, TypeVar

import pandas as pd

from sobres.core.errors import ProviderError, RateLimitedError
from sobres.core.options.models import DividendSchedule
from sobres.data.base import (
    DEFAULT_IMPLAUSIBLE_MOVE,
    PriceField,
    canonical_frame,
    check_adjustment_consistency,
    validate_price_frame,
)
from sobres.data.cache import ObservationCache
from sobres.data.currency import normalize_currency_code
from sobres.data.dividends import schedule_from
from sobres.data.ratelimit import (
    Pacer,
    RetryExhausted,
    RetryPolicy,
    call_with_retry,
    classify_yfinance,
    describe,
)
from sobres.observability import get_logger, span

PROVIDER_NAME = "yfinance"
YAHOO_TIMEOUT_S = 30.0
"""Seconds one Yahoo history read may take (0027). yfinance 1.7 bounds its ``info`` read at
30 s itself (``YfData.get(timeout=30)``) and exposes no argument for it."""
FUNDAMENTALS_DATASET = "fundamentals"
DIVIDENDS_DATASET = "dividends"
"""Ex-dividend dates are cached as one document per name for a day (0028 design 6)."""
THROTTLE_HINT = (
    "wait 15 to 60 minutes before retrying (cached fundamentals are reused for 7 days, so a "
    "retry asks Yahoo only for what is missing; use --refresh later only for fresh values); "
    "narrow the run (options commands: --index nasdaq100, or --tickers), pass fewer tickers, "
    "or raise yfinance_min_interval_ms"
)

T = TypeVar("T")

FIELD_COLUMNS: dict[str, str] = {
    "adj_close": "Adj Close",
    "close": "Close",
    "open": "Open",
    "high": "High",
    "low": "Low",
    "volume": "Volume",
}


@dataclass
class RawHistory:
    """What the vendor returns for one ticker: an OHLCV frame plus metadata."""

    frame: pd.DataFrame
    currency: str | None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Fundamentals:
    """Current (not point-in-time) fundamentals for one symbol, as the vendor reports them."""

    symbol: str
    name: str | None
    sector: str | None
    market_cap: float | None
    pe_ratio: float | None
    price_to_book: float | None
    dividend_yield: float | None
    currency: str | None
    exchange: str | None = None
    """The vendor's listing-venue code (``NMS``, ``NYQ``, ``PNK``, ``EBS``...), as reported."""
    exchange_name: str | None = None
    """The vendor's ``fullExchangeName`` for that code (``NasdaqGS``, ``NYSE``, ``Swiss``...)."""

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


FUNDAMENTALS_NOTE = (
    "fundamentals are current values as the vendor reports them today, not point-in-time; "
    "they are unsuitable for backtesting"
)


class YahooSource(Protocol):
    def history(self, ticker: str, start: date, end: date) -> RawHistory: ...

    def fundamentals(self, ticker: str) -> dict[str, Any] | None:
        """The vendor's ``info`` document, or None when it has none (common for ETFs)."""
        ...

    def dividends(self, ticker: str) -> dict[str, list[str]]:
        """``{"history": [...], "declared": [...]}``: ISO ex-dividend dates (0028)."""
        ...


class LiveYahooSource:
    """The network boundary. Only this class imports ``yfinance``."""

    def __init__(self, timeout_s: float = YAHOO_TIMEOUT_S) -> None:
        self._timeout_s = timeout_s

    def history(self, ticker: str, start: date, end: date) -> RawHistory:
        try:
            import yfinance as yf
        except ImportError as exc:  # pragma: no cover - the [data] extra installs it
            raise ProviderError(
                "yfinance is not installed",
                provider=PROVIDER_NAME,
                hint="run: pip install 'sobres[data]'",
            ) from exc
        try:
            t = yf.Ticker(ticker)
            # yfinance's end is exclusive; the request is inclusive.
            try:
                frame = t.history(
                    start=start.isoformat(),
                    end=(end + timedelta(days=1)).isoformat(),
                    auto_adjust=False,
                    actions=False,
                    raise_errors=True,
                    timeout=self._timeout_s,
                )
            except yf.exceptions.YFPricesMissingError:
                # A holiday/weekend range may have no bars for a valid ticker.
                # Metadata must still establish the symbol and its currency;
                # network and other vendor exceptions remain provider errors.
                meta = dict(t.get_history_metadata() or {})
                if not meta.get("currency"):
                    raise
                frame = pd.DataFrame(
                    columns=list(FIELD_COLUMNS.values()), index=pd.DatetimeIndex([])
                )
            meta = dict(t.get_history_metadata() or {})
        except Exception as exc:
            raise ProviderError(
                f"{type(exc).__name__}: {exc}",
                provider=PROVIDER_NAME,
                hint="check the symbol and your network, or retry with --refresh later",
            ) from exc
        currency = meta.get("currency")
        return RawHistory(frame=frame, currency=currency, meta=meta)

    def fundamentals(self, ticker: str) -> dict[str, Any] | None:
        try:
            import yfinance as yf
        except ImportError as exc:  # pragma: no cover - the [data] extra installs it
            raise ProviderError(
                "yfinance is not installed",
                provider=PROVIDER_NAME,
                hint="run: pip install 'sobres[data]'",
            ) from exc
        try:
            info = dict(yf.Ticker(ticker).info or {})
        except Exception as exc:
            raise ProviderError(
                f"{type(exc).__name__}: {exc}",
                provider=PROVIDER_NAME,
                hint="check the symbol and your network, or retry later",
            ) from exc
        return info if info.get("quoteType") not in (None, "ETF", "MUTUALFUND", "INDEX") else None

    def dividends(self, ticker: str) -> dict[str, list[str]]:
        """Past ex-dates from ``Ticker.dividends``, the next declared one from
        ``Ticker.calendar["Ex-Dividend Date"]`` (0028 design 6)."""
        try:
            import yfinance as yf
        except ImportError as exc:  # pragma: no cover - the [data] extra installs it
            raise ProviderError(
                "yfinance is not installed",
                provider=PROVIDER_NAME,
                hint="run: pip install 'sobres[data]'",
            ) from exc
        try:
            t = yf.Ticker(ticker)
            series = t.dividends
            calendar = t.calendar or {}
        except Exception as exc:
            raise ProviderError(
                f"{type(exc).__name__}: {exc}",
                provider=PROVIDER_NAME,
                hint="check the symbol and your network, or retry later",
            ) from exc
        history = sorted({pd.Timestamp(i).date().isoformat() for i in series.index})
        found = calendar.get("Ex-Dividend Date") if isinstance(calendar, dict) else None
        declared = [found.isoformat()] if isinstance(found, date) else []
        return {"history": history, "declared": declared}


class YFinanceProvider:
    name = PROVIDER_NAME

    def __init__(
        self,
        source: YahooSource | None = None,
        cache: ObservationCache | None = None,
        *,
        implausible_move: float = DEFAULT_IMPLAUSIBLE_MOVE,
        refresh: bool = False,
        policy: RetryPolicy | None = None,
        pacer: Pacer | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._source: YahooSource = source if source is not None else LiveYahooSource()
        self._cache = cache
        self._implausible_move = implausible_move
        self._refresh = refresh
        self._policy = policy or RetryPolicy()
        self._pacer = pacer
        self._sleep = sleep
        self._refused: set[str] = set()
        self._log = get_logger("sobres.data.yfinance")

    @property
    def refused_symbols(self) -> frozenset[str]:
        """Symbols Yahoo still refused after the last attempt, for the rest of this run."""
        return frozenset(self._refused)

    def _call(self, symbol: str, fn: Callable[[], T]) -> T:
        """Run one vendor call under the shared retry policy and pacer (0022)."""
        try:
            return call_with_retry(
                fn,
                provider=self.name,
                policy=self._policy,
                classify=classify_yfinance,
                pacer=self._pacer,
                sleep=self._sleep,
            )
        except RetryExhausted as exc:
            self._refused.add(symbol.upper())
            self._log.warning("provider.refused", symbol=symbol, attempts=exc.attempts)
            raise RateLimitedError(
                f"Yahoo throttled or stalled the request for {symbol}: "
                f"{describe(exc.last)} after {exc.attempts} attempts, waited {exc.waited_s:.0f}s",
                provider=self.name,
                hint=THROTTLE_HINT,
            ) from exc

    def get_prices(
        self,
        tickers: Sequence[str],
        start: date,
        end: date | None = None,
        field: PriceField = "adj_close",
    ) -> pd.DataFrame:
        if field not in FIELD_COLUMNS:
            raise ValueError(f"unknown price field {field!r}")
        symbols = [t.upper() for t in tickers]
        last = end or date.today()
        dataset = f"prices_{field}"
        with span("provider.get_prices", {"provider": self.name, "symbols": len(symbols)}):
            if self._cache is None:
                frame = self._fetch(symbols, start, last, field)
                meta = dict(frame.attrs.get("series_meta", {}))
            else:
                frame = self._cache.get(
                    self.name,
                    dataset,
                    symbols,
                    start,
                    last,
                    lambda syms, s, e: self._fetch(syms, s, e, field),
                    refresh=self._refresh,
                )
                meta = dict(frame.attrs.get("series_meta", {}))
        frame.attrs["field"] = field
        frame.attrs["provider"] = self.name
        frame.attrs["return_kind"] = "total return" if field == "adj_close" else "price return"
        currencies = {s: str(meta.get(s, {}).get("currency", "")) for s in symbols}
        missing = [s for s, c in currencies.items() if not c]
        if missing:
            raise ProviderError(
                f"no currency metadata for {', '.join(missing)}",
                provider=self.name,
                hint="the tool will not guess a currency; try --refresh",
            )
        unique = set(currencies.values())
        frame.attrs["currency"] = next(iter(unique)) if len(unique) == 1 else currencies
        flags: list[dict[str, str]] = []
        for s in symbols:
            for flag in meta.get(s, {}).get("flags", []):
                if flag not in flags:
                    flags.append(flag)
        frame.attrs["flags"] = flags
        return frame

    def get_fundamentals(self, ticker: str) -> Fundamentals | None:
        """Current fundamentals, or None when the vendor has none for the symbol."""
        if ticker.upper() in self._refused:
            return None
        symbol = ticker.upper()
        if self._cache is not None and not self._refresh:
            cached = self._cache.get_document(self.name, FUNDAMENTALS_DATASET, symbol)
            if cached is not None:
                document = cached["document"]
                return None if document is None else Fundamentals(**document)
        with span("provider.get_fundamentals", {"provider": self.name, "symbol": ticker}):
            info = self._call(ticker, lambda: self._source.fundamentals(ticker))
        found = parse_fundamentals(ticker, info) if info else None
        if found is None:
            self._log.info("fundamentals.missing", symbol=ticker)
        if self._cache is not None:
            self._cache.put_document(
                self.name, FUNDAMENTALS_DATASET, symbol, None if found is None else found.as_dict()
            )
        return found

    def ex_dividends(self, ticker: str, start: date, end: date) -> DividendSchedule:
        """The ``DividendSource`` port: past ex-dates in ``[start, end]`` and every declared
        ex-date on or after ``start``, cached as a document for a day (0028 design 6)."""
        symbol = ticker.upper()
        document: dict[str, Any] | None = None
        if self._cache is not None and not self._refresh:
            cached = self._cache.get_document(self.name, DIVIDENDS_DATASET, symbol)
            if cached is not None and isinstance(cached["document"], dict):
                document = cached["document"]
        if document is None:
            with span("provider.ex_dividends", {"provider": self.name, "symbol": symbol}):
                document = dict(self._call(symbol, lambda: self._source.dividends(symbol)))
            if self._cache is not None:
                self._cache.put_document(self.name, DIVIDENDS_DATASET, symbol, document)
        return schedule_from(document, start, end)

    def _fetch(self, symbols: Sequence[str], start: date, end: date, field: str) -> pd.DataFrame:
        columns: dict[str, pd.Series] = {}
        series_meta: dict[str, dict[str, Any]] = {}
        for symbol in symbols:
            if symbol in self._refused:
                raise RateLimitedError(
                    f"{symbol} was rate limited earlier in this run",
                    provider=self.name,
                    hint="retry with --refresh later, or pass fewer tickers",
                )
            raw = self._call(symbol, partial(self._source.history, symbol, start, end))
            if raw.frame is None or raw.frame.empty:
                if not raw.currency:
                    raise ProviderError(
                        f"empty history without currency metadata for {symbol}",
                        provider=self.name,
                        hint="check the symbol and provider availability",
                    )
                major, _ = normalize_currency_code(raw.currency, symbol=symbol)
                columns[symbol] = pd.Series(dtype="float64", index=pd.DatetimeIndex([]))
                series_meta[symbol] = {
                    "currency": major,
                    "quoted_currency": str(raw.currency),
                }
                continue
            column = FIELD_COLUMNS[field]
            if column not in raw.frame.columns:
                raise ProviderError(
                    f"payload for {symbol} has no {column!r} column "
                    f"(got {list(raw.frame.columns)})",
                    provider=self.name,
                    hint="the vendor's shape changed; re-record the fixture and update the parser",
                )
            values = raw.frame[column].astype("float64")
            major, divisor = normalize_currency_code(raw.currency, symbol=symbol)
            if divisor != 1 and field != "volume":
                values = values / divisor
            values.index = pd.DatetimeIndex(values.index)
            if values.index.tz is not None:
                values.index = values.index.tz_localize(None)
            values.index = values.index.normalize()
            values = values[~values.index.duplicated(keep="last")].sort_index()
            columns[symbol] = values
            last_quote = values.dropna().index.max()
            info: dict[str, Any] = {
                "currency": major,
                "quoted_currency": str(raw.currency),
                "last_quote": None if pd.isna(last_quote) else str(last_quote.date()),
            }
            if not pd.isna(last_quote) and end - last_quote.date() > timedelta(days=14):
                info["delisted"] = True
                info["reason"] = str(raw.meta.get("reason") or "no quotes after last_quote")
            if raw.meta.get("synthetic"):
                info["synthetic"] = True
                info["flags"] = [
                    {
                        "symbol": symbol,
                        "date": "",
                        "kind": "synthetic",
                        "detail": "synthetic fixture series, not a recording",
                    }
                ]
            if {"Adj Close", "Close"} <= set(raw.frame.columns):
                adj = raw.frame["Adj Close"].astype("float64")
                cls = raw.frame["Close"].astype("float64")
                adj.index = values.index[: len(adj)] if len(adj) == len(values) else adj.index
                cls.index = adj.index
                info["flags"] = [
                    *info.get("flags", []),
                    *check_adjustment_consistency(adj, cls, symbol),
                ]
            series_meta[symbol] = info
        frame = canonical_frame(pd.DataFrame(columns), symbols)
        frame.attrs["provider"] = self.name
        frame = validate_price_frame(
            frame,
            implausible_move=self._implausible_move,
            allow_nonpositive=(field == "volume"),
        )
        for flag in frame.attrs.get("flags", []):
            self._log.warning("data.quality", **flag)
            series_meta.setdefault(flag["symbol"], {}).setdefault("flags", []).append(flag)
        frame.attrs["series_meta"] = series_meta
        return frame


def parse_fundamentals(symbol: str, info: dict[str, Any]) -> Fundamentals:
    """Pick the documented keys out of the vendor's ``info`` document; absent keys stay None."""

    def num(key: str) -> float | None:
        value = info.get(key)
        return float(value) if isinstance(value, int | float) and value == value else None

    return Fundamentals(
        symbol=symbol.upper(),
        name=info.get("longName") or info.get("shortName"),
        sector=info.get("sector"),
        market_cap=num("marketCap"),
        pe_ratio=num("trailingPE"),
        price_to_book=num("priceToBook"),
        dividend_yield=num("dividendYield"),
        currency=info.get("currency"),
        exchange=info.get("exchange"),
        exchange_name=info.get("fullExchangeName"),
    )

"""Massive adapters for the options and earnings ports (0018 A2, OD2, OD3, OD9, OD10, OD12).

Massive's field names, symbology, pagination and status codes stop here. Callers see
the owned models from ``sobres.core.options.models`` and the provenance wrappers from
``base``.

What each read costs and where it comes from:

* Contracts: ``GET /v3/reference/options/contracts`` (one page per request, ``next_url``
  followed up to ``MAX_PAGES``). An expiry window and strike band from the caller go on
  the request as ``expiration_date.gte/lte`` and ``strike_price.gte/lte``, so a large
  chain is read near the money only (0025). Reference:
  https://massive.com/docs/rest/options/contracts
* Close NBBO: ``GET /v3/quotes/{options_ticker}`` asking for the last quote at or before
  16:00 America/New_York on the session: one request per contract, ``next_url`` never
  followed (0025). Massive serves tick-level quotes, so the adapter
  declares ``eod_quotes="aggregated"`` and every observation carries the requests it took
  (OD12). Flat Files are the cheaper path for a bulk backfill and belong to the import
  slice, not this adapter.
* Intraday (0031): ``quote_at`` asks ``/v3/quotes/{options_ticker}`` for the last NBBO at
  or before a time of day, and only when there is none ``/v3/trades/{options_ticker}`` for
  the last trade at or before it: one or two requests per contract. A current time reads
  the latest quote the plan's feed allows. Reference:
  https://massive.com/docs/rest/options/trades-quotes
* Open interest, IV and Greeks: ``GET /v3/snapshot/options/{underlying}/{contract}``. The
  snapshot describes the latest session only, so asking for an older session is refused as
  unavailable (OD10): a current value never stands in for a historical one.
* The underlying's close is not a Massive read here. The design keeps stock prices on the
  keyless yfinance provider, so the caller injects ``underlying_close``.
* Earnings: ``GET /benzinga/v1/earnings`` (Benzinga Earnings add-on). Reference:
  https://massive.com/docs/rest/partners/benzinga/earnings

Errors: 401 is a configuration error (bad key), 403 is an entitlement error (the key is
fine, the dataset is not on the plan), 429 is retried a bounded number of times, and 5xx,
timeouts and unparseable bodies are provider errors. The key travels in an
``Authorization: Bearer`` header and never appears in a URL or a message.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from datetime import time as dtime
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from sobres.core.errors import ConfigurationError, ProviderError
from sobres.core.options.calendar import nyse_calendar
from sobres.core.options.models import EarningsEventVersion, OptionContract, OptionQuote
from sobres.data.massive import BASE_URL, OBTAIN_URL
from sobres.data.options.base import (
    CapabilityUnavailableError,
    Checkpoint,
    EarningsCapabilities,
    EntitlementError,
    OptionsCapabilities,
    Provenance,
    QuoteBatch,
    QuoteObservation,
    RequestBudget,
    content_hash,
)
from sobres.data.ratelimit import (
    RetryExhausted,
    RetryPolicy,
    call_with_retry,
    classify_http,
    describe,
)

NEW_YORK = ZoneInfo("America/New_York")
MARKET_CLOSE = dtime(16, 0)
TIMEOUT_S = 15.0
MAX_PAGES = 20
PAGE_LIMIT = 1000
"""Rows per page for contracts, the reference endpoint's documented maximum."""
EARNINGS_PAGE_LIMIT = 10_000
"""Rows per page for the earnings calendar (endpoint maximum 50,000; 10k keeps a page small)."""
TICKER_CHUNK = 50
"""Most tickers in one ``ticker.any_of`` request (about 300 characters of query string)."""
OPTIONS_PROVIDER = "massive"
EARNINGS_PROVIDER = "massive-benzinga"
OPTIONS_ENTITLEMENT = "massive-options-advanced"
EARNINGS_ENTITLEMENT = "massive-benzinga-earnings"

_OCC = re.compile(r"^O:(?P<underlying>[A-Z.]+)\d{6}[CP]\d{8}$")
_RIGHTS: dict[str, str] = {"call": "C", "put": "P"}

Clock = Callable[[], datetime]
Sleep = Callable[[float], None]
UnderlyingClose = Callable[[str, date], float]


class _BudgetExhaustedError(Exception):
    """Internal: the next request would exceed the budget."""


def _now() -> datetime:
    return datetime.now(UTC)


def _underlying_of(contract_id: str) -> str:
    match = _OCC.match(contract_id)
    if match is None:
        raise ProviderError(
            f"unrecognized options ticker {contract_id!r}",
            provider=OPTIONS_PROVIDER,
            hint="Massive options tickers look like O:XYZ261120C00105000",
        )
    return match.group("underlying")


class _MassiveClient:
    """One authenticated read path with the status-code translation shared by both adapters."""

    def __init__(
        self,
        api_key: str,
        *,
        provider: str,
        client: httpx.Client | None = None,
        sleep: Sleep = time.sleep,
        policy: RetryPolicy | None = None,
    ) -> None:
        if not api_key:
            raise ConfigurationError(
                "massive_api_key is not set",
                hint=f"sobres init  (obtain: {OBTAIN_URL})",
            )
        self._key = api_key
        self._provider = provider
        self._http = client or httpx.Client(timeout=TIMEOUT_S)
        self._sleep = sleep
        self._policy = policy or RetryPolicy()

    def get(
        self,
        url: str,
        params: Mapping[str, Any] | None,
        *,
        dataset: str,
        entitlement_hint: str,
        budget: RequestBudget,
    ) -> dict[str, Any]:
        """One JSON read. Every attempt, retries included, is spent from ``budget``."""

        def spend(_attempt: int) -> None:
            if not budget.can_spend(1):
                raise _BudgetExhaustedError
            budget.spend(1)

        def fetch() -> httpx.Response:
            try:
                return self._http.get(
                    url if url.startswith("http") else f"{BASE_URL}{url}",
                    params=params,
                    headers={"Authorization": f"Bearer {self._key}"},
                )
            except httpx.HTTPError as exc:
                raise ProviderError(
                    f"could not reach Massive ({type(exc).__name__})",
                    provider=self._provider,
                    hint="check the network and retry",
                ) from exc

        try:
            response = call_with_retry(
                fetch,
                provider=self._provider,
                policy=self._policy,
                classify=classify_http,
                sleep=self._sleep,
                on_attempt=spend,
            )
        except RetryExhausted as exc:
            raise ProviderError(
                f"{dataset} throttled ({describe(exc.last)}) on {exc.attempts} attempts, "
                f"waited {exc.waited_s:.0f}s",
                provider=self._provider,
                hint="lower options_request_budget, pass fewer tickers, or retry later",
            ) from exc
        return self._decode(response, dataset, entitlement_hint)

    def _decode(
        self, response: httpx.Response, dataset: str, entitlement_hint: str
    ) -> dict[str, Any]:
        status = response.status_code
        if status == 401:
            raise ConfigurationError(
                "Massive rejected the key (HTTP 401)",
                hint=f"re-enter it: sobres init  (obtain: {OBTAIN_URL})",
            )
        if status == 403:
            raise EntitlementError(self._provider, dataset, hint=entitlement_hint)
        if status >= 400:
            raise ProviderError(
                f"{dataset} request failed (HTTP {status})",
                provider=self._provider,
                hint="retry later; if it persists, run: sobres doctor --network",
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderError(
                f"{dataset} response was not JSON", provider=self._provider
            ) from exc
        if not isinstance(body, dict):
            raise ProviderError(
                f"{dataset} response had an unexpected shape", provider=self._provider
            )
        return body

    def pages(
        self,
        path: str,
        params: Mapping[str, Any],
        *,
        dataset: str,
        entitlement_hint: str,
        budget: RequestBudget,
        max_pages: int = MAX_PAGES,
        describe: Callable[[], str] | None = None,
        narrow_hint: str = "narrow the window or the underlying",
    ) -> list[dict[str, Any]]:
        """Every ``results`` row across ``next_url`` pages, bounded by ``max_pages``.

        The guard's message names the rows and pages fetched and, through ``describe``, the
        window and filter that were asked for, so the caller knows what to narrow.
        """
        rows: list[dict[str, Any]] = []
        url: str = path
        query: Mapping[str, Any] | None = params
        for _ in range(max_pages):
            body = self.get(
                url, query, dataset=dataset, entitlement_hint=entitlement_hint, budget=budget
            )
            rows.extend(body.get("results") or [])
            next_url = body.get("next_url")
            if not next_url:
                return rows
            url, query = str(next_url), None
        asked = f"\n  {describe()}" if describe is not None else ""
        raise ProviderError(
            f"{dataset} stopped after {len(rows):,} rows over {max_pages} pages{asked}",
            provider=self._provider,
            hint=narrow_hint,
        )


def _close_ns(session: date) -> int:
    close = nyse_calendar([session.year]).close_at(session)
    return int(close.timestamp()) * 1_000_000_000


class MassiveOptionsSource:
    """``OptionsDataSource`` over Massive Options Advanced (quotes, reference, snapshot)."""

    name = OPTIONS_PROVIDER
    _upgrade = (
        "quotes need Massive Options Advanced (https://massive.com/pricing?product=options); "
        "cheaper tiers have no NBBO history"
    )

    def __init__(
        self,
        api_key: str,
        *,
        underlying_close: UnderlyingClose,
        client: httpx.Client | None = None,
        clock: Clock = _now,
        sleep: Sleep = time.sleep,
        policy: RetryPolicy | None = None,
    ) -> None:
        self._api = _MassiveClient(
            api_key, provider=self.name, client=client, sleep=sleep, policy=policy
        )
        self._underlying_close = underlying_close
        self._clock = clock
        self._caps = OptionsCapabilities(name=self.name, eod_quotes="aggregated", intraday=True)

    @property
    def capabilities(self) -> OptionsCapabilities:
        return self._caps

    def contracts(
        self,
        underlying_id: str,
        as_of: date,
        *,
        expiry_from: date | None = None,
        expiry_to: date | None = None,
        strike_min: float | None = None,
        strike_max: float | None = None,
    ) -> list[OptionContract]:
        """Contracts listed on ``as_of``; a past date also reads the expired set.

        The bounds are sent as request filters, never applied after a full read.
        """
        found: dict[str, OptionContract] = {}
        views = ("false", "true") if as_of < self._clock().date() else ("false",)
        bounds: dict[str, Any] = {
            key: value
            for key, value in (
                ("expiration_date.gte", None if expiry_from is None else expiry_from.isoformat()),
                ("expiration_date.lte", None if expiry_to is None else expiry_to.isoformat()),
                ("strike_price.gte", strike_min),
                ("strike_price.lte", strike_max),
            )
            if value is not None
        }
        for expired in views:
            rows = self._api.pages(
                "/v3/reference/options/contracts",
                {
                    "underlying_ticker": underlying_id,
                    "as_of": as_of.isoformat(),
                    "expired": expired,
                    "limit": PAGE_LIMIT,
                    **bounds,
                },
                dataset="options contracts",
                entitlement_hint=self._upgrade,
                budget=RequestBudget(),
                describe=partial(_contract_text, underlying_id, as_of, bounds),
                narrow_hint="narrow the expiry window or the strike band",
            )
            for row in rows:
                contract = _contract(row)
                found.setdefault(contract.vendor_id, contract)
        return sorted(found.values(), key=lambda c: (c.expiry, c.right, c.strike))

    def eod_quotes(
        self, contract_ids: Sequence[str], session: date, budget: RequestBudget
    ) -> QuoteBatch:
        """The last NBBO at or before the 16:00 New York close, one request per contract.

        A contract with no quote that session yields no observation (its request is
        still spent); callers find the gap as ``contract_ids`` minus the observations.
        """
        self._caps.require("eod_quotes")
        done: list[QuoteObservation] = []
        spent = 0
        close_ns = _close_ns(session)
        for index, cid in enumerate(contract_ids):
            before = budget.spent
            try:
                # One request: the newest quote is the first row; ``next_url`` only
                # leads to older quotes, so it is never followed (#167).
                body = self._api.get(
                    f"/v3/quotes/{cid}",
                    {"timestamp.lte": close_ns, "order": "desc", "limit": 1},
                    dataset="options quotes",
                    entitlement_hint=self._upgrade,
                    budget=budget,
                )
                rows = (body.get("results") or [])[:1]
            except _BudgetExhaustedError:
                spent += budget.spent - before
                return QuoteBatch(
                    tuple(done),
                    spent,
                    Checkpoint(
                        covered=tuple(contract_ids[:index]),
                        remaining=tuple(contract_ids[index:]),
                        reason=budget.exhausted_reason,
                    ),
                )
            cost = budget.spent - before
            spent += cost
            if rows:
                done.append(self._observation(cid, session, rows[0], cost))
        return QuoteBatch(tuple(done), spent)

    def quote_at(
        self, contract_ids: Sequence[str], at: datetime, budget: RequestBudget
    ) -> QuoteBatch:
        """The NBBO at or before ``at``, else the last trade at or before it (0031 MX17)."""
        self._caps.require("intraday")
        done: list[QuoteObservation] = []
        spent = 0
        at_ns = int(at.timestamp() * 1e9)
        session = at.astimezone(NEW_YORK).date()
        query = {"timestamp.lte": at_ns, "order": "desc", "limit": 1}
        for index, cid in enumerate(contract_ids):
            before = budget.spent
            try:
                body = self._api.get(
                    f"/v3/quotes/{cid}",
                    query,
                    dataset="options quotes",
                    entitlement_hint=self._upgrade,
                    budget=budget,
                )
                quotes = (body.get("results") or [])[:1]
                trades: list[Any] = []
                if not quotes:
                    body = self._api.get(
                        f"/v3/trades/{cid}",
                        query,
                        dataset="options trades",
                        entitlement_hint=self._upgrade,
                        budget=budget,
                    )
                    trades = (body.get("results") or [])[:1]
            except _BudgetExhaustedError:
                spent += budget.spent - before
                return QuoteBatch(
                    tuple(done),
                    spent,
                    Checkpoint(
                        covered=tuple(contract_ids[:index]),
                        remaining=tuple(contract_ids[index:]),
                        reason=budget.exhausted_reason,
                    ),
                )
            cost = budget.spent - before
            spent += cost
            if quotes:
                done.append(self._observation(cid, session, quotes[0], cost, live=True))
            elif trades:
                done.append(self._trade_observation(cid, session, trades[0], cost))
        return QuoteBatch(tuple(done), spent)

    def _underlying(self, cid: str, session: date, live: bool) -> float:
        """The underlying's close; NaN for a live read whose session has not closed yet."""
        try:
            return float(self._underlying_close(_underlying_of(cid), session))
        except Exception:  # a missing close never blocks an intraday quote
            if live:
                return float("nan")
            raise

    def _trade_observation(
        self, cid: str, session: date, row: Mapping[str, Any], cost: int
    ) -> QuoteObservation:
        try:
            traded_at = datetime.fromtimestamp(int(row["sip_timestamp"]) / 1e9, tz=UTC)
            price = float(row["price"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError(
                f"trade for {cid} is missing a required field",
                provider=self.name,
                hint="the payload shape changed; run the network probes to confirm",
            ) from exc
        fetched = self._clock()
        quote = OptionQuote(
            cid,
            session,
            price,
            price,
            0,
            0,
            self._underlying(cid, session, live=True),
            traded_at,
            fetched,
            source=self.name,
        )
        digest = content_hash(cid, session, price, traded_at)
        provenance = Provenance(self.name, "options-trades", OPTIONS_ENTITLEMENT, fetched, digest)
        return QuoteObservation(quote, provenance, requests_spent=cost, source="last_trade")

    def _observation(
        self, cid: str, session: date, row: Mapping[str, Any], cost: int, *, live: bool = False
    ) -> QuoteObservation:
        try:
            quoted_at = datetime.fromtimestamp(int(row["sip_timestamp"]) / 1e9, tz=UTC)
            bid, ask = float(row["bid_price"]), float(row["ask_price"])
            sizes = int(row["bid_size"]), int(row["ask_size"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError(
                f"quote for {cid} is missing a required field",
                provider=self.name,
                hint="the payload shape changed; run the network probes to confirm",
            ) from exc
        fetched = self._clock()
        quote = OptionQuote(
            cid,
            session,
            bid,
            ask,
            sizes[0],
            sizes[1],
            self._underlying(cid, session, live),
            quoted_at,
            fetched,
            source=self.name,
        )
        digest = content_hash(cid, session, bid, ask, sizes, quoted_at)
        provenance = Provenance(self.name, "options-quotes", OPTIONS_ENTITLEMENT, fetched, digest)
        return QuoteObservation(quote, provenance, requests_spent=cost)

    def snapshot(self, contract_id: str) -> ContractSnapshot:
        """Latest-session open interest, IV and delta for one contract."""
        underlying = _underlying_of(contract_id)
        body = self._api.get(
            f"/v3/snapshot/options/{underlying}/{contract_id}",
            None,
            dataset="options snapshot",
            entitlement_hint=self._upgrade,
            budget=RequestBudget(),
        )
        row = body.get("results")
        if not isinstance(row, dict):
            raise ProviderError(f"no snapshot for {contract_id}", provider=self.name)
        try:
            as_of = datetime.fromtimestamp(int(row["day"]["last_updated"]) / 1e9, tz=UTC)
            open_interest = int(row["open_interest"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError(
                f"snapshot for {contract_id} is missing a required field", provider=self.name
            ) from exc
        greeks = row.get("greeks") or {}
        return ContractSnapshot(
            contract_id=contract_id,
            session=as_of.astimezone(NEW_YORK).date(),
            open_interest=open_interest,
            iv=_opt_float(row.get("implied_volatility")),
            delta=_opt_float(greeks.get("delta")),
        )

    def open_interest(self, contract_ids: Sequence[str], session: date) -> dict[str, int]:
        self._caps.require("open_interest")
        out: dict[str, int] = {}
        for cid in contract_ids:
            snap = self.snapshot(cid)
            if snap.session != session:
                raise CapabilityUnavailableError(
                    self.name,
                    "open_interest",
                    reason=(
                        f"the snapshot covers {snap.session}, not {session}; "
                        "use Flat Files for history"
                    ),
                )
            out[cid] = snap.open_interest
        return out


@dataclass(frozen=True)
class ContractSnapshot:
    """Vendor values for the latest session only; never a historical substitute (OD10)."""

    contract_id: str
    session: date
    open_interest: int
    iv: float | None
    delta: float | None


def _contract_text(underlying: str, as_of: date, bounds: Mapping[str, Any]) -> str:
    asked = ", ".join(f"{k}={v}" for k, v in bounds.items()) or "no expiry or strike bounds"
    return f"{underlying} as of {as_of.isoformat()}, {asked}"


def _opt_float(value: object) -> float | None:
    return None if value is None else float(value)  # type: ignore[arg-type]


def _contract(row: Mapping[str, Any]) -> OptionContract:
    try:
        shares = row.get("shares_per_contract")
        return OptionContract(
            vendor_id=str(row["ticker"]),
            underlying_id=str(row["underlying_ticker"]),
            expiry=date.fromisoformat(str(row["expiration_date"])),
            right=_RIGHTS[str(row["contract_type"]).lower()],  # type: ignore[arg-type]
            strike=float(row["strike_price"]),
            multiplier=None if shares is None else int(shares),
            deliverable="100 shares" if shares in (None, 100) else f"{shares} shares",
            exercise_style=str(row.get("exercise_style") or "american").lower(),
        )
    except (KeyError, ValueError) as exc:
        raise ProviderError(
            f"contract row is missing or has an unknown field ({exc})",
            provider=OPTIONS_PROVIDER,
            hint="the payload shape changed; run the network probes to confirm",
        ) from exc


class MassiveBenzingaEarnings:
    """``EarningsCalendarSource`` over the Benzinga Earnings add-on (OD2, OD10).

    Each row Massive returns is one vintage of an event. Versions are numbered per
    ``(ticker, fiscal year, fiscal period)`` in ``last_updated`` order, and
    ``available_at`` is the row's ``last_updated``: replay may use a version no
    earlier than the vendor says it existed. Whether a given plan returns superseded
    rows is a live question the network probe answers; this adapter keeps whatever
    the feed returns and never collapses it. ``time`` is New York wall-clock; a row
    without one is stored at the 16:00 close and flagged ``time_uncertain``.
    """

    name = EARNINGS_PROVIDER
    _hint = (
        "subscribe to the Benzinga Earnings add-on at https://massive.com/partners/benzinga; "
        "the key itself is valid"
    )

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.Client | None = None,
        clock: Clock = _now,
        sleep: Sleep = time.sleep,
        policy: RetryPolicy | None = None,
    ) -> None:
        self._api = _MassiveClient(
            api_key, provider=self.name, client=client, sleep=sleep, policy=policy
        )
        self._clock = clock
        self._caps = EarningsCapabilities(name=self.name, revisions=True, point_in_time=True)

    @property
    def capabilities(self) -> EarningsCapabilities:
        return self._caps

    def events(
        self, start: date, end: date, *, tickers: Sequence[str] | None = None
    ) -> list[EarningsEventVersion]:
        base = {
            "date.gte": start.isoformat(),
            "date.lte": end.isoformat(),
            "limit": EARNINGS_PAGE_LIMIT,
            "sort": "date.asc",  # stable page boundaries; the default shifts while rows update
        }
        # Chunk by ticker, never by date, so every version of an event lands in one chunk.
        chunks: list[list[str] | None] = (
            [None] if tickers is None else _chunks(sorted(set(tickers)), TICKER_CHUNK)
        )
        rows: list[dict[str, Any]] = []
        for chunk in chunks:
            params = base if chunk is None else {**base, "ticker.any_of": ",".join(chunk)}
            rows.extend(
                self._api.pages(
                    "/benzinga/v1/earnings",
                    params,
                    dataset="earnings calendar",
                    entitlement_hint=self._hint,
                    budget=RequestBudget(),
                    describe=partial(_window_text, start, end, chunk),
                    narrow_hint=(
                        "narrow with --horizon-days, --from/--to or --tickers; "
                        "or raise SOBRES_OPTIONS_REQUEST_BUDGET"
                    ),
                )
            )
        observed = self._clock()
        parsed = [_earnings_row(r, observed) for r in rows]
        parsed.sort(key=lambda p: (p[0], p[1].available_at))
        counters: dict[tuple[str, str], int] = {}
        out: list[EarningsEventVersion] = []
        for key, event in parsed:
            counters[key] = counters.get(key, 0) + 1
            out.append(replace(event, version=counters[key]))
        return out


def _chunks(names: list[str], size: int) -> list[list[str] | None]:
    return [names[i : i + size] for i in range(0, len(names), size)]


def _window_text(start: date, end: date, chunk: list[str] | None) -> str:
    who = "all tickers" if chunk is None else f"{len(chunk)} tickers"
    return f"window {start.isoformat()}..{end.isoformat()}, {who}"


def _earnings_row(
    row: Mapping[str, Any], observed: datetime
) -> tuple[tuple[str, str], EarningsEventVersion]:
    try:
        ticker = str(row["ticker"])
        quarter = f"{int(row['fiscal_year'])}{str(row['fiscal_period']).upper()}"
        day = date.fromisoformat(str(row["date"]))
        raw_time = row.get("time")
        clock = dtime.fromisoformat(str(raw_time)) if raw_time else MARKET_CLOSE
        updated = datetime.fromisoformat(str(row["last_updated"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderError(
            f"earnings row is missing or has an unparseable field ({exc})",
            provider=EARNINGS_PROVIDER,
            hint="the payload shape changed; run the network probes to confirm",
        ) from exc
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    release = datetime.combine(day, clock, tzinfo=NEW_YORK).astimezone(UTC)
    status = {"confirmed": "confirmed", "projected": "estimated"}.get(
        str(row.get("date_status", "")).lower(), "unknown"
    )
    event = EarningsEventVersion(
        security_id=ticker,
        fiscal_quarter=quarter,
        version=1,
        release_at=release,
        session="BMO" if clock < dtime(12, 0) else "AMC",
        status=status,  # type: ignore[arg-type]
        source_url=f"{BASE_URL}/benzinga/v1/earnings",
        published_at=updated,
        observed_at=observed,
        available_at=updated,
        time_uncertain=not raw_time,
    )
    return (ticker, quarter), event

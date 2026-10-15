"""Options and earnings ports: the shared conformance suite over every adapter.

Scenarios: OD3 Imported data and provider failure; OD9 Provider individuality
stays in its adapter; OD12 EOD quotes by aggregation are labelled and budgeted.
The in-memory adapters prove the suite; vendor adapters are added to the tables
below in later slices.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any, ClassVar

import httpx
import pytest

from sobres.core.errors import ConfigurationError, ProviderError, UsageError
from sobres.data.options.base import (
    CapabilityUnavailableError,
    EarningsCalendarSource,
    EntitlementError,
    OptionsCapabilities,
    OptionsDataSource,
    RequestBudget,
)
from sobres.data.options.massive import MassiveBenzingaEarnings, MassiveOptionsSource
from sobres.data.options.registry import (
    EARNINGS_BUILDERS,
    OPTIONS_BUILDERS,
    build_earnings_source,
    build_options_source,
)
from sobres.data.ratelimit import RetryPolicy
from sobres.settings import get_setting
from tests.data.massive_transport import (
    KEY,
    NOW,
    MassiveFixtureServer,
    underlying_close,
)
from tests.data.options_conformance import (
    EarningsConformance,
    EarningsTickerFilterConformance,
    OptionsConformance,
)
from tests.data.options_fake import FakeEarningsSource, FakeOptionsSource

# One entry per adapter; adding a vendor means adding here and nothing else in the suite.
OPTIONS_ADAPTERS: dict[str, Any] = {
    "fake-native": lambda: FakeOptionsSource(),
    "fake-aggregated": lambda: FakeOptionsSource(eod_quotes="aggregated"),
    "fake-no-open-interest": lambda: FakeOptionsSource(open_interest=False),
    "fake-no-intraday": lambda: FakeOptionsSource(intraday=False),
    "massive": lambda: _massive_options(),
}
EARNINGS_ADAPTERS: dict[str, Any] = {
    "fake-earnings": lambda: FakeEarningsSource(),
    "massive-benzinga": lambda: _massive_earnings(),
}


NO_JITTER = RetryPolicy(jitter="none")


def _massive_options(
    server: MassiveFixtureServer | None = None, sleep: Any = lambda _s: None
) -> MassiveOptionsSource:
    server = server or MassiveFixtureServer()
    return MassiveOptionsSource(
        KEY,
        underlying_close=underlying_close,
        client=server.client(),
        clock=lambda: NOW,
        sleep=sleep,
        policy=NO_JITTER,
    )


def _massive_earnings(
    server: MassiveFixtureServer | None = None, sleep: Any = lambda _s: None
) -> MassiveBenzingaEarnings:
    server = server or MassiveFixtureServer()
    return MassiveBenzingaEarnings(KEY, client=server.client(), clock=lambda: NOW, sleep=sleep)


@pytest.fixture(params=sorted(OPTIONS_ADAPTERS))
def options_source(request: pytest.FixtureRequest) -> Iterator[OptionsDataSource]:
    yield OPTIONS_ADAPTERS[request.param]()


@pytest.fixture(params=sorted(EARNINGS_ADAPTERS))
def earnings_source(request: pytest.FixtureRequest) -> Iterator[EarningsCalendarSource]:
    yield EARNINGS_ADAPTERS[request.param]()


class TestOptionsConformance(OptionsConformance):
    pass


class TestEarningsConformance(EarningsConformance, EarningsTickerFilterConformance):
    pass


def test_od12_aggregated_budget_stops_with_the_events_covered() -> None:
    """OD12 EOD quotes by aggregation are labelled and budgeted: three requests per
    contract, a budget of four covers one contract and names the two left."""
    source = FakeOptionsSource(eod_quotes="aggregated")
    ids = [c.vendor_id for c in source.contracts("XYZ", date(2026, 10, 20))]
    batch = source.eod_quotes(ids, date(2026, 10, 20), RequestBudget(limit=4))
    assert source.capabilities.eod_quotes == "aggregated"
    assert batch.requests_spent == 3 and len(batch.observations) == 1
    assert batch.checkpoint is not None
    assert batch.checkpoint.covered == (ids[0],) and batch.checkpoint.remaining == tuple(ids[1:])


def test_od9_unavailable_input_is_never_emulated() -> None:
    """OD9 Provider individuality stays in its adapter: a declared gap raises."""
    caps = OptionsCapabilities("v", eod_quotes="unavailable")
    assert not caps.supports("eod_quotes")
    with pytest.raises(CapabilityUnavailableError) as exc:
        caps.require("eod_quotes")
    assert isinstance(exc.value, ProviderError) and exc.value.capability == "eod_quotes"


def test_od3_entitlement_failure_is_actionable_configuration_error() -> None:
    """OD3 Imported data and provider failure: a denied dataset names itself and the fix."""
    err = EntitlementError("massive", "options quotes", hint="upgrade to Options Advanced")
    assert isinstance(err, ConfigurationError) and err.exit_code == 3
    assert "options quotes" in str(err) and "upgrade" in str(err)


class TestMassive:
    """The Massive options adapter over the synthetic fixtures."""

    ids: ClassVar[list[str]] = [
        "O:XYZ261120C00105000",
        "O:XYZ261120P00095000",
        "O:XYZ261218C00110000",
    ]

    def test_contracts_follow_pages_and_map_to_owned_models(self) -> None:
        server = MassiveFixtureServer()
        found = _massive_options(server).contracts("XYZ", date(2026, 10, 20))
        assert [c.vendor_id for c in found] == self.ids
        assert [(c.right, c.strike, c.multiplier) for c in found] == [
            ("C", 105.0, 100),
            ("P", 95.0, 100),
            ("C", 110.0, 100),
        ]
        expired = [r.url.params.get("expired") for r in server.requests]
        assert expired == ["false", None, "true"]  # page 1, page 2 via next_url, expired set

    def test_key_is_a_bearer_header_never_in_the_url(self) -> None:
        server = MassiveFixtureServer()
        _massive_options(server).contracts("XYZ", date(2026, 10, 20))
        assert all(r.headers["Authorization"] == f"Bearer {KEY}" for r in server.requests)
        assert all(KEY not in str(r.url) for r in server.requests)

    def test_close_nbbo_asks_for_the_last_quote_at_the_1600_new_york_close(self) -> None:
        server = MassiveFixtureServer()
        batch = _massive_options(server).eod_quotes(
            self.ids[:1], date(2026, 10, 20), RequestBudget()
        )
        request = server.requests[0]
        # 16:00 EDT on 2026-10-20 is 20:00 UTC, 1792526400 seconds since the epoch.
        assert request.url.params["timestamp.lte"] == str(1792526400 * 10**9)
        assert request.url.params["order"] == "desc" and request.url.params["limit"] == "1"
        quote = batch.observations[0].quote
        assert (quote.bid, quote.ask, quote.bid_size, quote.ask_size) == (1.0, 1.05, 10, 12)
        assert quote.underlying_price == 101.3 and quote.quoted_at.hour == 19

    def test_open_interest_and_greeks_come_from_the_latest_snapshot(self) -> None:
        source = _massive_options()
        assert source.open_interest(self.ids, date(2026, 10, 20)) == dict.fromkeys(self.ids, 500)
        snap = source.snapshot(self.ids[0])
        assert (snap.iv, snap.delta, snap.session) == (0.62, 0.51, date(2026, 10, 20))

    def test_an_older_session_is_refused_not_answered_from_the_snapshot(self) -> None:
        with pytest.raises(CapabilityUnavailableError) as exc:
            _massive_options().open_interest(self.ids[:1], date(2026, 9, 1))
        assert "Flat Files" in str(exc.value)

    def test_a_missing_key_is_a_configuration_error(self) -> None:
        with pytest.raises(ConfigurationError):
            MassiveOptionsSource("", underlying_close=underlying_close)

    def test_401_is_configuration_403_is_entitlement(self) -> None:
        bad_key = MassiveFixtureServer(fail={"/v3/reference": [401]})
        with pytest.raises(ConfigurationError) as auth:
            _massive_options(bad_key).contracts("XYZ", date(2026, 10, 20))
        assert not isinstance(auth.value, EntitlementError) and "401" in str(auth.value)
        denied = MassiveFixtureServer(fail={"/v3/quotes": [403]})
        with pytest.raises(EntitlementError) as ent:
            _massive_options(denied).eod_quotes(self.ids[:1], date(2026, 10, 20), RequestBudget())
        assert "options quotes" in str(ent.value) and "Options Advanced" in str(ent.value)
        assert KEY not in str(auth.value) and KEY not in str(ent.value)

    def test_429_retries_are_bounded_and_spend_the_budget(self) -> None:
        waits: list[float] = []
        server = MassiveFixtureServer(fail={"/v3/quotes": [429, 200]})
        budget = RequestBudget()
        batch = _massive_options(server, waits.append).eod_quotes(
            self.ids[:1], date(2026, 10, 20), budget
        )
        assert len(batch.observations) == 1 and batch.requests_spent == 2 == budget.spent
        assert waits == [1.0]
        always = MassiveFixtureServer(fail={"/v3/quotes": [429] * 5})
        with pytest.raises(ProviderError) as exc:
            _massive_options(always, waits.append).eod_quotes(
                self.ids[:1], date(2026, 10, 20), RequestBudget()
            )
        # 0022: five attempts in all, waits 1, 2, 4, 8 s, named in the message
        assert "429" in str(exc.value) and "5 attempts" in str(exc.value)
        assert len(always.requests) == 5 and waits[1:] == [1.0, 2.0, 4.0, 8.0]

    def test_rt3_a_read_timeout_is_retried_and_spends_the_budget(self) -> None:
        """Scenario: RT3 Massive timeouts are retried like a 429."""
        from tests.data.massive_transport import TIMEOUT

        waits: list[float] = []
        server = MassiveFixtureServer(fail={"/v3/quotes": [TIMEOUT, TIMEOUT, 200]})
        budget = RequestBudget()
        batch = _massive_options(server, waits.append).eod_quotes(
            self.ids[:1], date(2026, 10, 20), budget
        )
        assert len(batch.observations) == 1 and budget.spent == 3
        assert waits == [1.0, 2.0]
        always = MassiveFixtureServer(fail={"/v3/quotes": [TIMEOUT] * 5})
        with pytest.raises(ProviderError) as exc:
            _massive_options(always, waits.append).eod_quotes(
                self.ids[:1], date(2026, 10, 20), RequestBudget()
            )
        assert "timeout (ReadTimeout)" in str(exc.value) and "5 attempts" in str(exc.value)
        assert "HTTP timeout" not in str(exc.value)
        assert len(always.requests) == 5

    def test_429_429_200_succeeds_with_two_waits_and_three_budget_units(self) -> None:
        """0022 PR9."""
        waits: list[float] = []
        server = MassiveFixtureServer(fail={"/v3/quotes": [429, 429, 200]})
        budget = RequestBudget(limit=3)
        batch = _massive_options(server, waits.append).eod_quotes(
            self.ids[:1], date(2026, 10, 20), budget
        )
        assert len(batch.observations) == 1 and budget.spent == 3
        assert waits == [1.0, 2.0]
        tight = RequestBudget(limit=2)
        stopped = _massive_options(
            MassiveFixtureServer(fail={"/v3/quotes": [429, 429, 200]}), waits.append
        ).eod_quotes(self.ids[:1], date(2026, 10, 20), tight)
        assert not stopped.complete and tight.spent == 2

    def test_a_retry_that_the_budget_cannot_afford_stops_at_a_checkpoint(self) -> None:
        server = MassiveFixtureServer(fail={"/v3/quotes": [429, 200]})
        batch = _massive_options(server).eod_quotes(
            self.ids[:2], date(2026, 10, 20), RequestBudget(limit=1)
        )
        assert not batch.complete and batch.observations == ()
        assert batch.checkpoint is not None and batch.checkpoint.remaining == tuple(self.ids[:2])

    def test_5xx_and_transport_failures_are_provider_errors(self) -> None:
        server = MassiveFixtureServer(fail={"/v3/reference": [503] * 5})
        with pytest.raises(ProviderError) as exc:
            _massive_options(server).contracts("XYZ", date(2026, 10, 20))
        assert exc.value.exit_code == 4 and "503" in str(exc.value)

        def boom(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("boom", request=request)

        source = MassiveOptionsSource(
            KEY,
            underlying_close=underlying_close,
            client=httpx.Client(transport=httpx.MockTransport(boom)),
            clock=lambda: NOW,
        )
        with pytest.raises(ProviderError) as down:
            source.contracts("XYZ", date(2026, 10, 20))
        assert "ConnectError" in str(down.value)


class TestMassiveBenzinga:
    """OD2 Replaying event and feature availability; OD10 Authentication is distinct from
    entitlement: the Benzinga earnings adapter keeps revisions and reports a missing add-on."""

    def test_od2_every_revision_is_kept_in_last_updated_order(self) -> None:
        """OD2 Replaying event and feature availability: replay picks by ``available_at``."""
        events = _massive_earnings().events(date(2026, 10, 1), date(2026, 11, 30))
        assert [e.version for e in events] == [1, 2]
        first, second = events
        assert (first.status, second.status) == ("estimated", "confirmed")
        # 16:30 New York wall-clock on 27 and 28 October (EDT) is 20:30 UTC.
        assert first.release_at == datetime(2026, 10, 27, 20, 30, tzinfo=UTC)
        assert second.release_at == datetime(2026, 10, 28, 20, 30, tzinfo=UTC)
        assert first.available_at == datetime(2026, 9, 2, 9, 0, tzinfo=UTC)
        assert second.available_at == datetime(2026, 10, 1, 14, 0, tzinfo=UTC)
        assert {e.fiscal_quarter for e in events} == {"2026Q3"}
        assert all(e.session == "AMC" and not e.time_uncertain for e in events)
        assert all(e.observed_at == NOW for e in events)

    def test_od10_403_is_a_missing_entitlement_not_a_bad_key(self) -> None:
        """OD10 Authentication is distinct from entitlement: 403 names the add-on."""
        server = MassiveFixtureServer(fail={"/benzinga": [403]})
        with pytest.raises(EntitlementError) as exc:
            _massive_earnings(server).events(date(2026, 10, 1), date(2026, 11, 30))
        text = str(exc.value)
        assert exc.value.exit_code == 3 and "Benzinga Earnings add-on" in text
        assert "the key itself is valid" in text and KEY not in text

    def test_401_stays_a_key_error(self) -> None:
        server = MassiveFixtureServer(fail={"/benzinga": [401]})
        with pytest.raises(ConfigurationError) as exc:
            _massive_earnings(server).events(date(2026, 10, 1), date(2026, 11, 30))
        assert not isinstance(exc.value, EntitlementError)

    def test_a_row_without_a_time_is_flagged_uncertain(self) -> None:
        from sobres.data.options.massive import _earnings_row

        row = {
            "ticker": "XYZ",
            "fiscal_year": 2026,
            "fiscal_period": "Q4",
            "date": "2027-01-28",
            "time": None,
            "date_status": "projected",
            "last_updated": "2026-12-01T00:00:00Z",
        }
        _, event = _earnings_row(row, NOW)
        assert event.time_uncertain and event.status == "estimated"

    def test_a_malformed_row_is_a_provider_error(self) -> None:
        from sobres.data.options.massive import _earnings_row

        with pytest.raises(ProviderError):
            _earnings_row({"ticker": "XYZ"}, NOW)


def test_provider_choices_map_to_registered_adapters() -> None:
    """OD9 Provider individuality stays in its adapter: each declared choice has a builder."""
    assert set(get_setting("options_provider").choices or ()) == set(OPTIONS_BUILDERS)
    assert set(get_setting("earnings_provider").choices or ()) == set(EARNINGS_BUILDERS)
    source = build_options_source("massive", KEY, underlying_close=underlying_close)
    assert isinstance(source, MassiveOptionsSource)
    assert isinstance(build_earnings_source("massive-benzinga", KEY), MassiveBenzingaEarnings)
    with pytest.raises(UsageError):
        build_options_source("nope", KEY)

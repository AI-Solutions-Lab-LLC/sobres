"""Fetching the sessions an event replay needs, from the synthetic options world (0018 C2a).

The world in ``tests/fixtures/options/world.json`` is synthetic (its own ``synthetic``
key says so); these tests check the plumbing, not any market. Counts below are read off
the generator's layout: 4 tickers, 7 quarters each, 16 sessions before each release.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from sobres.core.options.calendar import nyse_calendar, release_date, t_minus
from sobres.core.options.models import OptionContract, UniverseMember
from sobres.data.options.base import (
    CapabilityUnavailableError,
    OptionsCapabilities,
    QuoteBatch,
    RequestBudget,
)
from sobres.data.options.fixture import FixtureEarnings, FixtureOptionsWorld
from sobres.data.options.research import collect_event_inputs, group_versions
from sobres.data.universe import GICS_SECTORS, FundamentalsUniverseSource

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CAL = nyse_calendar(range(2024, 2028))


@pytest.fixture(scope="module")
def world() -> FixtureOptionsWorld:
    return FixtureOptionsWorld(FIXTURES)


def _members(world: FixtureOptionsWorld, names: list[str]) -> dict[str, UniverseMember]:
    found, _ = world.members(names, date(2026, 9, 1))
    return {m.security_id: m for m in found}


def test_the_world_says_it_is_synthetic(world: FixtureOptionsWorld) -> None:
    assert world.synthetic
    assert "no real market" in world.doc["note"]


def test_earnings_port_returns_every_version_and_a_revised_date(world: FixtureOptionsWorld) -> None:
    versions = FixtureEarnings(world).events(date(2025, 1, 1), date(2026, 12, 31))
    groups = group_versions(versions)
    assert len(groups) == 4 * 7  # tickers x quarters
    assert all(len(v) == 2 for v in groups.values())  # estimate then confirmation
    revised = [k for k, v in groups.items() if release_date(v[0]) != release_date(v[1])]
    assert len(revised) == 4  # one revised quarter per ticker
    assert all(v[1].status == "confirmed" and v[1].available_at > v[0].available_at
               for v in groups.values())  # fmt: skip


def test_universe_port_returns_members_and_names_the_unknown(world: FixtureOptionsWorld) -> None:
    found, missing = world.members(["ALFA", "DLTA", "NOPE"], date(2026, 9, 1))
    assert {m.security_id: m.sector for m in found} == {
        "ALFA": "Information Technology",
        "DLTA": "Health Care",
    }
    assert missing == ["NOPE"]
    assert all(m.cap_as_of == "point-in-time" for m in found)


def test_quotes_are_served_per_session_and_a_missing_one_costs_a_request(
    world: FixtureOptionsWorld,
) -> None:
    first = next(iter(world.doc["quotes"]["ALFA"]))
    day = date.fromisoformat(first)
    listed = world.contracts("ALFA", day)
    assert listed and all(c.right == "C" and c.expiry >= day for c in listed)
    budget = RequestBudget()
    batch = world.eod_quotes([listed[0].vendor_id, "NOPE"], day, budget)
    assert [o.quote.contract_id for o in batch.observations] == [listed[0].vendor_id]
    assert batch.requests_spent == 2 and budget.spent == 2 and batch.complete
    quote = batch.observations[0].quote
    assert 0 < quote.bid < quote.ask and quote.iv is not None and quote.delta is not None


def test_a_spent_budget_stops_at_a_checkpoint_naming_what_remains(
    world: FixtureOptionsWorld,
) -> None:
    day = date.fromisoformat(next(iter(world.doc["quotes"]["ALFA"])))
    ids = [c.vendor_id for c in world.contracts("ALFA", day)][:3]
    batch = world.eod_quotes(ids, day, RequestBudget(limit=1))
    assert not batch.complete and batch.checkpoint is not None
    assert batch.checkpoint.remaining == tuple(ids[1:])
    assert "request budget of 1 exhausted" in batch.checkpoint.reason


def test_collect_builds_sixteen_sessions_per_event_and_skips_names_outside_the_universe(
    world: FixtureOptionsWorld,
) -> None:
    versions = FixtureEarnings(world).events(date(2026, 5, 1), date(2026, 9, 1))
    members = _members(world, ["ALFA", "BRVO"])  # CHLI and DLTA are not admitted
    out = collect_event_inputs(
        world, versions, members, CAL, world.closes, RequestBudget(), progress=None
    )
    assert sorted(i.event_id for i in out.inputs) == [
        "ALFA-2026Q2",
        "ALFA-2026Q3",
        "BRVO-2026Q2",
        "BRVO-2026Q3",
    ]
    assert out.skipped["CHLI-2026Q2"] == "not_in_universe"
    assert out.skipped["DLTA-2026Q3"] == "not_in_universe"
    assert out.truncated is None
    for inp in out.inputs:
        latest = inp.latest
        expected = {t_minus(CAL, latest, k) for k in range(1, 17)}
        assert set(inp.snapshots) == expected
        snap = inp.snapshots[t_minus(CAL, latest, 10)]
        assert snap.underlying_close > 0 and len(snap.chain) == 3  # the three strikes
    assert out.requests_spent == sum(len(i.snapshots) * 3 for i in out.inputs)


def test_a_request_budget_truncates_the_run_and_says_so(world: FixtureOptionsWorld) -> None:
    versions = FixtureEarnings(world).events(date(2026, 5, 1), date(2026, 9, 1))
    members = _members(world, ["ALFA", "BRVO", "CHLI"])
    out = collect_event_inputs(world, versions, members, CAL, world.closes, RequestBudget(limit=40))
    assert out.truncated is not None and "request budget of 40 exhausted" in out.truncated
    assert out.requests_spent <= 40
    assert any(reason == "request_budget_exhausted" for reason in out.skipped.values())


class _Info:
    def __init__(self, sector: str | None, cap: float | None, exchange: str | None = None) -> None:
        self.sector, self.market_cap, self.exchange = sector, cap, exchange


class _Prices:
    def __init__(self, table: dict[str, _Info]) -> None:
        self.table = table
        self.calls: list[str] = []

    def get_fundamentals(self, ticker: str) -> _Info | None:
        self.calls.append(ticker)
        return self.table.get(ticker)


def test_fundamentals_source_flags_every_member_as_of_today() -> None:
    prices = _Prices(
        {
            "AAA": _Info("Technology", 50e9),
            "BBB": _Info("Healthcare", 20e9),
            "CCC": _Info(None, 9e9),
        }
    )
    found, missing = FundamentalsUniverseSource(prices).members(
        ["AAA", "BBB", "CCC", "DDD"], date(2026, 9, 1)
    )
    assert {m.security_id: m.sector for m in found} == {
        "AAA": "Information Technology",
        "BBB": "Health Care",
    }
    assert all(m.cap_as_of == "today" and m.sector_as_of == "today" for m in found)
    assert missing == ["CCC", "DDD"]
    assert "Information Technology" in GICS_SECTORS and len(GICS_SECTORS) == 11


def test_ul3_the_source_sets_us_listed_from_the_venue_code() -> None:
    """Scenario: UL3 The venue comes with the fundamentals."""
    from sobres.data.universe import US_LISTING_EXCHANGES, us_listed

    assert sorted(US_LISTING_EXCHANGES) == ["ASE", "BTS", "NCM", "NGM", "NMS", "NYQ", "PCX"]
    assert all(us_listed(code) is True for code in US_LISTING_EXCHANGES)
    assert us_listed("nyq") is True  # case does not matter
    assert us_listed("PNK") is False and us_listed("EBS") is False and us_listed("JPX") is False
    assert us_listed(None) is None and us_listed("") is None

    prices = _Prices(
        {
            "AAPL": _Info("Technology", 3400e9, "NMS"),
            "TCEHY": _Info("Communication Services", 500e9, "PNK"),
            "NESN.SW": _Info("Consumer Defensive", 250e9, "EBS"),
            "OLD": _Info("Technology", 50e9, None),
        }
    )
    found, missing = FundamentalsUniverseSource(prices).members(
        ["AAPL", "TCEHY", "NESN.SW", "OLD"], date(2026, 10, 1)
    )
    assert missing == []
    assert {m.security_id: (m.exchange, m.us_listed) for m in found} == {
        "AAPL": ("NMS", True),
        "TCEHY": ("PNK", False),
        "NESN.SW": ("EBS", False),
        "OLD": (None, None),
    }
    assert prices.calls == ["AAPL", "TCEHY", "NESN.SW", "OLD"]  # one fundamentals read each


def test_a_missing_world_file_is_a_provider_error(tmp_path: Path) -> None:
    from sobres.core.errors import ProviderError

    with pytest.raises(ProviderError):
        FixtureOptionsWorld(tmp_path)


def test_od1_a_source_without_historical_quotes_is_refused_for_backtests(
    world: FixtureOptionsWorld,
) -> None:
    """Scenario: OD1 Cheap data without historical quotes: a plan with aggregates or current
    IV but no historical bid/ask reports the missing capability and no ledger is built."""
    caps = OptionsCapabilities(name="aggregates-only", eod_quotes="unavailable")

    class AggregatesOnly:
        name = caps.name
        capabilities = caps

        def contracts(self, underlying_id: str, as_of: date, **bounds: Any) -> list[OptionContract]:
            return world.contracts(underlying_id, as_of, **bounds)

        def eod_quotes(
            self, contract_ids: Sequence[str], session: date, budget: RequestBudget
        ) -> QuoteBatch:
            caps.require("eod_quotes")
            raise AssertionError("unreachable: require() raises first")

    versions = FixtureEarnings(world).events(date(2025, 1, 1), date(2026, 12, 31))
    with pytest.raises(CapabilityUnavailableError) as exc:
        collect_event_inputs(
            AggregatesOnly(),  # type: ignore[arg-type]
            versions,
            _members(world, ["ALFA"]),
            CAL,
            world.closes,
            RequestBudget(),
        )
    assert exc.value.capability == "eod_quotes" and "aggregates-only" in str(exc.value)


class _Recording:
    """Delegates to the world; records each contracts call, and can ignore the bounds."""

    def __init__(self, world: FixtureOptionsWorld, *, honor: bool) -> None:
        self.world, self.honor = world, honor
        self.name, self.capabilities = world.name, world.capabilities
        self.calls: list[dict[str, Any]] = []

    def contracts(self, underlying_id: str, as_of: date, **bounds: Any) -> list[OptionContract]:
        self.calls.append(bounds)
        return self.world.contracts(underlying_id, as_of, **(bounds if self.honor else {}))

    def eod_quotes(
        self, contract_ids: Sequence[str], session: date, budget: RequestBudget
    ) -> QuoteBatch:
        return self.world.eod_quotes(contract_ids, session, budget)

    def open_interest(self, contract_ids: Sequence[str], session: date) -> dict[str, int]:
        return self.world.open_interest(contract_ids, session)


def test_ob3_collect_bounds_every_contract_read_and_changes_no_input(
    world: FixtureOptionsWorld,
) -> None:
    """OB3 Scan reads contracts near the money only: each read carries an expiry window
    after the release and a strike band around the closes, and the inputs match a read of
    the whole chain exactly."""
    versions = FixtureEarnings(world).events(date(2026, 5, 1), date(2026, 9, 1))
    members = _members(world, ["ALFA", "BRVO"])
    bounded, whole = _Recording(world, honor=True), _Recording(world, honor=False)
    got = collect_event_inputs(bounded, versions, members, CAL, world.closes, RequestBudget())
    want = collect_event_inputs(whole, versions, members, CAL, world.closes, RequestBudget())
    assert bounded.calls and all(
        set(c) == {"expiry_from", "expiry_to", "strike_min", "strike_max"}
        and c["expiry_from"] < c["expiry_to"]
        and 0 < c["strike_min"] < c["strike_max"]
        for c in bounded.calls
    )
    assert got.inputs == want.inputs and got.requests_spent == want.requests_spent
    assert got.inputs  # the comparison is not vacuous


class _Flaky(_Recording):
    """The world, except every contracts read for ``fail`` raises what the Massive client
    raises once its retries on a timeout run out."""

    def __init__(self, world: FixtureOptionsWorld, fail: set[str]) -> None:
        super().__init__(world, honor=True)
        self.fail = fail
        self.failed_calls: list[str] = []

    def contracts(self, underlying_id: str, as_of: date, **bounds: Any) -> list[OptionContract]:
        from sobres.core.errors import ProviderError

        if underlying_id in self.fail:
            self.failed_calls.append(underlying_id)
            raise ProviderError(
                "options contracts throttled (timeout (ReadTimeout)) on 5 attempts, waited 15s",
                provider="massive",
            )
        return super().contracts(underlying_id, as_of, **bounds)


def test_rt6_collect_skips_a_name_whose_reads_fail_and_keeps_the_rest(
    world: FixtureOptionsWorld,
) -> None:
    """Scenario: RT6 A scan degrades per name (collection half)."""
    versions = FixtureEarnings(world).events(date(2026, 5, 1), date(2026, 9, 1))
    members = _members(world, ["ALFA", "BRVO"])
    flaky = _Flaky(world, {"ALFA"})
    out = collect_event_inputs(flaky, versions, members, CAL, world.closes, RequestBudget())
    assert sorted(i.event_id for i in out.inputs) == ["BRVO-2026Q2", "BRVO-2026Q3"]
    assert out.skipped["ALFA-2026Q2"] == "provider_error"
    assert out.skipped["ALFA-2026Q3"] == "provider_error"
    assert set(out.failed) == {"ALFA"} and "timeout (ReadTimeout)" in out.failed["ALFA"]
    assert flaky.failed_calls == ["ALFA"]  # not asked again for its second quarter


def test_rt7_collect_raises_when_every_name_fails(world: FixtureOptionsWorld) -> None:
    """Scenario: RT7 A failure on every name still exits 4."""
    from sobres.core.errors import ProviderError

    versions = FixtureEarnings(world).events(date(2026, 5, 1), date(2026, 9, 1))
    members = _members(world, ["ALFA", "BRVO"])
    with pytest.raises(ProviderError) as exc:
        collect_event_inputs(
            _Flaky(world, {"ALFA", "BRVO"}), versions, members, CAL, world.closes, RequestBudget()
        )
    assert exc.value.exit_code == 4 and "ReadTimeout" in str(exc.value)


def test_rt8_the_universe_source_degrades_on_any_provider_error() -> None:
    """Scenario: RT8 The universe degrades on timeouts and provider errors per name."""
    from sobres.core.errors import ProviderError, RateLimitedError

    class _Failing(_Prices):
        def get_fundamentals(self, ticker: str) -> _Info | None:
            if ticker == "SLOW":
                raise RateLimitedError("Yahoo throttled or stalled the request", provider="y")
            if ticker == "GONE":
                raise ProviderError("HTTPError: 404 Not Found", provider="yfinance")
            return super().get_fundamentals(ticker)

    source = FundamentalsUniverseSource(_Failing({"AAA": _Info("Technology", 50e9, "NMS")}))
    found, missing = source.members(["AAA", "SLOW", "GONE"], date(2026, 9, 1))
    assert [m.security_id for m in found] == ["AAA"] and missing == ["SLOW", "GONE"]
    assert set(source.refused) == {"SLOW"} and set(source.failed) == {"GONE"}
    assert source.reason("SLOW") == "rate_limited" and source.reason("GONE") == "provider_error"
    assert source.reason("AAA") is None

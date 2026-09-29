"""Options and earnings ports: the shared conformance suite over every adapter.

Scenarios: OD3 Imported data and provider failure; OD9 Provider individuality
stays in its adapter; OD12 EOD quotes by aggregation are labelled and budgeted.
The in-memory adapters prove the suite; vendor adapters are added to the tables
below in later slices.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest

from sobres.core.errors import ConfigurationError, ProviderError
from sobres.data.options.base import (
    CapabilityUnavailableError,
    EarningsCalendarSource,
    EntitlementError,
    OptionsCapabilities,
    OptionsDataSource,
    RequestBudget,
)
from tests.data.options_conformance import EarningsConformance, OptionsConformance
from tests.data.options_fake import FakeEarningsSource, FakeOptionsSource

# One entry per adapter; adding a vendor means adding here and nothing else in the suite.
OPTIONS_ADAPTERS: dict[str, Any] = {
    "fake-native": lambda: FakeOptionsSource(),
    "fake-aggregated": lambda: FakeOptionsSource(eod_quotes="aggregated"),
    "fake-no-open-interest": lambda: FakeOptionsSource(open_interest=False),
}
EARNINGS_ADAPTERS: dict[str, Any] = {"fake-earnings": lambda: FakeEarningsSource()}


@pytest.fixture(params=sorted(OPTIONS_ADAPTERS))
def options_source(request: pytest.FixtureRequest) -> Iterator[OptionsDataSource]:
    yield OPTIONS_ADAPTERS[request.param]()


@pytest.fixture(params=sorted(EARNINGS_ADAPTERS))
def earnings_source(request: pytest.FixtureRequest) -> Iterator[EarningsCalendarSource]:
    yield EARNINGS_ADAPTERS[request.param]()


class TestOptionsConformance(OptionsConformance):
    pass


class TestEarningsConformance(EarningsConformance):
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

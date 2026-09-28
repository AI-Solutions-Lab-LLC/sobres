"""Owned options models, contract fidelity and replay availability.

Scenarios: OD2 Replaying event and feature availability; OD4 Adjusted or
illiquid contract
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from sobres.core.errors import UsageError
from sobres.core.options import eligibility as el
from sobres.core.options.models import EarningsEventVersion, OptionContract, OptionQuote

SESSION = date(2026, 10, 20)
NOON = datetime(2026, 10, 20, 16, 0, tzinfo=UTC)  # 12:00 New York


def _contract(**kw: object) -> OptionContract:
    return replace(OptionContract("C1", "XYZ", date(2026, 11, 20), "C", 105.0), **kw)


def _quote(**kw: object) -> OptionQuote:
    base = OptionQuote("C1", SESSION, 2.35, 2.40, 10, 10, 101.3, NOON, NOON)
    return replace(base, **kw)


def _version(v: int, available: datetime, status: str = "confirmed") -> EarningsEventVersion:
    return EarningsEventVersion(
        "XYZ",
        "2026Q3",
        v,
        datetime(2026, 10, 27, 16, 30, tzinfo=UTC),
        "AMC",
        status,
        "https://example.test/ir",
        available,
        available,
        available,  # type: ignore[arg-type]
    )


def test_standard_contract_passes() -> None:
    assert el.contract_rejection(_contract(), _quote()) is None


@pytest.mark.parametrize(
    ("contract", "quote", "reason"),
    [
        ({"deliverable": "100 shares + $12 cash"}, {}, "adjusted_deliverable"),
        ({"corporate_action_version": 1}, {}, "adjusted_deliverable"),
        ({"settlement": "cash"}, {}, "unsupported_settlement"),
        ({"currency": "CAD"}, {}, "non_usd_quote"),
        ({"multiplier": None}, {}, "unknown_multiplier"),
        ({"multiplier": 10}, {}, "nonstandard_multiplier"),
        ({}, {"bid": 0.0}, "zero_bid"),
        ({}, {"bid": 2.5, "ask": 2.4}, "crossed_quote"),
        ({}, {"quoted_at": NOON - timedelta(days=3)}, "stale_quote"),
        ({}, {"ask_size": 0}, "insufficient_size"),
    ],
)
def test_od4_adjusted_or_illiquid_contract(
    contract: dict[str, object], quote: dict[str, object], reason: str
) -> None:
    """Scenario: OD4 Adjusted or illiquid contract. Each defect names its reason."""
    assert el.contract_rejection(_contract(**contract), _quote(**quote)) == reason


def test_od2_replay_uses_version_available_at_cutoff() -> None:
    """Scenario: OD2 Replaying event and feature availability."""
    v1 = _version(1, datetime(2026, 9, 1, tzinfo=UTC))
    v2 = _version(2, datetime(2026, 10, 25, tzinfo=UTC))
    cutoff = datetime(2026, 10, 20, tzinfo=UTC)
    assert el.event_as_of([v1, v2], cutoff) == v1
    assert el.event_as_of([v1, v2], datetime(2026, 10, 26, tzinfo=UTC)) == v2


def test_od2_unprovable_confirmation_is_excluded_and_counted() -> None:
    """Scenario: OD2 Replaying event and feature availability. Reasons are counted."""
    late = _version(1, datetime(2026, 10, 25, tzinfo=UTC))
    estimated = _version(1, datetime(2026, 9, 1, tzinfo=UTC), status="estimated")
    good = _version(1, datetime(2026, 9, 1, tzinfo=UTC))
    cutoff = datetime(2026, 10, 20, tzinfo=UTC)
    reasons = [el.event_eligibility(vs, cutoff)[1] for vs in ([late], [estimated], [good])]
    assert reasons == ["unavailable_at_cutoff", "unconfirmed_at_cutoff", None]
    assert el.coverage(reasons) == {
        "unavailable_at_cutoff": 1,
        "unconfirmed_at_cutoff": 1,
        "eligible": 1,
    }


def test_naive_timestamps_are_refused() -> None:
    with pytest.raises(UsageError):
        _version(1, datetime(2026, 9, 1))  # no tzinfo
    with pytest.raises(UsageError):
        _version(0, datetime(2026, 9, 1, tzinfo=UTC))

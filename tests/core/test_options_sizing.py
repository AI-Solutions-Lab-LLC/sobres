"""Optional fractional Kelly sizing against a hand-computed fixture (0018 B3).

Scenarios: EO17 Kelly fraction from replayed prior events
Scenarios: EO18 Kelly never raises the cap and never sizes real money
Scenarios: EO19 Unavailable or non-positive edge
Scenarios: EO20 Reported sizing inputs and small samples
"""

from __future__ import annotations

from datetime import date

import pytest

from sobres.core.errors import UsageError
from sobres.core.options.backtest import Trade, run_portfolio
from sobres.core.options.sizing import (
    contract_cost,
    kelly_budget,
    kelly_estimate,
    whole_contracts,
)

PRIOR = (0.60, 0.30, -0.70, -0.10)


def _call(prior: tuple[float, ...], event_id: str = "K") -> Trade:
    return Trade(
        event_id,
        date(2026, 1, 5),
        entry_bid=0.55,
        entry_ask=0.60,
        scheduled_exit=date(2026, 1, 7),
        exit_bid=0.80,
        prior_returns=prior,
    )


def test_eo17_kelly_fraction_from_replayed_prior_events() -> None:
    """EO17 Kelly fraction from replayed prior events: 3/6, 0.45/0.40, 0.0556, 0.0139."""
    e = kelly_estimate(PRIOR, 0.25)
    assert e.available
    assert e.win_probability == pytest.approx(3 / 6)
    assert e.payoff_odds == pytest.approx(0.45 / 0.40)
    assert e.raw_fraction == pytest.approx(
        0.0556, abs=5e-5
    )  # the spec quotes this answer to 4 decimals
    assert e.applied_fraction == pytest.approx(
        0.0139, abs=5e-5
    )  # the spec quotes this answer to 4 decimals
    budget = kelly_budget(e, sleeve=5000.0, per_name_cap=0.05, available_cash=5000.0)
    assert budget == pytest.approx(69.44, abs=0.01)  # the spec quotes this answer to 4 decimals
    assert budget < 0.05 * 5000.0
    assert contract_cost(0.60) == pytest.approx(60.65)
    assert whole_contracts(budget, 60.65) == 1
    r = run_portfolio([_call(PRIOR)], sleeve=5000.0, sizing="kelly", kelly_fraction=0.25)
    assert r.positions[0].contracts == 1
    assert r.positions[0].committed == pytest.approx(60.65)


def test_eo18_kelly_never_raises_the_cap() -> None:
    """EO18 Kelly never raises the cap and never sizes real money: cash and cap still bind."""
    e = kelly_estimate((0.9, 0.9, 0.9, -0.05), 1.0)
    assert e.applied_fraction is not None and e.applied_fraction > 0.5
    b = kelly_budget(e, sleeve=5000.0, per_name_cap=0.05, available_cash=5000.0)
    assert b == pytest.approx(250.0)
    assert kelly_budget(e, sleeve=5000.0, per_name_cap=0.05, available_cash=100.0) == 100.0
    with pytest.raises(UsageError):
        kelly_estimate(PRIOR, 1.5)
    r = run_portfolio([_call(PRIOR)], sleeve=5000.0, sizing="kelly")
    assert r.paper_only and r.sleeve == 5000.0


@pytest.mark.parametrize(
    ("prior", "reason"),
    [
        ((0.5, -0.2), "insufficient_events"),
        ((-0.5, -0.2, -0.1), "no_positive_return"),
        ((0.5, 0.2, 0.3), "zero_mean_loss"),
        ((0.1, -0.9, -0.9, -0.9), "non_positive_edge"),
    ],
)
def test_eo19_unavailable_or_non_positive_edge(prior: tuple[float, ...], reason: str) -> None:
    """EO19 Unavailable or non-positive edge: zero contracts in Kelly, unchanged fixed-cap."""
    e = kelly_estimate(prior)
    assert (e.available, e.reason) == (False, reason)
    kelly = run_portfolio([_call(prior)], sleeve=5000.0, sizing="kelly")
    assert kelly.positions[0].status == "kelly_unavailable"
    assert kelly.positions[0].contracts == 0
    assert kelly.status_counts == {"kelly_unavailable": 1}
    fixed = run_portfolio([_call(prior)], sleeve=5000.0, sizing="fixed-cap")
    assert fixed.positions[0].contracts == 4  # floor(250 / 60.65), no Kelly effect


def test_eo20_reported_inputs_and_small_samples() -> None:
    """EO20 Reported sizing inputs and small samples: inputs kept, 3 events flagged."""
    e = kelly_estimate(PRIOR)
    assert e.returns == PRIOR and e.n_events == 4 and not e.small_sample
    assert e.kelly_fraction == 0.25
    three = kelly_estimate((0.60, 0.30, -0.10))
    assert three.small_sample and three.n_events == 3
    assert three.label is not None and "small-sample" in three.label
    # p = 3/5, b = 0.45/0.10 = 4.5, f* = 0.6 - 0.4/4.5 = 0.5111
    assert three.raw_fraction == pytest.approx(
        0.5111, abs=5e-5
    )  # the spec quotes this answer to 4 decimals
    row = run_portfolio([_call(PRIOR)], sleeve=5000.0, sizing="kelly").positions[0]
    assert row.kelly is not None and row.kelly.returns == PRIOR
    long_history = kelly_estimate((9.0, *PRIOR))
    assert long_history.returns == PRIOR

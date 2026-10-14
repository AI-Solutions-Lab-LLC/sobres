"""Independent answers for sampling, quarter dependence and sequential monitoring."""

from dataclasses import replace
from datetime import date

import numpy as np
import pytest

from sobres.core.backtest_lab import bracket_call as bc
from sobres.core.backtest_lab.harness import pilot_power
from sobres.core.backtest_lab.sampling import Candidate, sample
from sobres.core.backtest_lab.sequential import checkpoints, infeasible
from sobres.core.backtest_lab.stats import quarter_bootstrap, summarize, weighted_cvar
from sobres.core.backtest_lab.trades import EventOutcome, TradeRecord
from sobres.core.errors import UsageError
from tests.core.test_backtest_lab import CAL, _event, _sessions


def outcome(i: int, ret: float, quarter: str = "2024Q1") -> EventOutcome:
    d = date(2024, 1, 10)
    trade = TradeRecord(
        str(i),
        "T",
        d,
        quarter,
        "ITM",
        "C",
        d,
        d,
        d,
        1.0,
        1 + ret,
        0.0,
        100 * ret,
        ret,
        "scheduled",
        "resolved",
        debit=100,
    )
    return EventOutcome(str(i), "T", d, quarter, d, "resolved", None, (trade,))


def test_bh59_allocation_and_order_independence() -> None:
    frame = [
        Candidate(f"{sector}-{i}", "2024Q1", sector, 10e9)
        for sector, n in (("A", 100), ("B", 50), ("C", 10))
        for i in range(n)
    ]
    rows = sample(frame, per_quarter=20, seed=9)
    assert rows == sample(list(reversed(frame)), per_quarter=20, seed=9)
    assert {r.cell: r.allocated for r in rows} == {
        "2024Q1/A/5-25B": 11,
        "2024Q1/B/5-25B": 6,
        "2024Q1/C/5-25B": 3,
    }
    assert sum(r.selected for r in rows) == 20
    assert all(r.probability * r.weight == pytest.approx(1) for r in rows)
    with pytest.raises(UsageError, match="two per nonempty"):
        sample(frame, per_quarter=5, seed=0)
    assert all(r.selected and r.weight == 1 for r in sample(frame, per_quarter=0, seed=1))


def test_bh62_weighted_mean_and_fractional_cvar() -> None:
    s = summarize([outcome(1, 0.1), outcome(2, 0.3)], seed=0, weights={"1": 2, "2": 1})
    assert s.mean == pytest.approx(1 / 6)
    assert s.unweighted_mean == pytest.approx(0.2)
    assert s.weight_effective_n == pytest.approx(9 / 5)
    assert s.ci_low is None and s.p_value is None and s.lcb10 is None
    # Worst 5% of 30 equally weighted returns is 1.5 observations, not two.
    assert weighted_cvar(np.arange(30, dtype=float), np.ones(30)) == pytest.approx(1 / 3)
    assert s.sharpe_season is None and s.max_drawdown is None


def test_bh46_whole_quarter_draws_do_not_gain_false_precision_from_duplicates() -> None:
    r = np.arange(12, dtype=float) / 10
    q = [f"{2020 + i // 4}Q{i % 4 + 1}" for i in range(12)]
    a = quarter_bootstrap(r, np.ones(12), q, seed=1, resamples=500)
    b = quarter_bootstrap(
        np.repeat(r, 100), np.ones(1200), np.repeat(q, 100), seed=1, resamples=500
    )
    assert np.allclose(a, b)
    s = summarize([outcome(i, float(x), q[i]) for i, x in enumerate(r)], seed=1, resamples=500)
    assert s.ci_low is not None and s.ci_high is not None
    assert s.ci_low <= s.mean <= s.ci_high


def test_bh47_unequal_cluster_size() -> None:
    events = [outcome(i, i % 2 * 0.2, "2024Q1" if i < 50 else "2024Q2") for i in range(200)]
    pw = pilot_power(events)
    assert pw is not None and pw.events_per_season == 125
    from sobres.core.backtest_lab.power import design_effect

    assert design_effect(pw.events_per_season, 0.01) == 2.24


def test_bh69_betting_exact_first_factor_and_eligibility() -> None:
    c = checkpoints([("2024Q1", 0)])[0]
    assert c.success_e == 1 and c.futility_e == pytest.approx(463 / 456)
    labels = [f"{2020 + i // 4}Q{i % 4 + 1}" for i in range(40)]
    assert checkpoints(list(zip(labels, [-1.0] * 40, strict=True)))[-1].decision == "futility"
    positive = list(zip(labels, [1.0] * 40, strict=True))
    assert checkpoints(positive, mode="both")[-1].decision == "continue"
    good = checkpoints(positive, mode="both", success_eligible=True)[-1]
    assert good.decision == "success" and good.n >= 10
    with pytest.raises(ValueError, match="unique"):
        checkpoints([("2024Q1", 0), ("2024Q1", 0)])
    with pytest.raises(ValueError, match=">= -1"):
        checkpoints([("2024Q1", -1.01)])
    assert infeasible(50, 149, 200) and not infeasible(50, 150, 200)


def test_bh44_bracket_entry_is_atomic_and_missing_exit_retains_debit() -> None:
    days = _sessions(CAL.session_after(date(2025, 1, 1), 40))
    event = _event({d: (2.0, 2.1) for d in days}, sessions=days)
    params = {p.name: p.default for p in bc.PARAMS}
    one = replace(event, legs=event.legs[:1])
    assert bc.simulate(one, params).status == "excluded"
    legs = (
        event.legs[0],
        replace(
            event.legs[1],
            quotes={d: q for d, q in event.legs[1].quotes.items() if d != event.offset(10)},
        ),
    )
    assert bc.simulate(replace(event, legs=legs), params).reason == "atomic_entry_unavailable"
    legs = tuple(
        replace(leg, quotes={d: q for d, q in leg.quotes.items() if d != event.offset(1)})
        for leg in event.legs
    )
    o = bc.simulate(replace(event, legs=legs), params)
    assert o.status == "unresolved" and all(t.debit and t.fees == 0.65 for t in o.trades)
    s = summarize([outcome(1, 0.1), o], seed=1)
    assert s.unresolved_full_loss_mean == pytest.approx(-0.45)

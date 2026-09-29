"""Score version 1, calibration table and ridge challenger (0018 B4).

Scenarios: EO9 Score components and calibration table
Scenarios: EO11 Weights fitted only on training seasons
Scenarios: OB5 Overlay fails to add value
Scenarios: OB8 Correct annualization and learning labels
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from sobres.core.errors import UsageError
from sobres.core.options.evaluation import Fold
from sobres.core.options.score import (
    COMPONENTS,
    SCORE_V1,
    Scored,
    ScoreInputs,
    ScoreNorms,
    TrainingRow,
    calibration_table,
    candidate_status,
    check_weights_untouched,
    component_values,
    fit_ridge_weights,
    overlay_verdict,
    score_event,
)

NORMS = ScoreNorms(ramp_cap=12.0, volume_ref=999.0, open_interest_ref=999.0)


def test_v1_weights_are_equal_and_sum_to_one() -> None:
    assert set(SCORE_V1.weights) == set(COMPONENTS)
    assert sum(SCORE_V1.weights.values()) == pytest.approx(1.0)
    assert len(set(SCORE_V1.weights.values())) == 1


def test_eo9_score_components() -> None:
    """EO9 Score components and calibration table: ramp 2 of 3, spread 2.1%, IV rank 38, trend."""
    inputs = ScoreInputs(
        ramp_count=2,
        median_ramp=6.0,
        rel_spread=0.021,
        volume_20=999.0,
        open_interest=999.0,
        iv_rank=38.0,
        above_sma20=True,
        above_sma50=True,
        dist_to_high=0.10,
        macro_red_day=False,
    )
    res = score_event(inputs, NORMS)
    assert res.components == pytest.approx(
        {
            "ramp_count": 2 / 3,
            "median_ramp": 0.5,
            "spread": 1 - 0.021 / 0.05,
            "liquidity": 1.0,
            "iv_rank": 0.62,
            "trend": 1.0,
            "macro": 1.0,
        }
    )
    assert res.unavailable == ()
    # (2/3 + 0.5 + 0.58 + 1 + 0.62 + 1 + 1) / 7
    assert res.score == pytest.approx(16.1 / 21)
    assert 0.0 <= res.score <= 1.0


def test_log_scaled_liquidity_known_answer() -> None:
    comps, _ = component_values(ScoreInputs(volume_20=99.0, open_interest=99.0), NORMS)
    assert comps["liquidity"] == pytest.approx(2 / 3)  # ln(100) / ln(1000)


def test_unavailable_components_score_zero_and_are_flagged() -> None:
    res = score_event(ScoreInputs(ramp_count=3), NORMS)
    assert res.components["ramp_count"] == 1.0
    assert res.components["iv_rank"] == 0.0
    assert "iv_rank" in res.unavailable and "liquidity" in res.unavailable
    assert res.score == pytest.approx(1 / 7)


def test_trend_is_halved_near_the_high_with_high_iv_rank() -> None:
    both = dict(above_sma20=True, above_sma50=True)
    crowded, _ = component_values(ScoreInputs(**both, dist_to_high=0.01, iv_rank=70.0), NORMS)
    clear, _ = component_values(ScoreInputs(**both, dist_to_high=0.10, iv_rank=70.0), NORMS)
    one, _ = component_values(
        ScoreInputs(above_sma20=True, above_sma50=False, dist_to_high=0.2, iv_rank=10.0), NORMS
    )
    assert (crowded["trend"], clear["trend"], one["trend"]) == (0.5, 1.0, 0.5)


def test_calibration_table_deciles_on_held_out_only() -> None:
    rets = [-0.4, -0.2, -0.1, 0.1, 0.0, 0.2] + [0.5] * 14
    held = [Scored(f"e{i:02d}", 0.05 * (i + 1), r) for i, r in enumerate(rets)]
    table = calibration_table(held, training_ids=["train1"])
    assert len(table) == 10 and all(row.n == 2 for row in table)
    d1, d2, d3 = table[:3]
    assert (d1.mean_return, d1.median_return, d1.hit_rate) == pytest.approx((-0.3, -0.3, 0.0))
    assert (d2.mean_return, d2.hit_rate) == pytest.approx((0.0, 0.5))
    assert (d3.mean_return, d3.hit_rate) == pytest.approx((0.1, 0.5))
    assert (d1.score_min, d1.score_max) == pytest.approx((0.05, 0.10))


def test_calibration_table_omits_empty_deciles_and_rejects_training_events() -> None:
    held = [Scored("a", 0.2, 0.1), Scored("b", 0.5, -0.1), Scored("c", 0.9, 0.3)]
    assert [r.decile for r in calibration_table(held)] == [1, 4, 7]
    with pytest.raises(UsageError, match="training"):
        calibration_table(held, training_ids=["b"])


def test_candidate_status_uncalibrated_calibrated_and_gated() -> None:
    a = candidate_status(0.7, 0.6, calibrated=False)
    assert (a.above_threshold, a.uncalibrated, a.actionable) == (True, True, False)
    b = candidate_status(0.7, 0.6, calibrated=True)
    assert b.actionable and b.label == "actionable"
    c = candidate_status(0.99, 0.6, calibrated=True, gate_failures=["spread_gate"])
    assert not c.actionable and "spread_gate" in c.label
    assert not candidate_status(0.5, 0.6, calibrated=True).actionable


def test_ob5_overlay_fails_to_add_value() -> None:
    """OB5 Overlay fails to add value: failed result retained, never called an improvement."""
    bad = overlay_verdict(
        redundant=True, available=True, season_deltas=[0.02, -0.01], conservative_delta=-0.03
    )
    assert not bad.improves and not bad.may_present_as_improvement and bad.retain_result
    assert len(bad.reasons) == 3
    unavailable = overlay_verdict(
        redundant=False, available=False, season_deltas=[0.05], conservative_delta=0.02
    )
    assert "unavailable for some events" in unavailable.reasons
    assert "not positive across the latest two seasons" in unavailable.reasons
    good = overlay_verdict(
        redundant=False, available=True, season_deltas=[0.01, 0.02], conservative_delta=0.01
    )
    assert good.improves and good.reasons == ()
    # a great overlay score still cannot lift a candidate past a failed gate
    assert not candidate_status(1.0, 0.6, calibrated=True, gate_failures=["macro_veto"]).actionable


def _row(eid: str, ramp: float, mramp: float, ret: float) -> TrainingRow:
    comps = {c: 0.5 for c in COMPONENTS} | {"ramp_count": ramp, "median_ramp": mramp}
    return TrainingRow(eid, comps, ret)


def test_eo11_ridge_fits_on_training_folds_only() -> None:
    """EO11 Weights fitted only on training seasons: purged folds, events recorded, no held-out."""
    rows = [
        _row("e1", 0, 0, 0.0),
        _row("e2", 1, 0, 4.0),
        _row("e3", 0, 1, 0.0),
        _row("e4", 1, 1, 4.0),
    ]
    folds = [Fold(("e1", "e2", "e3"), ("e4",), ())]
    fit = fit_ridge_weights(rows, folds, penalties=[1.0])
    # centered ramp_count has sum of squares 1 and covariance 4 with y: 4 / (1 + 1) = 2
    assert fit.coefficients["ramp_count"] == pytest.approx(2.0)
    assert fit.coefficients["median_ramp"] == pytest.approx(0.0)
    assert fit.weights["ramp_count"] == pytest.approx(1.0)
    assert sum(fit.weights.values()) == pytest.approx(1.0)
    assert fit.penalty == 1.0 and fit.events_seen == ("e1", "e2", "e3", "e4")

    with pytest.raises(UsageError, match="held-out"):
        fit_ridge_weights(rows, folds, heldout_ids=["e4"], penalties=[1.0])
    with pytest.raises(UsageError, match="fold"):
        fit_ridge_weights(rows, [], penalties=[1.0])


def test_ridge_penalty_is_chosen_by_validation_error() -> None:
    rows = [_row(f"e{i}", i / 8, 0.5, 2 * i / 8) for i in range(8)]
    folds = [Fold(tuple(f"e{i}" for i in range(4)), tuple(f"e{i}" for i in range(4, 8)), ())]
    fit = fit_ridge_weights(rows, folds, penalties=[0.001, 1000.0])
    assert fit.penalty == 0.001
    assert fit.validation_error[0.001] < fit.validation_error[1000.0]


def test_ridge_with_no_positive_coefficient_falls_back_to_equal_weights() -> None:
    rows = [_row(f"e{i}", i / 8, 0.5, -i / 8) for i in range(8)]
    folds = [Fold(tuple(f"e{i}" for i in range(4)), tuple(f"e{i}" for i in range(4, 8)), ())]
    fit = fit_ridge_weights(rows, folds, penalties=[0.01])
    assert fit.weights == pytest.approx(dict(SCORE_V1.weights))


def test_weights_touched_after_the_held_out_block_are_rejected() -> None:
    scored = datetime(2026, 3, 1, tzinfo=UTC)
    check_weights_untouched(datetime(2026, 2, 1, tzinfo=UTC), scored)
    with pytest.raises(UsageError, match="new version"):
        check_weights_untouched(datetime(2026, 3, 2, tzinfo=UTC), scored)

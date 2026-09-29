"""Purged season splits, trial manifests, block bootstrap, sweep and regime window (0018 B4).

Scenarios: OB4 Purged season evaluation
Scenarios: OB7 Complete evidence and replay
Scenarios: OB11 Pre-registered grid with multiplicity accounting
Scenarios: OB12 Regime window versus pre-regime training
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from sobres.core.errors import UsageError
from sobres.core.options.evaluation import (
    HeldOutBlock,
    SplitEvent,
    block_bootstrap_ci,
    block_indices,
    build_trial_manifest,
    default_grid,
    exploration_grid,
    purged_split,
    regime_figures,
    regime_partition,
    require_evidence,
    run_sweep,
    training_folds,
)


def _e(eid: str, season: str, entry: date, exit_: date) -> SplitEvent:
    return SplitEvent(eid, season, entry, exit_)


EVENTS = [
    _e("A1", "s1", date(2024, 10, 1), date(2024, 10, 10)),
    _e("A2", "s1", date(2024, 10, 20), date(2024, 10, 28)),
    _e("B1", "s2", date(2025, 1, 6), date(2025, 1, 15)),
    _e("B2", "s2", date(2025, 1, 10), date(2025, 1, 20)),
    # exit 2025-04-01 plus 21 days embargo reaches s3's first entry on 2025-04-07
    _e("B3", "s2", date(2025, 3, 20), date(2025, 4, 1)),
    _e("C1", "s3", date(2025, 4, 7), date(2025, 4, 15)),
    _e("D1", "s4", date(2025, 7, 7), date(2025, 7, 15)),
]


def test_ob4_purged_season_evaluation() -> None:
    """OB4 Purged season evaluation: chronological blocks, purge, embargo, boundaries."""
    split = purged_split(EVENTS)
    assert split.train == ("A1", "A2", "B1", "B2")
    assert split.validation == ("C1",)
    assert split.test == ("D1",)
    assert split.purged == ("B3",)
    assert [b.role for b in split.boundaries] == ["train", "train", "validation", "test"]
    assert split.boundaries[-1].start == date(2025, 7, 7)
    assert split.embargo_days == 21


def test_embargo_shorter_than_max_hold_is_refused() -> None:
    with pytest.raises(UsageError, match="embargo"):
        purged_split(EVENTS, embargo_days=20)


def test_too_few_seasons_is_refused() -> None:
    with pytest.raises(UsageError, match="season"):
        purged_split(EVENTS[:2], test_seasons=1, validation_seasons=1)


def test_training_folds_expand_and_purge() -> None:
    train = [
        _e("A1", "s1", date(2024, 10, 1), date(2024, 10, 10)),
        # 2024-12-30 plus 21 days is 2025-01-20, past s2's first entry on 2025-01-06
        _e("A3", "s1", date(2024, 12, 20), date(2024, 12, 30)),
        _e("B1", "s2", date(2025, 1, 6), date(2025, 1, 15)),
        _e("B2", "s2", date(2025, 1, 10), date(2025, 1, 20)),
    ]
    (fold,) = training_folds(train)
    assert fold.train == ("A1",)
    assert fold.purged == ("A3",)
    assert fold.validation == ("B1", "B2")


def test_trial_manifest_freezes_cells_boundaries_and_settings() -> None:
    bounds = purged_split(EVENTS).boundaries
    m1 = build_trial_manifest(default_grid(), bounds, seed=7)
    m2 = build_trial_manifest(default_grid(), bounds, seed=7)
    m3 = build_trial_manifest(default_grid(), bounds, seed=8)
    assert m1.n_cells == 192 == 4 * 2 * 3 * 2 * 4
    assert m1.config_hash == m2.config_hash != m3.config_hash
    assert len(exploration_grid()) == 11 * 2 * 4 * 3 * 2 * 4
    d = m1.as_dict()
    assert d["n_cells"] == 192
    assert len(d["boundaries"]) == 4  # type: ignore[arg-type]
    assert build_trial_manifest(exploration_grid(), bounds, seed=7, exploration=True).label == (
        "exploration"
    )


def test_block_indices_full_length_blocks_are_rotations() -> None:
    idx = block_indices(6, 6, 20, seed=3)
    assert idx.shape == (20, 6)
    assert all(sorted(row) == list(range(6)) for row in idx)
    assert np.array_equal(idx, block_indices(6, 6, 20, seed=3))
    assert not np.array_equal(idx, block_indices(6, 6, 20, seed=4))


def test_block_bootstrap_ci_known_answers() -> None:
    assert block_bootstrap_ci([0.3] * 8, seed=1, resamples=50) == (0.3, 0.3)
    lo, hi = block_bootstrap_ci([1.0, 2.0, 3.0, 4.0], block_length=4, seed=1, resamples=50)
    assert lo == pytest.approx(2.5) and hi == pytest.approx(2.5)
    with pytest.raises(UsageError):
        block_bootstrap_ci([1.0], block_length=0, seed=1)


def test_sweep() -> None:
    """OB11 Pre-registered grid with multiplicity accounting: every cell, max-stat p-value.

    With block length equal to the event count each resample is a rotation of the
    data, so every centered cell mean is exactly 0 and the max statistic is 0.
    The best cell (mean 0.30) beats it in all 100 resamples: p = 1 / (100 + 1).
    """
    cells = {
        "a": [0.10, 0.20, 0.30, 0.20],
        "b": [0.0, 0.10, -0.10, 0.0],
        "c": [0.20, None, 0.40, None],
    }
    res = run_sweep(cells, seed=11, block_length=4, resamples=100)
    assert res.n_cells == 3 and [c.cell_id for c in res.cells] == ["a", "b", "c"]
    assert [c.n for c in res.cells] == [4, 4, 2]
    assert res.best_cell == "c" and res.best_mean == pytest.approx(0.30)
    assert res.p_value == pytest.approx(1 / 101)
    assert res.label == "pre-registered" and not res.exploration
    require_evidence(res, "a promotion")

    again = run_sweep(cells, seed=11, block_length=4, resamples=100)
    assert again == res


def test_sweep_null_grid_is_not_significant_and_seeded() -> None:
    cells = {"x": [1.0, -1.0, 1.0, -1.0, 1.0, -1.0], "y": [-1.0, 1.0, -1.0, 1.0, -1.0, 1.0]}
    r1 = run_sweep(cells, seed=5, block_length=1, resamples=200)
    assert r1.best_mean == pytest.approx(0.0)
    assert r1.p_value is not None and r1.p_value > 0.5
    assert run_sweep(cells, seed=5, block_length=1, resamples=200).p_value == r1.p_value


def test_sweep_exploration_is_labelled_and_refused_as_evidence() -> None:
    res = run_sweep({"a": [0.1, 0.2]}, seed=1, block_length=1, resamples=10, exploration=True)
    assert res.label == "exploration" and res.exploration
    with pytest.raises(UsageError, match="exploration"):
        require_evidence(res, "a threshold")


def test_sweep_needs_identical_events() -> None:
    with pytest.raises(UsageError, match="same events"):
        run_sweep({"a": [0.1, 0.2], "b": [0.1]}, seed=1)


def test_held_out_block_is_scored_once() -> None:
    block = HeldOutBlock({"a": [0.1, 0.3], "b": [1.0]})
    assert block.score_once("a") == pytest.approx(0.2)
    with pytest.raises(UsageError, match="already scored"):
        block.score_once("b")


def test_ob7_replay_gives_the_same_partitions_and_uncertainty() -> None:
    """OB7 Complete evidence and replay: same seed, same partitions and interval."""
    assert purged_split(EVENTS) == purged_split(EVENTS)
    a = block_bootstrap_ci([0.1, -0.2, 0.3, 0.4, -0.1], seed=9, resamples=200)
    b = block_bootstrap_ci([0.1, -0.2, 0.3, 0.4, -0.1], seed=9, resamples=200)
    assert a == b


REGIME = [
    _e("P1", "p", date(2024, 6, 3), date(2024, 6, 10)),
    # exit 2025-01-08 plus 21 days is 2025-01-29, past the 2025-01-20 regime start
    _e("P2", "p", date(2024, 12, 30), date(2025, 1, 8)),
    _e("R1", "r1", date(2025, 2, 3), date(2025, 2, 10)),
    _e("R2", "r2", date(2025, 5, 5), date(2025, 5, 12)),
]


def test_regime() -> None:
    """OB12 Regime window versus pre-regime training: only pre-regime fits, regime is held out."""
    default = regime_partition(REGIME)
    assert default.mode == "current-regime"
    assert default.training == ("R1", "R2")
    assert default.excluded == ("P1", "P2") and default.heldout == ()

    pre = regime_partition(REGIME, training="pre-regime")
    assert pre.training == ("P1",)
    assert pre.purged == ("P2",)
    assert pre.heldout == ("R1", "R2")

    moved = regime_partition(REGIME, training="pre-regime", regime_start=date(2025, 3, 1))
    assert moved.heldout == ("R2",) and moved.training == ("P1", "P2")

    with pytest.raises(UsageError):
        regime_partition(REGIME, training="both")  # type: ignore[arg-type]


def test_regime_figures_sit_beside_combined() -> None:
    fig = regime_figures({"P1": 0.1, "P2": None, "R1": 0.3, "R2": 0.5}, ["R1", "R2"])
    assert (fig.regime_only_n, fig.regime_only_mean) == (2, pytest.approx(0.4))
    assert (fig.combined_n, fig.combined_mean) == (3, pytest.approx(0.3))

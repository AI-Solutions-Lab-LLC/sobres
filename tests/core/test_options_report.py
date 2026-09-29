"""Evidence report, labels and annualization (0018 B4).

Scenarios: OB6 Insufficient or negative evidence
Scenarios: OB7 Complete evidence and replay
Scenarios: OB8 Correct annualization and learning labels
"""

from __future__ import annotations

from datetime import date

import pytest

from sobres.core.errors import UsageError
from sobres.core.options.evaluation import Boundary
from sobres.core.options.report import (
    REQUIRED_COMPARISONS,
    ReportEvent,
    annualized_return,
    build_report,
    evidence_label,
    forecast_summary,
    segment_rows,
)
from sobres.core.options.score import CalibrationRow

BOUNDS = (Boundary("s1", "train", date(2025, 1, 6), date(2025, 1, 20)),)
COMPARISONS = dict.fromkeys(REQUIRED_COMPARISONS, 0.0) | {"conservative": -0.02}
CAL = (CalibrationRow(1, 2, 0.1, 0.2, 0.0, 0.05, 0.5),)


def _ev(
    eid: str,
    season: str,
    sector: str,
    bucket: str,
    entry: str,
    status: str,
    ret: float | None,
    **kw: object,
) -> ReportEvent:
    return ReportEvent(
        eid,
        season,
        sector,
        bucket,
        entry,
        kw.pop("eligible", True),  # type: ignore[arg-type]
        kw.pop("filled", True),  # type: ignore[arg-type]
        status,  # type: ignore[arg-type]
        ret,
        None if ret is None else ret * 500,
        **kw,  # type: ignore[arg-type]
    )


EVENTS = [
    _ev("e1", "s1", "tech", "low", "T-10", "resolved", 0.20),
    _ev("e2", "s1", "tech", "high", "T-10", "resolved", -0.50),
    _ev("e3", "s2", "tech", "low", "T-5", "resolved", 0.10),
    _ev("e4", "s2", "semis", "low", "T-10", "unresolved", None),
    _ev("e5", "s2", "tech", "low", "T-10", "none", None, eligible=False, filled=False,
        exclusion_reason="spread_gate"),
    _ev("e6", "s1", "tech", "low", "T-7", "none", None, eligible=False, filled=False,
        exclusion_reason="ramp_history"),
]  # fmt: skip


def _report(**kw: object):  # type: ignore[no-untyped-def]
    args: dict[str, object] = dict(
        comparisons=COMPARISONS,
        calibration=CAL,
        universe_counts={"abs0.05": 31, "abs0.10": 44},
        boundaries=BOUNDS,
        seed=7,
        held_out_seasons=1,
        min_resolved=100,
    )
    args.update(kw)
    return build_report(EVENTS, **args)  # type: ignore[arg-type]


def test_ob6_single_season_and_small_sample_read_inconclusive() -> None:
    """OB6 Insufficient or negative evidence: conditions in words beside every number."""
    rep = _report()
    assert rep.label == "research/inconclusive" and not rep.actionable_publication
    assert rep.conditions == (
        "the held-out block is a single season",
        "only 3 resolved events against a minimum of 100",
        "1 exits are still unresolved",
        "the candidate promotion rule is not met",
    )
    lines = rep.lines()
    body = [ln for ln in lines if not ln.startswith("label:")]
    assert body and all("the held-out block is a single season" in ln for ln in body)
    assert not any("validated" in ln for ln in lines)


def test_report_with_no_failing_condition_is_plain_research() -> None:
    events = [e for e in EVENTS if e.status != "unresolved"]
    rep = build_report(
        events,
        comparisons=COMPARISONS,
        calibration=CAL,
        universe_counts={},
        boundaries=BOUNDS,
        seed=7,
        held_out_seasons=4,
        min_resolved=3,
        promotion_rule_passed=True,
    )
    assert rep.conditions == () and rep.label == "research" and rep.actionable_publication


def test_ob7_report_carries_counts_segments_and_comparisons() -> None:
    """OB7 Complete evidence and replay: counts, exclusions, segments with sample sizes."""
    rep = _report()
    assert rep.counts == {
        "attempted": 6,
        "eligible": 4,
        "filled": 4,
        "resolved": 3,
        "unresolved": 1,
    }
    assert rep.exclusions == {"ramp_history": 1, "spread_gate": 1}
    season = {r.value: r for r in rep.segments["season"]}
    assert season["s1"].n == 2 and season["s1"].mean_return == pytest.approx(-0.15)
    assert season["s1"].hit_rate == 0.5
    assert season["s2"].n == 1 and season["s2"].hit_rate == 1.0
    assert set(rep.segments) == {"season", "sector", "iv_rank_bucket", "entry_day"}
    assert rep.worst_events == (("e2", -0.5), ("e3", 0.1), ("e1", 0.2))
    assert rep.universe_counts == {"abs0.05": 31, "abs0.10": 44}
    assert rep.calibration == CAL and rep.comparisons["conservative"] == -0.02


def test_worst_events_stop_at_ten() -> None:
    many = [_ev(f"x{i:02d}", "s1", "tech", "low", "T-10", "resolved", i / 100) for i in range(12)]
    rep = build_report(
        many,
        comparisons=COMPARISONS,
        calibration=(),
        universe_counts={},
        boundaries=BOUNDS,
        seed=1,
        held_out_seasons=1,
        min_resolved=1,
    )
    assert len(rep.worst_events) == 10 and rep.worst_events[0][0] == "x00"


def test_replay_hash_ignores_runtime_metadata_but_not_evidence() -> None:
    a = _report(runtime={"started": "2026-09-28T10:00"})
    b = _report(runtime={"started": "2026-09-29T11:30", "host": "other"})
    assert a.content_hash == b.content_hash
    assert a.runtime != b.runtime
    assert _report(seed=8).content_hash != a.content_hash


def test_missing_comparison_is_refused() -> None:
    with pytest.raises(UsageError, match="stress"):
        _report(comparisons={k: 0.0 for k in REQUIRED_COMPARISONS if k != "stress"})


def test_unknown_segment_is_refused() -> None:
    with pytest.raises(UsageError):
        segment_rows(EVENTS, "colour")


def test_ob8_annualization_uses_daily_equity() -> None:
    """OB8 Correct annualization and learning labels: 126 daily periods, 100 to 110, so a square."""
    equity = [100.0] + [105.0] * 125 + [110.0]
    assert len(equity) == 127
    assert annualized_return(equity) == pytest.approx(1.10**2 - 1)  # 0.21
    with pytest.raises(UsageError):
        annualized_return([100.0])


def test_ob8_forecast_shows_held_out_error_and_uncertainty() -> None:
    fs = forecast_summary([0.1, 0.2], [0.0, 0.4])
    assert fs.rmse == pytest.approx(0.025**0.5)
    assert fs.bias == pytest.approx(-0.05)
    assert fs.interval_half_width == pytest.approx(1.96 * 0.025**0.5)
    assert fs.coverage == 1.0 and fs.n == 2
    with pytest.raises(UsageError):
        forecast_summary([], [])


def test_ob8_only_held_out_is_called_out_of_sample_and_nothing_is_validated() -> None:
    assert evidence_label("held_out") == "out-of-sample research result"
    for kind in ("training", "synthetic", "exploration", "retrospective"):
        label = evidence_label(kind)  # type: ignore[arg-type]
        assert not any(w in label for w in ("out-of-sample", "validated", "live"))
    assert "validated" not in evidence_label("held_out")
    with pytest.raises(UsageError):
        evidence_label("live")  # type: ignore[arg-type]

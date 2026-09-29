"""Evidence report for the options sweep (0018 B4).

Pure assembly over injected results. Every number is listed with its sample size, and
while any condition of design 4.6 fails, every number carries those conditions in
words and the report reads ``research/inconclusive``. Nothing here says "validated".

Annualization uses daily equity and ``core.conventions.PERIODS_PER_YEAR``:
``r_ann = (E_T / E_0) ** (P / n) - 1`` for ``n`` daily periods and ``P`` the daily periods per year.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from sobres.core.conventions import PERIODS_PER_YEAR
from sobres.core.errors import UsageError
from sobres.core.options.evaluation import Boundary
from sobres.core.options.score import CalibrationRow

REQUIRED_COMPARISONS = ("cash", "conservative", "midpoint", "stress", "T-1", "T-2")
WORST_N = 10
SEGMENT_KEYS = ("season", "sector", "iv_rank_bucket", "entry_day")
PREDICTION_Z = 1.96

EvidenceKind = Literal["held_out", "training", "synthetic", "exploration", "retrospective"]

_KIND_LABELS: dict[str, str] = {
    "held_out": "out-of-sample research result",
    "training": "in-sample training result",
    "synthetic": "synthetic fixture result",
    "exploration": "exploration sweep result",
    "retrospective": "retrospective event discovery",
}


def evidence_label(kind: EvidenceKind) -> str:
    """Only the held-out block is out-of-sample; nothing here is validated or live."""
    try:
        return _KIND_LABELS[kind]
    except KeyError:
        raise UsageError(f"unknown evidence kind {kind!r}") from None


@dataclass(frozen=True)
class ReportEvent:
    event_id: str
    season: str
    sector: str
    iv_rank_bucket: str
    entry_day: str
    eligible: bool
    filled: bool
    status: Literal["resolved", "unresolved", "breached", "none"]
    net_return_on_debit: float | None = None
    net: float | None = None
    exclusion_reason: str | None = None


@dataclass(frozen=True)
class SegmentRow:
    key: str
    value: str
    n: int
    mean_return: float | None
    hit_rate: float | None


def segment_rows(events: Sequence[ReportEvent], key: str) -> tuple[SegmentRow, ...]:
    """Resolved events grouped by one segment key, each row with its sample size."""
    if key not in SEGMENT_KEYS:
        raise UsageError(f"unknown segment {key!r}")
    groups: dict[str, list[float]] = {}
    for e in events:
        if e.status == "resolved" and e.net_return_on_debit is not None:
            groups.setdefault(getattr(e, key), []).append(e.net_return_on_debit)
    rows = []
    for value in sorted(groups):
        rets = groups[value]
        rows.append(
            SegmentRow(
                key,
                value,
                len(rets),
                sum(rets) / len(rets),
                sum(1 for r in rets if r > 0) / len(rets),
            )
        )
    return tuple(rows)


def evidence_conditions(
    *,
    held_out_seasons: int,
    resolved: int,
    min_resolved: int,
    unresolved: int,
    promotion_rule_passed: bool,
) -> tuple[str, ...]:
    """Failing conditions of design 4.6, each in words (OB6)."""
    out: list[str] = []
    if held_out_seasons <= 1:
        out.append("the held-out block is a single season")
    if resolved < min_resolved:
        out.append(f"only {resolved} resolved events against a minimum of {min_resolved}")
    if unresolved > 0:
        out.append(f"{unresolved} exits are still unresolved")
    if not promotion_rule_passed:
        out.append("the candidate promotion rule is not met")
    return tuple(out)


@dataclass(frozen=True)
class EvidenceReport:
    counts: dict[str, int]
    exclusions: dict[str, int]
    segments: dict[str, tuple[SegmentRow, ...]]
    universe_counts: dict[str, int]
    worst_events: tuple[tuple[str, float], ...]
    comparisons: dict[str, float | None]
    calibration: tuple[CalibrationRow, ...]
    boundaries: tuple[Boundary, ...]
    seed: int
    conditions: tuple[str, ...]
    label: str
    actionable_publication: bool
    content_hash: str
    runtime: dict[str, str] = field(default_factory=dict)

    def lines(self) -> list[str]:
        """One line per number; each carries the failing conditions in words."""
        note = f" [{'; '.join(self.conditions)}]" if self.conditions else ""
        out = [f"label: {self.label}"]
        for k, v in self.counts.items():
            out.append(f"{k}: {v}{note}")
        for k, c in self.comparisons.items():
            out.append(f"comparison {k}: {'n/a' if c is None else f'{c:.4f}'}{note}")
        for key, rows in self.segments.items():
            for r in rows:
                mean = "n/a" if r.mean_return is None else f"{r.mean_return:.4f}"
                out.append(f"segment {key}={r.value}: n={r.n}, mean {mean}{note}")
        for k, v in self.universe_counts.items():
            out.append(f"universe {k}: {v}{note}")
        return out


def build_report(
    events: Sequence[ReportEvent],
    *,
    comparisons: Mapping[str, float | None],
    calibration: Sequence[CalibrationRow],
    universe_counts: Mapping[str, int],
    boundaries: Sequence[Boundary],
    seed: int,
    held_out_seasons: int,
    min_resolved: int,
    promotion_rule_passed: bool = False,
    runtime: Mapping[str, str] | None = None,
) -> EvidenceReport:
    """Assemble the report. The hash covers evidence only, never runtime metadata (OB7)."""
    missing = [c for c in REQUIRED_COMPARISONS if c not in comparisons]
    if missing:
        raise UsageError(f"report is missing comparisons: {', '.join(missing)}")
    resolved = [e for e in events if e.status == "resolved"]
    counts = {
        "attempted": len(events),
        "eligible": sum(1 for e in events if e.eligible),
        "filled": sum(1 for e in events if e.filled),
        "resolved": len(resolved),
        "unresolved": sum(1 for e in events if e.status in ("unresolved", "breached")),
    }
    exclusions = dict(
        sorted(Counter(e.exclusion_reason for e in events if e.exclusion_reason).items())
    )
    worst = sorted(
        (
            (e.event_id, e.net_return_on_debit)
            for e in resolved
            if e.net_return_on_debit is not None
        ),
        key=lambda t: (t[1], t[0]),
    )[:WORST_N]
    conditions = evidence_conditions(
        held_out_seasons=held_out_seasons,
        resolved=counts["resolved"],
        min_resolved=min_resolved,
        unresolved=counts["unresolved"],
        promotion_rule_passed=promotion_rule_passed,
    )
    segments = {k: segment_rows(events, k) for k in SEGMENT_KEYS}
    body = {
        "counts": counts,
        "exclusions": exclusions,
        "segments": {
            k: [[r.value, r.n, r.mean_return, r.hit_rate] for r in rows]
            for k, rows in segments.items()
        },
        "universe": dict(universe_counts),
        "worst": worst,
        "comparisons": {k: comparisons[k] for k in sorted(comparisons)},
        "calibration": [
            [c.decile, c.n, c.score_min, c.score_max, c.median_return, c.mean_return, c.hit_rate]
            for c in calibration
        ],
        "boundaries": [
            [b.name, b.role, b.start.isoformat(), b.end.isoformat()] for b in boundaries
        ],
        "seed": seed,
        "conditions": list(conditions),
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
    return EvidenceReport(
        counts,
        exclusions,
        segments,
        dict(universe_counts),
        tuple(worst),
        {k: comparisons[k] for k in comparisons},
        tuple(calibration),
        tuple(boundaries),
        seed,
        conditions,
        "research/inconclusive" if conditions else "research",
        not conditions,
        digest,
        dict(runtime or {}),
    )


# --- annualization and forecast labels -------------------------------------------


def annualized_return(daily_equity: Sequence[float]) -> float:
    """``(E_T / E_0) ** (P / n) - 1`` from daily equity, never from event counts."""
    if len(daily_equity) < 2:
        raise UsageError("annualizing needs at least two daily equity points")
    if daily_equity[0] <= 0 or daily_equity[-1] <= 0:
        raise UsageError("equity must stay positive to annualize")
    n = len(daily_equity) - 1
    return float((daily_equity[-1] / daily_equity[0]) ** (PERIODS_PER_YEAR["daily"] / n) - 1.0)


@dataclass(frozen=True)
class ForecastSummary:
    n: int
    rmse: float
    bias: float
    interval_half_width: float
    coverage: float
    label: str


def forecast_summary(predicted: Sequence[float], actual: Sequence[float]) -> ForecastSummary:
    """Held-out error, bias and a normal 95% prediction band with its realized coverage."""
    if len(predicted) != len(actual) or not predicted:
        raise UsageError("forecast summary needs equal, non-empty held-out series")
    err = [p - a for p, a in zip(predicted, actual, strict=True)]
    n = len(err)
    rmse = math.sqrt(sum(e * e for e in err) / n)
    half = PREDICTION_Z * rmse
    covered = sum(1 for e in err if abs(e) <= half + 1e-12) / n
    return ForecastSummary(n, rmse, sum(err) / n, half, covered, evidence_label("held_out"))

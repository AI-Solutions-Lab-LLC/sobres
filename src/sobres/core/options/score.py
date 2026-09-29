"""Score version 1, calibration table and the ridge weight challenger (0018 B4).

The score is a weighted mean of seven components, each normalized to 0-1 in a declared
direction from information available before the entry session (design 3). Weights sum
to one, so the score lives on the same 0-1 scale. Version 1 uses equal weights.

A component that cannot be computed scores 0 and is listed as unavailable; it is never
imputed. The score is a research ordering: it cannot override an eligibility gate, and
a threshold is only actionable once the version has a held-out calibration table.

Ridge challenger (Hoerl and Kennard 1970): with centered features ``X`` and target
``y``, ``w = (X'X + lambda I)^-1 X'y``. The penalty is chosen by validation error
inside purged training folds and the fit never sees a held-out event.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from statistics import median

import numpy as np

from sobres.core.errors import UsageError
from sobres.core.options.evaluation import Fold
from sobres.core.options.models import ScoreVersion

COMPONENTS = (
    "ramp_count",
    "median_ramp",
    "spread",
    "liquidity",
    "iv_rank",
    "trend",
    "macro",
)
RAMP_WINDOW = 3
SPREAD_CAP = 0.05
NEAR_HIGH = 0.02
HIGH_IV_RANK = 60.0
DEFAULT_PENALTIES = (0.1, 1.0, 10.0)
DECILES = 10

SCORE_V1 = ScoreVersion(
    1,
    {name: 1.0 / len(COMPONENTS) for name in COMPONENTS},
    "unit-interval-v1",
)


@dataclass(frozen=True)
class ScoreNorms:
    """Training-set constants the normalization needs, recorded with the version."""

    ramp_cap: float  # 90th percentile of prior ramps in the training set, IV points
    volume_ref: float  # 20-session option volume that scores 1
    open_interest_ref: float
    spread_cap: float = SPREAD_CAP


@dataclass(frozen=True)
class ScoreInputs:
    ramp_count: int | None = None
    median_ramp: float | None = None
    rel_spread: float | None = None
    volume_20: float | None = None
    open_interest: float | None = None
    iv_rank: float | None = None
    above_sma20: bool | None = None
    above_sma50: bool | None = None
    dist_to_high: float | None = None  # fraction below the 52-week high
    macro_red_day: bool | None = None


@dataclass(frozen=True)
class ScoreResult:
    score: float
    components: dict[str, float]
    unavailable: tuple[str, ...]
    version: int


def _clip(x: float) -> float:
    return max(0.0, min(1.0, x))


def _log_scaled(x: float, ref: float) -> float:
    return _clip(math.log1p(max(x, 0.0)) / math.log1p(ref))


def component_values(
    inputs: ScoreInputs, norms: ScoreNorms
) -> tuple[dict[str, float], tuple[str, ...]]:
    """Normalize every component to 0-1; an unavailable one scores 0 and is flagged."""
    out: dict[str, float] = {}
    missing: list[str] = []

    def put(name: str, value: float | None) -> None:
        if value is None:
            out[name] = 0.0
            missing.append(name)
        else:
            out[name] = _clip(value)

    put(
        "ramp_count",
        None if inputs.ramp_count is None else inputs.ramp_count / RAMP_WINDOW,
    )
    put(
        "median_ramp",
        None if inputs.median_ramp is None else max(inputs.median_ramp, 0.0) / norms.ramp_cap,
    )
    put(
        "spread",
        None
        if inputs.rel_spread is None
        else 1.0 - min(inputs.rel_spread, norms.spread_cap) / norms.spread_cap,
    )
    if inputs.volume_20 is None or inputs.open_interest is None:
        put("liquidity", None)
    else:
        put(
            "liquidity",
            (
                _log_scaled(inputs.volume_20, norms.volume_ref)
                + _log_scaled(inputs.open_interest, norms.open_interest_ref)
            )
            / 2.0,
        )
    put("iv_rank", None if inputs.iv_rank is None else 1.0 - inputs.iv_rank / 100.0)
    if inputs.above_sma20 is None or inputs.above_sma50 is None:
        put("trend", None)
    else:
        trend = (int(inputs.above_sma20) + int(inputs.above_sma50)) / 2.0
        crowded = (
            inputs.dist_to_high is not None
            and inputs.dist_to_high <= NEAR_HIGH
            and inputs.iv_rank is not None
            and inputs.iv_rank > HIGH_IV_RANK
        )
        put("trend", trend / 2.0 if crowded else trend)
    put("macro", None if inputs.macro_red_day is None else float(not inputs.macro_red_day))
    return out, tuple(missing)


def score_event(
    inputs: ScoreInputs, norms: ScoreNorms, version: ScoreVersion = SCORE_V1
) -> ScoreResult:
    """Weighted mean of the components under the version's recorded weights."""
    total = sum(version.weights.values())
    if abs(total - 1.0) > 1e-9:
        raise UsageError(f"score v{version.version} weights sum to {total}, not 1")
    comps, missing = component_values(inputs, norms)
    score = sum(version.weights[k] * comps[k] for k in COMPONENTS)
    return ScoreResult(score, comps, missing, version.version)


# --- calibration ----------------------------------------------------------------


@dataclass(frozen=True)
class Scored:
    event_id: str
    score: float
    net_return_on_debit: float


@dataclass(frozen=True)
class CalibrationRow:
    decile: int
    n: int
    score_min: float
    score_max: float
    median_return: float
    mean_return: float
    hit_rate: float


def calibration_table(
    held_out: Sequence[Scored], training_ids: Sequence[str] = ()
) -> tuple[CalibrationRow, ...]:
    """Score deciles against realized net return on debit, held-out events only.

    Decile ``d`` holds the events at ranks ``i`` with ``floor(10 i / n) = d - 1`` in
    ascending score order (ties broken by event id). With fewer than ten events some
    deciles are empty; they are omitted, never padded.
    """
    seen = set(training_ids)
    leaked = sorted(s.event_id for s in held_out if s.event_id in seen)
    if leaked:
        raise UsageError(f"calibration uses training events: {', '.join(leaked)}")
    ordered = sorted(held_out, key=lambda s: (s.score, s.event_id))
    n = len(ordered)
    bins: dict[int, list[Scored]] = {}
    for i, s in enumerate(ordered):
        bins.setdefault(i * DECILES // n + 1, []).append(s)
    rows = []
    for d in sorted(bins):
        rets = [s.net_return_on_debit for s in bins[d]]
        rows.append(
            CalibrationRow(
                d,
                len(rets),
                min(s.score for s in bins[d]),
                max(s.score for s in bins[d]),
                float(median(rets)),
                sum(rets) / len(rets),
                sum(1 for r in rets if r > 0) / len(rets),
            )
        )
    return tuple(rows)


@dataclass(frozen=True)
class CandidateStatus:
    above_threshold: bool
    uncalibrated: bool
    actionable: bool
    label: str


def candidate_status(
    score: float,
    threshold: float,
    *,
    calibrated: bool,
    gate_failures: Sequence[str] = (),
) -> CandidateStatus:
    """Mark a candidate. No score, overlay or regression output overrides a gate."""
    above = score >= threshold
    if gate_failures:
        return CandidateStatus(above, not calibrated, False, "blocked: " + ", ".join(gate_failures))
    if above and not calibrated:
        return CandidateStatus(True, True, False, "research: above_threshold, uncalibrated")
    if above:
        return CandidateStatus(True, False, True, "actionable")
    return CandidateStatus(False, not calibrated, False, "research")


# --- ridge challenger -----------------------------------------------------------


@dataclass(frozen=True)
class TrainingRow:
    event_id: str
    components: Mapping[str, float]
    net_return_on_debit: float


@dataclass(frozen=True)
class RidgeFit:
    weights: dict[str, float]
    coefficients: dict[str, float]
    penalty: float
    validation_error: dict[float, float]
    events_seen: tuple[str, ...]


def _matrix(rows: Sequence[TrainingRow]) -> tuple[np.ndarray, np.ndarray]:
    x = np.array([[r.components[c] for c in COMPONENTS] for r in rows], dtype=float)
    y = np.array([r.net_return_on_debit for r in rows], dtype=float)
    return x, y


def _ridge(x: np.ndarray, y: np.ndarray, penalty: float) -> tuple[np.ndarray, float]:
    xm, ym = x.mean(axis=0), float(y.mean())
    xc = x - xm
    w = np.linalg.solve(xc.T @ xc + penalty * np.eye(x.shape[1]), xc.T @ (y - ym))
    return w, ym - float(xm @ w)


def _to_weights(coef: np.ndarray) -> dict[str, float]:
    clipped = np.clip(coef, 0.0, None)
    total = float(clipped.sum())
    if total <= 0.0:
        return dict(SCORE_V1.weights)
    return {name: float(v / total) for name, v in zip(COMPONENTS, clipped, strict=True)}


def fit_ridge_weights(
    rows: Sequence[TrainingRow],
    folds: Sequence[Fold],
    *,
    heldout_ids: Sequence[str] = (),
    penalties: Sequence[float] = DEFAULT_PENALTIES,
) -> RidgeFit:
    """Choose the penalty by purged-fold validation error, then refit on all training rows.

    Negative coefficients are set to zero and the rest scaled to sum to one, so the
    result is a valid weight vector for :func:`score_event`. Raises if any row is a
    held-out event, so the held-out block stays untouched.
    """
    held = set(heldout_ids)
    touched = sorted(r.event_id for r in rows if r.event_id in held)
    if touched:
        raise UsageError(f"ridge fit was handed held-out events: {', '.join(touched)}")
    if not folds:
        raise UsageError("ridge fit needs at least one purged training fold")
    if not penalties:
        raise UsageError("ridge fit needs a penalty grid")
    by_id = {r.event_id: r for r in rows}
    errors: dict[float, float] = {}
    for lam in penalties:
        sq: list[float] = []
        for f in folds:
            tr = [by_id[i] for i in f.train if i in by_id]
            va = [by_id[i] for i in f.validation if i in by_id]
            if not tr or not va:
                continue
            xt, yt = _matrix(tr)
            xv, yv = _matrix(va)
            w, b = _ridge(xt, yt, lam)
            sq.extend(((xv @ w + b - yv) ** 2).tolist())
        if not sq:
            raise UsageError("no fold has both training and validation rows")
        errors[float(lam)] = sum(sq) / len(sq)
    best = min(errors, key=lambda k: (errors[k], k))
    x, y = _matrix(list(rows))
    coef, _ = _ridge(x, y, best)
    return RidgeFit(
        _to_weights(coef),
        {name: float(v) for name, v in zip(COMPONENTS, coef, strict=True)},
        best,
        errors,
        tuple(r.event_id for r in rows),
    )


def check_weights_untouched(fitted_at: datetime, heldout_scored_at: datetime) -> None:
    """A version whose weights changed after the held-out block was scored is rejected."""
    if fitted_at.tzinfo is None or heldout_scored_at.tzinfo is None:
        raise UsageError("timestamps must be timezone aware")
    if fitted_at > heldout_scored_at:
        raise UsageError(
            "weights were touched after the held-out block was scored; "
            "record a new version and evaluate it on fresh data"
        )


# --- overlays -------------------------------------------------------------------


@dataclass(frozen=True)
class OverlayVerdict:
    improves: bool
    reasons: tuple[str, ...]
    retain_result: bool
    may_present_as_improvement: bool


def overlay_verdict(
    *,
    redundant: bool,
    available: bool,
    season_deltas: Sequence[float],
    conservative_delta: float | None,
) -> OverlayVerdict:
    """Judge an overlay on the same events under conservative fills (OB5).

    ``season_deltas`` are the overlay-minus-baseline mean returns per held-out
    season, latest last. The overlay must be positive in each of the latest two
    seasons and in the conservative same-event comparison. A failing overlay keeps
    its result in the report and is never presented as an improvement.
    """
    reasons: list[str] = []
    if redundant:
        reasons.append("redundant with the rule score")
    if not available:
        reasons.append("unavailable for some events")
    latest = list(season_deltas)[-2:]
    if len(latest) < 2 or any(d <= 0 for d in latest):
        reasons.append("not positive across the latest two seasons")
    if conservative_delta is None or conservative_delta <= 0:
        reasons.append("fails the same-event conservative comparison")
    ok = not reasons
    return OverlayVerdict(ok, tuple(reasons), True, ok)

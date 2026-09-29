"""Purged season splits, trial manifests, seeded block bootstrap and the sweep (0018 B4).

Pure math over injected events, returns and a seed. No I/O, no logging, no clock.

Leakage control (design 4.4): outer splits are by earnings season, in time order. An
event is *purged* when its holding interval, widened by the embargo, reaches the start
of any later block, so no training interval overlaps a validation or test interval
(purging and embargo: Lopez de Prado 2018, ch. 7). The embargo is at least the longest
configured holding period, 15 sessions, which is 21 calendar days.

Multiplicity (design 4.3): every cell of the pre-registered grid is evaluated on the
same events. The p-value of the best cell is a bootstrap of the *maximum* mean across
the grid after centering each cell on its own mean (White 2000, reality check):
``T = max_k mean(r_k)``, ``T*_b = max_k mean(r_k[idx_b] - mean(r_k))`` and
``p = (1 + #{T*_b >= T}) / (B + 1)``. Resampling uses circular moving blocks
(Politis and Romano 1992) so serial dependence inside a season survives.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import numpy as np

from sobres.core.errors import UsageError

MAX_HOLD_SESSIONS = 15
MIN_EMBARGO_DAYS = 21  # 15 sessions is 3 calendar weeks
DEFAULT_RESAMPLES = 2000
DEFAULT_BLOCK_LENGTH = 5
DEFAULT_REGIME_START = date(2025, 1, 20)

TrainingMode = Literal["current-regime", "pre-regime"]

# --- purged season splits -------------------------------------------------------


@dataclass(frozen=True)
class SplitEvent:
    """One event's identity and holding interval (entry close to exit close)."""

    event_id: str
    season: str
    entry_day: date
    exit_day: date

    def __post_init__(self) -> None:
        if self.exit_day < self.entry_day:
            raise UsageError(f"{self.event_id}: exit day is before entry day")


@dataclass(frozen=True)
class Boundary:
    name: str
    role: Literal["train", "validation", "test"]
    start: date
    end: date


@dataclass(frozen=True)
class SeasonSplit:
    train: tuple[str, ...]
    validation: tuple[str, ...]
    test: tuple[str, ...]
    purged: tuple[str, ...]
    boundaries: tuple[Boundary, ...]
    embargo_days: int


def check_embargo(embargo_days: int) -> int:
    """Refuse an embargo shorter than the longest holding period."""
    if embargo_days < MIN_EMBARGO_DAYS:
        raise UsageError(
            f"embargo of {embargo_days} days is shorter than the {MAX_HOLD_SESSIONS}-session "
            f"maximum holding period ({MIN_EMBARGO_DAYS} calendar days)"
        )
    return embargo_days


def _season_blocks(events: Sequence[SplitEvent]) -> list[tuple[str, list[SplitEvent]]]:
    by_season: dict[str, list[SplitEvent]] = {}
    for e in events:
        by_season.setdefault(e.season, []).append(e)
    blocks = sorted(by_season.items(), key=lambda kv: min(e.entry_day for e in kv[1]))
    return [(name, sorted(evs, key=lambda e: (e.entry_day, e.event_id))) for name, evs in blocks]


def _start(block: list[SplitEvent]) -> date:
    return min(e.entry_day for e in block)


def _end(block: list[SplitEvent]) -> date:
    return max(e.exit_day for e in block)


def _purge(
    blocks: list[list[SplitEvent]], embargo_days: int
) -> tuple[list[list[SplitEvent]], list[str]]:
    """Drop events whose interval plus embargo reaches any later block's first entry."""
    from datetime import timedelta

    starts = [_start(b) for b in blocks]
    kept: list[list[SplitEvent]] = []
    purged: list[str] = []
    for i, block in enumerate(blocks):
        later = starts[i + 1 :]
        keep: list[SplitEvent] = []
        for e in block:
            if later and any(e.exit_day + timedelta(days=embargo_days) >= s for s in later):
                purged.append(e.event_id)
            else:
                keep.append(e)
        kept.append(keep)
    return kept, purged


def purged_split(
    events: Sequence[SplitEvent],
    *,
    test_seasons: int = 1,
    validation_seasons: int = 1,
    embargo_days: int = MIN_EMBARGO_DAYS,
) -> SeasonSplit:
    """Chronological train / validation / test split by season with purge and embargo.

    The last ``test_seasons`` seasons are the untouched final block, the
    ``validation_seasons`` before them are the inner validation block and everything
    earlier trains. Boundaries are recorded on the result so they can be persisted.
    """
    check_embargo(embargo_days)
    if test_seasons < 1 or validation_seasons < 0:
        raise UsageError("test_seasons must be at least 1 and validation_seasons at least 0")
    blocks = _season_blocks(events)
    if len(blocks) < test_seasons + validation_seasons + 1:
        raise UsageError(
            f"{len(blocks)} season(s) cannot fill {test_seasons} test, "
            f"{validation_seasons} validation and at least one training season"
        )
    n_test_start = len(blocks) - test_seasons
    n_val_start = n_test_start - validation_seasons
    roles: list[Literal["train", "validation", "test"]] = [
        "train" if i < n_val_start else "validation" if i < n_test_start else "test"
        for i in range(len(blocks))
    ]
    kept, purged = _purge([b for _, b in blocks], embargo_days)
    out: dict[str, list[str]] = {"train": [], "validation": [], "test": []}
    for role, block in zip(roles, kept, strict=True):
        out[role].extend(e.event_id for e in block)
    bounds = tuple(
        Boundary(name, role, _start(b), _end(b))
        for (name, b), role in zip(blocks, roles, strict=True)
    )
    return SeasonSplit(
        tuple(out["train"]),
        tuple(out["validation"]),
        tuple(out["test"]),
        tuple(purged),
        bounds,
        embargo_days,
    )


@dataclass(frozen=True)
class Fold:
    train: tuple[str, ...]
    validation: tuple[str, ...]
    purged: tuple[str, ...]


def training_folds(
    events: Sequence[SplitEvent], *, embargo_days: int = MIN_EMBARGO_DAYS
) -> tuple[Fold, ...]:
    """Expanding-window folds over training seasons: season ``k`` validates seasons ``< k``.

    Each fold purges training events whose interval plus embargo reaches the
    validation season, so weights and penalties are chosen without leakage.
    """
    check_embargo(embargo_days)
    blocks = _season_blocks(events)
    folds: list[Fold] = []
    for k in range(1, len(blocks)):
        window = [b for _, b in blocks[: k + 1]]
        kept, purged = _purge(window, embargo_days)
        train = tuple(e.event_id for block in kept[:-1] for e in block)
        if not train:
            continue
        folds.append(Fold(train, tuple(e.event_id for e in kept[-1]), tuple(purged)))
    return tuple(folds)


# --- grid and trial manifest ----------------------------------------------------

DEFAULT_ENTRIES = ("T-15", "T-10", "T-7", "T-5")
DEFAULT_EXITS = ("T-1", "T-2")
DEFAULT_STOPS = ("none", "-50%", "iv_no_expansion")
DEFAULT_TARGETS = ("none", "+100%")
DEFAULT_EXPIRIES = ("after_14d",)
EXPLORATION_EXPIRIES = ("after_14d", "first_after")
DEFAULT_SPREADS = ("abs0.05", "abs0.10", "abs0.20", "rel_mid0.10")
EXPLORATION_ENTRIES = tuple(f"T-{n}" for n in range(15, 4, -1))
EXPLORATION_STOPS = ("none", "-25%", "-50%", "iv_no_expansion")
EXPLORATION_TARGETS = ("none", "+50%", "+100%")

Params = Mapping[str, str]


def cell_id(params: Params) -> str:
    return "|".join(f"{k}={params[k]}" for k in sorted(params))


def build_grid(
    entries: Sequence[str],
    exits: Sequence[str],
    stops: Sequence[str],
    targets: Sequence[str],
    expiries: Sequence[str],
    spreads: Sequence[str],
) -> dict[str, dict[str, str]]:
    grid: dict[str, dict[str, str]] = {}
    for e, x, s, t, ex, sp in itertools.product(entries, exits, stops, targets, expiries, spreads):
        params = {"E": e, "X": x, "stop": s, "target": t, "expiry": ex, "spread": sp}
        grid[cell_id(params)] = params
    return grid


def default_grid() -> dict[str, dict[str, str]]:
    """The pre-registered grid: 4 x 2 x 3 x 2 x 4 = 192 cells (design 4.3).

    The design text lists ``expiry_rule`` in the product but counts 192 cells and 48
    trade cells, which only holds with the expiry rule fixed at ``after_14d``;
    ``first_after`` is a sensitivity and lives in the exploration grid.
    """
    return build_grid(
        DEFAULT_ENTRIES,
        DEFAULT_EXITS,
        DEFAULT_STOPS,
        DEFAULT_TARGETS,
        DEFAULT_EXPIRIES,
        DEFAULT_SPREADS,
    )


def exploration_grid() -> dict[str, dict[str, str]]:
    """The finer grid. Runs only with ``--exploration`` and is never evidence."""
    return build_grid(
        EXPLORATION_ENTRIES,
        DEFAULT_EXITS,
        EXPLORATION_STOPS,
        EXPLORATION_TARGETS,
        EXPLORATION_EXPIRIES,
        DEFAULT_SPREADS,
    )


@dataclass(frozen=True)
class TrialManifest:
    """Every attempted cell, every block boundary and the run settings, hashed."""

    cells: tuple[tuple[str, tuple[tuple[str, str], ...]], ...]
    boundaries: tuple[Boundary, ...]
    seed: int
    block_length: int
    resamples: int
    exploration: bool
    config_hash: str
    label: str = field(default="pre-registered")

    @property
    def n_cells(self) -> int:
        return len(self.cells)

    def as_dict(self) -> dict[str, object]:
        return {
            "config_hash": self.config_hash,
            "label": self.label,
            "seed": self.seed,
            "block_length": self.block_length,
            "resamples": self.resamples,
            "exploration": self.exploration,
            "n_cells": self.n_cells,
            "cells": [{"id": cid, "params": dict(p)} for cid, p in self.cells],
            "boundaries": [
                {
                    "name": b.name,
                    "role": b.role,
                    "start": b.start.isoformat(),
                    "end": b.end.isoformat(),
                }
                for b in self.boundaries
            ],
        }


def build_trial_manifest(
    grid: Mapping[str, Params],
    boundaries: Sequence[Boundary],
    *,
    seed: int,
    block_length: int = DEFAULT_BLOCK_LENGTH,
    resamples: int = DEFAULT_RESAMPLES,
    exploration: bool = False,
) -> TrialManifest:
    """Freeze the trial record. The hash covers cells, boundaries and settings."""
    cells = tuple((cid, tuple(sorted(dict(p).items()))) for cid, p in sorted(grid.items()))
    body = {
        "cells": [[cid, list(map(list, p))] for cid, p in cells],
        "boundaries": [
            [b.name, b.role, b.start.isoformat(), b.end.isoformat()] for b in boundaries
        ],
        "seed": seed,
        "block_length": block_length,
        "resamples": resamples,
        "exploration": exploration,
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
    return TrialManifest(
        cells,
        tuple(boundaries),
        seed,
        block_length,
        resamples,
        exploration,
        digest,
        "exploration" if exploration else "pre-registered",
    )


# --- seeded block bootstrap -----------------------------------------------------


def _check_bootstrap(n: int, block_length: int, resamples: int) -> None:
    if n < 1:
        raise UsageError("bootstrap needs at least one observation")
    if block_length < 1:
        raise UsageError("block length must be at least 1")
    if resamples < 1:
        raise UsageError("resamples must be at least 1")


def block_indices(n: int, block_length: int, resamples: int, seed: int) -> np.ndarray:
    """Circular moving-block resample indices, shape ``(resamples, n)``, seeded."""
    _check_bootstrap(n, block_length, resamples)
    rng = np.random.default_rng(seed)
    n_blocks = math.ceil(n / block_length)
    starts = rng.integers(0, n, size=(resamples, n_blocks))
    idx = (starts[:, :, None] + np.arange(block_length)[None, None, :]) % n
    return idx.reshape(resamples, n_blocks * block_length)[:, :n]


def block_bootstrap_ci(
    values: Sequence[float],
    *,
    block_length: int = DEFAULT_BLOCK_LENGTH,
    resamples: int = DEFAULT_RESAMPLES,
    seed: int,
    level: float = 0.95,
) -> tuple[float, float]:
    """Percentile interval of the mean under the seeded circular block bootstrap."""
    if not 0.0 < level < 1.0:
        raise UsageError("level must be between 0 and 1")
    x = np.asarray(values, dtype=float)
    idx = block_indices(len(x), block_length, resamples, seed)
    means = x[idx].mean(axis=1)
    lo, hi = np.quantile(means, [(1 - level) / 2, 1 - (1 - level) / 2])
    return float(lo), float(hi)


# --- sweep ----------------------------------------------------------------------


@dataclass(frozen=True)
class CellResult:
    cell_id: str
    n: int
    mean: float | None


@dataclass(frozen=True)
class SweepResult:
    cells: tuple[CellResult, ...]
    n_cells: int
    n_events: int
    best_cell: str | None
    best_mean: float | None
    p_value: float | None
    resamples: int
    block_length: int
    seed: int
    exploration: bool
    label: str
    manifest_hash: str


def run_sweep(
    returns: Mapping[str, Sequence[float | None]],
    boundaries: Sequence[Boundary] = (),
    *,
    seed: int,
    block_length: int = DEFAULT_BLOCK_LENGTH,
    resamples: int = DEFAULT_RESAMPLES,
    exploration: bool = False,
) -> SweepResult:
    """Evaluate every cell on identical events and adjust the best cell for the grid.

    ``returns[cell]`` holds one net return on debit per event, in a shared event
    order, with ``None`` where the cell's gates took no trade. The reported p-value
    is the seeded block-bootstrap max-statistic p-value described in the module
    docstring. Every cell is returned, best or not.
    """
    if not returns:
        raise UsageError("a sweep needs at least one cell")
    ids = sorted(returns)
    lengths = {len(returns[c]) for c in ids}
    if len(lengths) != 1:
        raise UsageError("every cell must be evaluated on the same events")
    n = lengths.pop()
    _check_bootstrap(n, block_length, resamples)
    mat = np.array([[np.nan if v is None else float(v) for v in returns[c]] for c in ids])
    counts = (~np.isnan(mat)).sum(axis=1)
    means = np.where(counts > 0, np.nansum(mat, axis=1) / np.maximum(counts, 1), np.nan)
    cells = tuple(
        CellResult(c, int(counts[i]), None if math.isnan(means[i]) else float(means[i]))
        for i, c in enumerate(ids)
    )
    manifest = build_trial_manifest(
        {c: {} for c in ids},
        boundaries,
        seed=seed,
        block_length=block_length,
        resamples=resamples,
        exploration=exploration,
    )
    label = "exploration" if exploration else "pre-registered"
    valid = [i for i in range(len(ids)) if counts[i] > 0]
    if not valid:
        return SweepResult(
            cells, len(ids), n, None, None, None, resamples, block_length, seed, exploration,
            label, manifest.config_hash,
        )  # fmt: skip
    best = max(valid, key=lambda i: (means[i], -i))
    t_obs = float(means[best])
    idx = block_indices(n, block_length, resamples, seed)
    t_star = np.full(resamples, -np.inf)
    for i in valid:
        centered = mat[i] - means[i]
        picked = centered[idx]
        ok = ~np.isnan(picked)
        boot = np.where(ok, picked, 0.0).sum(axis=1) / np.maximum(ok.sum(axis=1), 1)
        boot = np.where(ok.sum(axis=1) > 0, boot, -np.inf)
        t_star = np.maximum(t_star, boot)
    p = (1 + int((t_star >= t_obs - 1e-12).sum())) / (resamples + 1)
    return SweepResult(
        cells, len(ids), n, ids[best], t_obs, p, resamples, block_length, seed, exploration,
        label, manifest.config_hash,
    )  # fmt: skip


def require_evidence(result: SweepResult, purpose: str) -> None:
    """Refuse an exploration sweep as evidence for a threshold or a promotion."""
    if result.exploration:
        raise UsageError(
            f"exploration sweep cannot be used as evidence for {purpose}; "
            "re-run the pre-registered grid"
        )


class HeldOutBlock:
    """Scores the held-out block exactly once, for the cell the owners chose."""

    def __init__(self, returns: Mapping[str, Sequence[float | None]]) -> None:
        self._returns = returns
        self.scored_cell: str | None = None

    def score_once(self, cell: str) -> float | None:
        if self.scored_cell is not None:
            raise UsageError(f"held-out block was already scored for cell {self.scored_cell}")
        if cell not in self._returns:
            raise UsageError(f"unknown cell {cell}")
        self.scored_cell = cell
        vals = [v for v in self._returns[cell] if v is not None]
        return sum(vals) / len(vals) if vals else None


# --- regime window --------------------------------------------------------------


@dataclass(frozen=True)
class RegimePartition:
    mode: TrainingMode
    regime_start: date
    training: tuple[str, ...]
    heldout: tuple[str, ...]
    excluded: tuple[str, ...]
    purged: tuple[str, ...]


def regime_partition(
    events: Sequence[SplitEvent],
    *,
    training: TrainingMode = "current-regime",
    regime_start: date = DEFAULT_REGIME_START,
    embargo_days: int = MIN_EMBARGO_DAYS,
) -> RegimePartition:
    """Split events at the regime start (design 2, OB12).

    ``current-regime``: no event before ``regime_start`` is used for anything; the
    rest is the training pool that season splits then divide. ``pre-regime``: events
    before the start (less those purged by the embargo) fit and select, and the
    regime window is the held-out block, scored once.
    """
    from datetime import timedelta

    check_embargo(embargo_days)
    if training not in ("current-regime", "pre-regime"):
        raise UsageError("--training must be current-regime or pre-regime")
    pre = [e for e in events if e.entry_day < regime_start]
    post = [e for e in events if e.entry_day >= regime_start]
    if training == "current-regime":
        return RegimePartition(
            training,
            regime_start,
            tuple(e.event_id for e in post),
            (),
            tuple(e.event_id for e in pre),
            (),
        )
    limit = timedelta(days=embargo_days)
    keep = [e for e in pre if e.exit_day + limit < regime_start]
    dropped = [e.event_id for e in pre if e.exit_day + limit >= regime_start]
    return RegimePartition(
        training,
        regime_start,
        tuple(e.event_id for e in keep),
        tuple(e.event_id for e in post),
        (),
        tuple(dropped),
    )


@dataclass(frozen=True)
class RegimeFigures:
    regime_only_n: int
    regime_only_mean: float | None
    combined_n: int
    combined_mean: float | None


def regime_figures(returns: Mapping[str, float | None], regime_ids: Sequence[str]) -> RegimeFigures:
    """Regime-only figures beside the combined ones, both from resolved returns."""
    rset = set(regime_ids)
    allv = [v for v in returns.values() if v is not None]
    reg = [v for k, v in returns.items() if k in rset and v is not None]
    return RegimeFigures(
        len(reg),
        sum(reg) / len(reg) if reg else None,
        len(allv),
        sum(allv) / len(allv) if allv else None,
    )

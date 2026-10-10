"""Anytime-valid mixture e-process for a frozen, unlevered quarterly sleeve.

The caller must provide COMPLETED portfolio quarters (including idle cash), not event
returns. Conditional-mean nulls and a lower return bound of -1 are required. Historical
optimization, a retrospective frame, or fewer than ten quarters cannot claim success.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

BETS = (0.125, 0.25, 0.5)


@dataclass(frozen=True)
class Checkpoint:
    quarter: str
    n: int
    success_e: float
    futility_e: float
    max_success_e: float
    max_futility_e: float
    decision: str


def checkpoints(
    quarters: Sequence[tuple[str, float]],
    *,
    delta: float = 0.05,
    alpha: float = 0.05,
    mode: str = "futility",
    success_eligible: bool = False,
) -> list[Checkpoint]:
    """Mixture products in log space; alpha/2 per direction, threshold 2/alpha."""
    if not 0 < delta < 1 or not 0 < alpha < 1 or mode not in ("off", "futility", "both"):
        raise ValueError("invalid sequential monitoring policy")
    labels = [q for q, _ in quarters]
    if labels != sorted(set(labels)):
        raise ValueError("quarter checkpoints must be unique and chronological")
    logs_s, logs_f = np.zeros(3), np.zeros(3)
    out: list[Checkpoint] = []
    max_s = max_f = 1.0
    for i, (quarter, ret) in enumerate(quarters, 1):
        if not math.isfinite(ret) or ret < -1:
            raise ValueError("quarterly unlevered sleeve return must be finite and >= -1")
        z = min(ret, 1.0)
        logs_s += np.log1p(np.asarray(BETS) * z)
        logs_f += np.log1p(np.asarray(BETS) / (1 - delta) * (delta - z))

        # Capping at max finite float preserves threshold decisions and JSON validity.
        def mixture(logs: np.ndarray) -> float:
            top = float(logs.max())
            log_mean = top + math.log(float(np.exp(logs - top).mean()))
            return math.exp(min(log_mean, 709.0))

        es, ef = mixture(logs_s), mixture(logs_f)
        max_s, max_f = max(max_s, es), max(max_f, ef)
        success = i >= 10 and success_eligible and mode == "both" and max_s >= 2 / alpha
        futility = i >= 10 and mode != "off" and max_f >= 2 / alpha
        decision = "continue"
        if success and futility:
            decision = "conflict"
        elif success:
            decision = "success"
        elif futility:
            decision = "futility"
        out.append(Checkpoint(quarter, i, es, ef, max_s, max_f, decision))
        if decision != "continue":
            break
    return out


def infeasible(resolved: int, remaining: int, required: int) -> bool:
    """Outcome-independent upper bound; no significance claim or spending of alpha."""
    return resolved + remaining < required

"""Sample size and power for a mean-return test (0030 design 6).

One-sided test of mean return > 0 at level ``alpha`` with power ``1 - beta`` against a true
edge ``delta`` and per-event sd ``sigma`` (normal approximation; Cohen 1988):

    n_iid = ((z_{1-alpha} + z_{1-beta}) * sigma / delta) ** 2

Events in one earnings season share market moves. With ``m`` events per season and
intraclass correlation ``rho``, the design effect (Kish 1965) is ``DE = 1 + (m - 1) rho``:

    n_required = n_iid * DE,   n_eff = n / DE,
    MDE = (z_{1-alpha} + z_{1-beta}) * sigma * sqrt(DE / n)

``rho`` is the one-way ANOVA estimator over seasons with unequal group sizes:
``rho = (MSB - MSW) / (MSB + (m0 - 1) MSW)`` with
``m0 = (N - sum(n_g^2) / N) / (k - 1)`` (Donner 1986), floored at 0.

Known answer: sigma 0.70, delta 0.05, alpha 0.05, power 0.80 gives z sum 2.4865 and
n_iid = (2.4865 * 14)^2 = 1,211.8, so 1,212; with m = 150 and rho = 0.01, DE = 2.49 and
n_required = 3,018.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from scipy.stats import norm

from sobres.core.errors import UsageError

DEFAULT_EDGES = (0.02, 0.05, 0.10)


@dataclass(frozen=True)
class PowerRow:
    delta: float
    n_iid: int
    n_required: int


@dataclass(frozen=True)
class PowerReport:
    sigma: float
    rho: float
    events_per_season: float
    design_effect: float
    n: int
    n_eff: float
    alpha: float
    power: float
    mde: float
    rows: tuple[PowerRow, ...]

    def required(self, delta: float) -> int:
        return next(r.n_required for r in self.rows if math.isclose(r.delta, delta))

    def underpowered(self, delta: float = 0.05) -> bool:
        return self.n < self.required(delta)


def z_sum(alpha: float, power: float) -> float:
    return float(norm.ppf(1 - alpha) + norm.ppf(power))


def n_iid(sigma: float, delta: float, alpha: float = 0.05, power: float = 0.80) -> float:
    return (z_sum(alpha, power) * sigma / delta) ** 2


def design_effect(events_per_season: float, rho: float) -> float:
    return 1 + (events_per_season - 1) * rho


def icc(groups: Mapping[str, Sequence[float]]) -> float:
    """One-way ANOVA intraclass correlation, floored at zero (Donner 1986)."""
    data = [list(v) for v in groups.values() if len(v) > 0]
    k = len(data)
    total = sum(len(g) for g in data)
    if k < 2 or total <= k:
        return 0.0
    grand = sum(sum(g) for g in data) / total
    ssb = sum(len(g) * (sum(g) / len(g) - grand) ** 2 for g in data)
    ssw = sum(sum((x - sum(g) / len(g)) ** 2 for x in g) for g in data)
    msb = ssb / (k - 1)
    msw = ssw / (total - k)
    m0 = (total - sum(len(g) ** 2 for g in data) / total) / (k - 1)
    denom = msb + (m0 - 1) * msw
    return max(0.0, (msb - msw) / denom) if denom > 0 else 0.0


def power_report(
    sigma: float,
    rho: float,
    events_per_season: float,
    n: int,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
    edges: Sequence[float] = DEFAULT_EDGES,
) -> PowerReport:
    if (
        not math.isfinite(sigma)
        or sigma < 0
        or not 0 <= rho <= 1
        or events_per_season < 1
        or n <= 0
        or not 0 < alpha < 1
        or not 0 < power < 1
        or not edges
        or any(not math.isfinite(d) or d <= 0 for d in edges)
    ):
        raise UsageError(
            "power inputs require finite sigma >= 0, positive n/edges and valid probabilities"
        )
    de = design_effect(events_per_season, rho)
    rows = tuple(
        PowerRow(d, math.ceil(n_iid(sigma, d, alpha, power)),
                 math.ceil(n_iid(sigma, d, alpha, power) * de))
        for d in edges
    )  # fmt: skip
    mde = z_sum(alpha, power) * sigma * math.sqrt(de / n) if n > 0 else math.inf
    return PowerReport(sigma, rho, events_per_season, de, n, n / de, alpha, power, mde, rows)

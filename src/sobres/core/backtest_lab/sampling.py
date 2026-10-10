"""Outcome-blind stratified candidate sampling; current frames stay retrospective."""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from sobres.core.errors import UsageError


@dataclass(frozen=True)
class Candidate:
    event_id: str
    quarter: str
    sector: str
    cap: float

    @property
    def cell(self) -> str:
        band = "5-25B" if self.cap < 25e9 else "25-100B" if self.cap < 100e9 else "100-200B"
        return f"{self.quarter}/{self.sector}/{band}"


@dataclass(frozen=True)
class SampleRow:
    event_id: str
    quarter: str
    cell: str
    population: int
    allocated: int
    selected: bool
    probability: float
    weight: float


def sample(candidates: Sequence[Candidate], *, per_quarter: int, seed: int) -> list[SampleRow]:
    """Minimum two per cell, then largest remainder on remaining population.

    A seeded SHA256 permutation avoids dependence on input order or Python's hash seed.
    No replacement for missing quotes, exclusions or losses. Zero requests a census.
    """
    if per_quarter < 0 or len({c.event_id for c in candidates}) != len(candidates):
        raise UsageError("sampling requires a nonnegative budget and unique event IDs")
    quarters: dict[str, dict[str, list[Candidate]]] = defaultdict(lambda: defaultdict(list))
    for c in candidates:
        if not math.isfinite(c.cap) or c.cap <= 0:
            raise UsageError("sampling requires known positive market caps")
        quarters[c.quarter][c.cell].append(c)
    rows: list[SampleRow] = []
    for quarter, cells in sorted(quarters.items()):
        total = sum(len(v) for v in cells.values())
        budget = min(total, per_quarter or total)
        allocation = {k: min(2, len(v)) for k, v in cells.items()}
        if sum(allocation.values()) > budget:
            raise UsageError(f"{quarter}: sample budget cannot cover two per nonempty cell")
        left = budget - sum(allocation.values())
        remaining = {k: len(v) - allocation[k] for k, v in cells.items()}
        denom = sum(remaining.values())
        quotas = {k: left * v / denom if denom else 0.0 for k, v in remaining.items()}
        floors = {k: math.floor(q) for k, q in quotas.items()}
        for k in sorted(cells, key=lambda k: (-(quotas[k] - floors[k]), k))[
            : left - sum(floors.values())
        ]:
            floors[k] += 1
        for cell, values in sorted(cells.items()):
            n = allocation[cell] + floors[cell]
            ranked = sorted(
                values,
                key=lambda c: (
                    hashlib.sha256(f"{seed}:{c.event_id}".encode()).digest(),
                    c.event_id,
                ),
            )
            selected = {c.event_id for c in ranked[:n]}
            rows.extend(
                SampleRow(
                    c.event_id,
                    quarter,
                    cell,
                    len(values),
                    n,
                    c.event_id in selected,
                    n / len(values),
                    len(values) / n,
                )
                for c in sorted(values, key=lambda c: c.event_id)
            )
    return rows

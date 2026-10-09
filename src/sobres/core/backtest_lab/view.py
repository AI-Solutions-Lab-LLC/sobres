"""Point-in-time access to an event's inputs (0030 design 3).

A strategy reads closes and quotes only through a :class:`PointInTimeView`. Each view has
an ``as_of`` session; a read keyed after it raises :class:`LookaheadError`. The engine moves
``as_of`` forward one session at a time while a position is open, so a decision at a close
can only see that close and earlier ones.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Generic, TypeVar

from sobres.core.errors import SobresError

T = TypeVar("T")


class LookaheadError(SobresError):
    """A strategy asked for information that was not available at its decision time."""

    exit_code = 1


@dataclass(frozen=True)
class PointInTimeView(Generic[T]):
    as_of: date
    series: Mapping[str, Mapping[date, T]]

    def get(self, key: str, day: date) -> T | None:
        if day > self.as_of:
            raise LookaheadError(
                f"read of {key} on {day} after the decision time {self.as_of}",
                hint="a strategy may only read data available at its cutoff",
            )
        return self.series.get(key, {}).get(day)

    def latest(self, key: str) -> tuple[date, T] | None:
        days = [d for d in self.series.get(key, {}) if d <= self.as_of]
        if not days:
            return None
        day = max(days)
        return day, self.series[key][day]

    def advance(self, day: date) -> PointInTimeView[T]:
        if day < self.as_of:
            raise ValueError("a view only moves forward")
        return replace(self, as_of=day)

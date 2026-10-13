"""Search over a strategy's parameters (0030 design 8).

An :class:`Optimizer` proposes parameter sets with ``ask`` and learns from ``tell``. Trial 0
is always the as-is parameter set. The in-house grid and seeded random search need no
dependency; the Optuna TPE adapter lives in ``sobres.solvers.optuna_tpe``.

Objective ``mean_return_lcb``: the 10th percentile of the bootstrap distribution of the mean
return on debit over selection events, so a trial with few trades and a lucky mean does not
win. ``None`` (too few trades) is never the best.
"""

from __future__ import annotations

import random
from collections.abc import Iterator, Sequence
from typing import Protocol

from sobres.core.backtest_lab.params import Params, ParamSpec, grid, params_key

OBJECTIVES = ("mean_return_lcb", "mean_return", "sharpe", "expected_pnl")


class Optimizer(Protocol):
    name: str

    def ask(self) -> Params | None:
        """The next parameter set, or ``None`` when the search space is exhausted."""
        ...

    def tell(self, params: Params, objective: float | None) -> None: ...


class GridOptimizer:
    name = "grid"

    def __init__(self, params: Sequence[ParamSpec], as_is: Params) -> None:
        self._first: Params | None = dict(as_is)
        self._seen = {params_key(as_is)}
        self._it: Iterator[Params] = grid(params)

    def ask(self) -> Params | None:
        if self._first is not None:
            first, self._first = self._first, None
            return first
        for candidate in self._it:
            key = params_key(candidate)
            if key not in self._seen:
                self._seen.add(key)
                return candidate
        return None

    def tell(self, params: Params, objective: float | None) -> None:
        return None


class RandomOptimizer:
    name = "random"

    def __init__(self, params: Sequence[ParamSpec], as_is: Params, seed: int) -> None:
        self._params = tuple(params)
        self._rng = random.Random(seed)
        self._first: Params | None = dict(as_is)
        self._seen = {params_key(as_is)}
        self._space = 1
        for p in params:
            self._space *= len(p.grid())

    def ask(self) -> Params | None:
        if self._first is not None:
            first, self._first = self._first, None
            return first
        if len(self._seen) >= self._space:
            return None
        while True:
            candidate = {p.name: self._rng.choice(p.grid()) for p in self._params}
            key = params_key(candidate)
            if key not in self._seen:
                self._seen.add(key)
                return candidate

    def tell(self, params: Params, objective: float | None) -> None:
        return None


class FixedOptimizer:
    """The as-is parameter set only: a baseline run."""

    name = "none"

    def __init__(self, as_is: Params) -> None:
        self._first: Params | None = dict(as_is)

    def ask(self) -> Params | None:
        first, self._first = self._first, None
        return first

    def tell(self, params: Params, objective: float | None) -> None:
        return None

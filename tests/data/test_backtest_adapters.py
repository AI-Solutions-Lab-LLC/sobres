"""Quote cache (#179) and the Optuna adapter (0030 A1, C1)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from sobres.core.backtest_lab import bracket_call as bc
from sobres.core.options.models import OptionQuote
from sobres.data.options.base import Provenance, QuoteBatch, QuoteObservation, RequestBudget
from sobres.data.options.quote_cache import CachedOptionsSource
from sobres.data.storage.base import Storage

DAY = date(2025, 3, 3)


class _Counting:
    name = "fake"

    def __init__(self) -> None:
        self.asked: list[tuple[str, ...]] = []

    def eod_quotes(self, ids: Any, session: date, budget: RequestBudget) -> QuoteBatch:
        self.asked.append(tuple(ids))
        budget.spend(len(ids))
        now = datetime(2025, 3, 3, 21, tzinfo=UTC)
        obs = tuple(
            QuoteObservation(
                OptionQuote(i, session, 1.0, 1.1, 5, 6, 100.0, now, now, delta=0.5, iv=0.3),
                Provenance("fake", "q", "e", now, "h"),
            )
            for i in ids
            if i != "NOQUOTE"
        )
        return QuoteBatch(obs, len(ids))


def test_second_run_makes_no_quote_requests(storage: Storage) -> None:
    inner = _Counting()
    cache = CachedOptionsSource(inner, storage.observations, today=lambda: date(2026, 1, 1))
    first = cache.eod_quotes(["A", "NOQUOTE"], DAY, RequestBudget())
    second = cache.eod_quotes(["A", "NOQUOTE"], DAY, RequestBudget())
    assert inner.asked == [("A", "NOQUOTE")]  # the empty answer is cached too
    q1, q2 = first.observations[0].quote, second.observations[0].quote
    assert (q2.bid, q2.ask, q2.bid_size, q2.delta, q2.iv) == (q1.bid, q1.ask, 5, 0.5, 0.3)
    assert q2.quoted_at == q1.quoted_at and q2.ingested_at == q1.ingested_at
    assert len(second.observations) == 1 and second.requests_spent == 0


def test_a_session_still_trading_is_not_cached(storage: Storage) -> None:
    inner = _Counting()
    cache = CachedOptionsSource(inner, storage.observations, today=lambda: DAY)
    cache.eod_quotes(["A"], DAY, RequestBudget())
    cache.eod_quotes(["A"], DAY, RequestBudget())
    assert len(inner.asked) == 2


def test_bh28_same_seed_same_trials() -> None:
    """Scenario: BH28 Optuna is reproducible."""
    pytest.importorskip("optuna")
    from sobres.solvers.optuna_tpe import OptunaTPE

    as_is = {p.name: p.default for p in bc.PARAMS}

    def study(seed: int) -> list[dict[str, Any]]:
        opt = OptunaTPE(bc.PARAMS, as_is, seed)
        out = []
        for i in range(20):
            params = opt.ask()
            assert params is not None
            out.append(params)
            opt.tell(params, float(params["entry_offset"]) - i * 0.01)
        return out

    a, b = study(5), study(5)
    assert a == b and a[0] == as_is
    assert study(6) != a

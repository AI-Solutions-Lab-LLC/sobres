"""Close-quote cache for historical option quotes (0030 A1, issue #179).

A closed session's NBBO never changes, so each ``(contract, session)`` is fetched once and
kept as observations in the one database (no second store): datasets ``option_bid``,
``option_ask``, ``option_bid_size``, ``option_ask_size``, ``option_underlying``,
``option_iv`` and ``option_delta`` under the source's provider name, the contract id as
symbol. A contract that
had no quote that session is kept as ``option_missing = 1`` so the empty answer is not
re-requested either. ``sobres cache clear`` removes these like any other cached rows.

Only sessions strictly before today are cached; a session still trading is passed through.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from sobres.core.options.models import OptionContract, OptionQuote
from sobres.data.options.base import (
    Provenance,
    QuoteBatch,
    QuoteObservation,
    RequestBudget,
)
from sobres.data.storage.base import Observation, ObservationQuery, ObservationStore

NEW_YORK = ZoneInfo("America/New_York")
FIELDS = ("bid", "ask", "bid_size", "ask_size", "underlying", "iv", "delta")
MISSING = "option_missing"


class CachedOptionsSource:
    """Wraps an options source; ``eod_quotes`` reads the cache before the provider."""

    def __init__(
        self,
        inner: Any,
        store: ObservationStore,
        *,
        today: Callable[[], date],
    ) -> None:
        self._inner = inner
        self._store = store
        self._today = today
        self._provider = f"{getattr(inner, 'name', 'options')}-quotes"
        self._lock = threading.Lock()
        self.name = getattr(inner, "name", "options")
        self.hits = 0
        self.misses = 0

    @property
    def capabilities(self) -> Any:
        return self._inner.capabilities

    def contracts(self, underlying_id: str, as_of: date, **bounds: Any) -> list[OptionContract]:
        return list(self._inner.contracts(underlying_id, as_of, **bounds))

    def open_interest(self, contract_ids: Sequence[str], session: date) -> dict[str, int]:
        return dict(self._inner.open_interest(contract_ids, session))

    def _read(self, ids: Sequence[str], session: date) -> dict[str, OptionQuote | None]:
        frames = {}
        for name in (*(f"option_{f}" for f in FIELDS), MISSING):
            frames[name] = self._store.read_observations(
                ObservationQuery(self._provider, name, list(ids), session, session)
            )
        out: dict[str, OptionQuote | None] = {}
        stamp = datetime.combine(session, time(16), NEW_YORK)
        for cid in ids:

            def value(name: str, cid: str = cid) -> float | None:
                frame = frames[name]
                if cid not in frame.columns or frame.empty:
                    return None
                v = frame[cid].iloc[0]
                return None if pd.isna(v) else float(v)

            if value(MISSING) == 1.0:
                out[cid] = None
                continue
            bid, ask = value("option_bid"), value("option_ask")
            if bid is None or ask is None:
                continue  # not cached
            out[cid] = OptionQuote(
                cid, session, bid, ask, int(value("option_bid_size") or 0),
                int(value("option_ask_size") or 0), float(value("option_underlying") or 0.0),
                stamp, stamp, delta=value("option_delta"), iv=value("option_iv"),
                source=f"{self.name} (cached)",
            )  # fmt: skip
        return out

    def _write(self, session: date, asked: Sequence[str], got: Sequence[QuoteObservation]) -> None:
        rows: list[Observation] = []
        found = {o.quote.contract_id for o in got}
        for o in got:
            q = o.quote
            values = {
                "bid": q.bid, "ask": q.ask, "bid_size": float(q.bid_size),
                "ask_size": float(q.ask_size), "underlying": q.underlying_price, "iv": q.iv,
                "delta": q.delta,
            }  # fmt: skip
            for f, v in values.items():
                if v is not None:
                    rows.append(Observation(self._provider, f"option_{f}", q.contract_id,
                                            session, float(v)))  # fmt: skip
        for cid in asked:
            if cid not in found:
                rows.append(Observation(self._provider, MISSING, cid, session, 1.0))
        if rows:
            with self._lock:
                self._store.upsert_observations(rows)

    def eod_quotes(
        self, contract_ids: Sequence[str], session: date, budget: RequestBudget
    ) -> QuoteBatch:
        if session >= self._today():
            return self._inner.eod_quotes(contract_ids, session, budget)  # type: ignore[no-any-return]
        cached = self._read(contract_ids, session)
        missing = [c for c in contract_ids if c not in cached]
        with self._lock:
            self.hits += len(contract_ids) - len(missing)
            self.misses += len(missing)
        stamp = datetime.now(UTC)
        observations = [
            QuoteObservation(q, Provenance(self._provider, "options-quotes", "cache", stamp, ""))
            for q in cached.values()
            if q is not None
        ]
        if not missing:
            return QuoteBatch(tuple(observations), 0)
        batch: QuoteBatch = self._inner.eod_quotes(missing, session, budget)
        covered = missing if batch.checkpoint is None else [*batch.checkpoint.covered]
        self._write(session, covered, batch.observations)
        return QuoteBatch((*observations, *batch.observations), batch.requests_spent,
                          batch.checkpoint)  # fmt: skip

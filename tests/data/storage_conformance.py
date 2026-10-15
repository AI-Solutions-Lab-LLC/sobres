"""The shared storage conformance suite: what "a supported backend" means.

Parametrized over ``ADAPTERS`` in ``test_storage_conformance.py``; adding a
backend means one entry there and nothing here. It covers round-tripping every
persisted type, upsert semantics, transaction rollback, a concurrent reader
during a write, migration from every prior schema version, and the exact
exceptions raised on conflict and on constraint violation.

Scenarios: A multi-record write fails (``test_transaction_rolls_back_as_a_unit``).
"""

from __future__ import annotations

import threading
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pandas as pd
import pytest

from sobres.core.errors import ConfigurationError, StorageConflictError, StorageError
from sobres.data.storage.adapters.migrations import CURRENT_VERSION
from sobres.data.storage.base import (
    DateRange,
    FetchRecord,
    GoalRecord,
    JobRecord,
    ModelVersionRecord,
    Observation,
    ObservationQuery,
    PaperPositionRecord,
    PortfolioRecord,
    RecommendationRevisionRecord,
    RunRecord,
    SeriesKey,
    Storage,
    TradeFill,
    TradeIntent,
    TradeOrder,
)

KEY = SeriesKey("test", "prices_adj_close", "AAPL")


def _obs(day: int, value: float, symbol: str = "AAPL") -> Observation:
    return Observation("test", "prices_adj_close", symbol, date(2020, 1, day), value)


class StorageConformance:
    """Subclass with a ``storage`` fixture that yields an opened, empty backend."""

    def test_observation_round_trip(self, storage: Storage) -> None:
        rows = [_obs(2, 1.0), _obs(3, 2.0), _obs(6, float("nan")), _obs(2, 5.0, "MSFT")]
        assert storage.observations.upsert_observations(rows) == 4
        frame = storage.observations.read_observations(
            ObservationQuery(
                "test", "prices_adj_close", ["AAPL", "MSFT"], date(2020, 1, 1), date(2020, 1, 31)
            )
        )
        assert list(frame.columns) == ["AAPL", "MSFT"]
        assert frame.index.name == "date"
        assert frame.index.tz is None
        assert frame.loc["2020-01-02", "AAPL"] == 1.0
        assert frame.loc["2020-01-02", "MSFT"] == 5.0
        assert pd.isna(frame.loc["2020-01-03", "MSFT"])
        assert pd.isna(frame.loc["2020-01-06", "AAPL"])
        assert str(frame.dtypes["AAPL"]) == "float64"

    def test_read_of_empty_range_has_requested_columns(self, storage: Storage) -> None:
        frame = storage.observations.read_observations(
            ObservationQuery("test", "x", ["A", "B"], date(2020, 1, 1), date(2020, 1, 2))
        )
        assert list(frame.columns) == ["A", "B"] and frame.empty
        assert isinstance(frame.index, pd.DatetimeIndex)

    def test_upsert_overwrites_same_identity(self, storage: Storage) -> None:
        storage.observations.upsert_observations([_obs(2, 1.0)])
        storage.observations.upsert_observations([_obs(2, 9.0)])
        frame = storage.observations.read_observations(
            ObservationQuery(
                "test", "prices_adj_close", ["AAPL"], date(2020, 1, 1), date(2020, 1, 31)
            )
        )
        assert len(frame) == 1 and frame.iloc[0, 0] == 9.0
        assert storage.observations.upsert_observations([]) == 0

    def test_fetch_log_round_trips_utc_timestamps(self, storage: Storage) -> None:
        when = datetime(2024, 5, 1, 12, 30, 15, 123456, tzinfo=UTC)
        record = FetchRecord(KEY, DateRange(date(2020, 1, 1), date(2020, 12, 31)), when, 86400)
        storage.observations.record_fetch(record)
        [back] = storage.observations.fetched_ranges(KEY)
        assert back == record
        assert back.fetched_at.tzinfo is not None and back.fetched_at.utcoffset() == timedelta(0)
        assert back.expires_at() == when + timedelta(days=1)
        assert storage.observations.fetched_ranges(SeriesKey("test", "x", "NONE")) == []

    def test_series_meta_json_round_trip(self, storage: Storage) -> None:
        assert storage.observations.get_series_meta(KEY) is None
        meta = {"currency": "GBP", "flags": [{"rule": "x"}], "n": 2, "ok": True}
        storage.observations.put_series_meta(KEY, meta)
        assert storage.observations.get_series_meta(KEY) == meta
        storage.observations.put_series_meta(KEY, {"currency": "USD"})
        assert storage.observations.get_series_meta(KEY) == {"currency": "USD"}

    def test_key_value_round_trip(self, storage: Storage) -> None:
        assert storage.kv.get("missing") is None
        storage.kv.set("a", {"x": [1, 2.5, "s", None, True]})
        storage.kv.set("b", 3)
        assert storage.kv.get("a") == {"x": [1, 2.5, "s", None, True]}
        assert storage.kv.items() == {"a": {"x": [1, 2.5, "s", None, True]}, "b": 3}
        storage.kv.set("b", 4)
        assert storage.kv.get("b") == 4
        deleted = storage.kv.delete("b")
        assert deleted is True
        assert storage.kv.get("b") is None
        deleted_again = storage.kv.delete("b")
        assert deleted_again is False

    def test_transaction_rolls_back_as_a_unit(self, storage: Storage) -> None:
        def aborted_write() -> None:
            with storage.transaction():
                storage.kv.set("inside", 1)
                storage.observations.upsert_observations([_obs(2, 1.0)])
                raise RuntimeError("abort")

        with pytest.raises(RuntimeError, match="abort"):
            aborted_write()
        assert storage.kv.get("inside") is None
        assert storage.observations.cache_stats().entries == 0
        with storage.transaction():
            storage.kv.set("kept", 1)
            with storage.transaction():  # nested joins the outer unit
                storage.kv.set("nested", 2)
        assert storage.kv.get("kept") == 1 and storage.kv.get("nested") == 2

    def test_conflict_raises_translated_error(self, storage: Storage) -> None:
        when = datetime.now(UTC)
        record = FetchRecord(KEY, DateRange(date(2020, 1, 1), date(2020, 1, 2)), when, 1)
        storage.observations.record_fetch(record)
        storage.observations.record_fetch(record)  # ids are application-generated: no clash
        with pytest.raises(StorageConflictError):
            storage.duplicate_kv_insert("dup")  # type: ignore[attr-defined]

    def test_constraint_violation_raises_translated_error(self, storage: Storage) -> None:
        from sobres.core.errors import StorageConstraintError

        with pytest.raises(StorageConstraintError):
            storage.null_violation()  # type: ignore[attr-defined]

    def test_concurrent_reader_during_write(self, storage: Storage) -> None:
        storage.observations.upsert_observations([_obs(2, 1.0)])
        seen: list[int] = []

        def reader() -> None:
            seen.append(storage.observations.cache_stats().entries)

        with storage.transaction():
            storage.observations.upsert_observations([_obs(d, float(d)) for d in range(3, 20)])
            t = threading.Thread(target=reader)
            t.start()
            t.join(timeout=10)
        assert seen and seen[0] >= 1

    def test_migration_from_every_prior_version(self, storage: Storage) -> None:
        assert storage.schema_version() == CURRENT_VERSION
        assert storage.code_schema_version() == CURRENT_VERSION
        assert storage.pending_migrations() == []
        assert storage.migrate() == []

    def test_newer_schema_than_code_refuses(self, storage: Storage) -> None:
        storage.bump_schema_version(CURRENT_VERSION + 5)  # type: ignore[attr-defined]
        with pytest.raises(ConfigurationError) as exc:
            storage.pending_migrations()
        assert "sobres upgrade" in str(exc.value)
        with pytest.raises(ConfigurationError):
            storage.migrate()

    def test_clear_observations_scoped_by_provider(self, storage: Storage) -> None:
        storage.observations.upsert_observations([_obs(2, 1.0)])
        storage.observations.upsert_observations(
            [Observation("other", "d", "S", date(2020, 1, 2), 1.0)]
        )
        storage.observations.record_fetch(
            FetchRecord(KEY, DateRange(date(2020, 1, 1), date(2020, 1, 2)), datetime.now(UTC), 1)
        )
        storage.observations.put_series_meta(KEY, {"a": 1})
        storage.kv.set("user", "row")
        assert storage.observations.clear_observations("test") == 3
        assert storage.observations.cache_stats().entries == 1
        assert storage.kv.get("user") == "row"
        assert storage.observations.clear_observations() == 1
        assert storage.observations.cache_stats().entries == 0

    def test_cache_stats_and_info(self, storage: Storage) -> None:
        stats = storage.observations.cache_stats()
        assert stats.entries == 0 and stats.series == 0 and stats.oldest_fetch is None
        storage.observations.upsert_observations([_obs(2, 1.0), _obs(3, 1.0), _obs(2, 1.0, "MSFT")])
        when = datetime(2024, 1, 1, tzinfo=UTC)
        storage.observations.record_fetch(
            FetchRecord(KEY, DateRange(date(2020, 1, 1), date(2020, 1, 2)), when, 1)
        )
        stats = storage.observations.cache_stats()
        assert stats.entries == 3 and stats.series == 2 and stats.oldest_fetch == when
        info = storage.info()
        assert info.schema_version == CURRENT_VERSION
        assert info.table_rows["observation"] == 3
        assert info.backend == storage.backend


# ------------------------------------------------------------------ 0003 repositories


def _portfolio(
    name: str = "core", weights: tuple[float, ...] | None = (0.6, 0.4)
) -> PortfolioRecord:
    return PortfolioRecord(name=name, tickers=("AAPL", "MSFT"), weights=weights)


class ApplicationStateConformance:
    """Portfolios, watchlists, goals, runs and jobs behind the same port."""

    def test_portfolio_round_trip_and_conflict(self, storage: Storage) -> None:
        saved = storage.portfolios.save(_portfolio())
        assert saved.tickers == ("AAPL", "MSFT") and saved.weights == (0.6, 0.4)
        assert saved.created_at is not None and saved.created_at.tzinfo is not None
        with pytest.raises(StorageConflictError):
            storage.portfolios.save(_portfolio(weights=None))
        replaced = storage.portfolios.save(_portfolio(weights=None), force=True)
        assert replaced.weights is None and replaced.created_at == saved.created_at
        assert replaced.updated_at is not None and replaced.updated_at >= saved.created_at
        assert [p.name for p in storage.portfolios.list()] == ["core"]
        assert storage.portfolios.get("missing") is None
        assert storage.portfolios.delete("core") is True
        assert storage.portfolios.delete("core") is False

    def test_watchlist_add_is_idempotent(self, storage: Storage) -> None:
        first = storage.watchlists.add("tech", ["nvda", "AMD"])
        assert first.symbols == ("NVDA", "AMD")
        again = storage.watchlists.add("tech", ["AMD", "INTC"])
        assert again.symbols == ("NVDA", "AMD", "INTC")
        assert [w.name for w in storage.watchlists.list()] == ["tech"]
        trimmed = storage.watchlists.remove("tech", ["nvda"])
        assert trimmed is not None and trimmed.symbols == ("AMD", "INTC")
        assert storage.watchlists.remove("absent", ["X"]) is None
        assert storage.watchlists.delete("tech") is True and storage.watchlists.get("tech") is None

    def test_goal_round_trip(self, storage: Storage) -> None:
        goal = GoalRecord(name="fire", kind="retire", params={"income": 200000, "real": True})
        saved = storage.goals.save(goal)
        assert saved.params == goal.params and saved.kind == "retire"
        with pytest.raises(StorageConflictError):
            storage.goals.save(goal)
        updated = storage.goals.save(GoalRecord("fire", "retire", {"income": 1}), force=True)
        assert updated.params == {"income": 1}
        assert [g.name for g in storage.goals.list()] == ["fire"]
        assert storage.goals.delete("fire") and storage.goals.get("fire") is None

    def test_run_history_newest_first(self, storage: Storage) -> None:
        for i in range(3):
            storage.runs.record(
                RunRecord(
                    id=f"r{i}",
                    command="optimize.markowitz" if i < 2 else "optimize.risk",
                    params={"tickers": ["AAPL"], "n": i},
                    result={"sharpe": i / 10},
                    summary=f"run {i}",
                    estimators={"covariance": "ledoit_wolf"},
                    window={"start": "2020-01-01", "end": "2020-12-31"},
                    created_at=datetime(2024, 1, 1 + i, tzinfo=UTC),
                )
            )
        listed = storage.runs.list()
        assert [r.id for r in listed] == ["r2", "r1", "r0"]
        assert [r.id for r in storage.runs.list(limit=1)] == ["r2"]
        assert [r.id for r in storage.runs.list(command="optimize.risk")] == ["r2"]
        got = storage.runs.get("r1")
        assert (
            got is not None
            and got.params["n"] == 1
            and got.estimators["covariance"] == "ledoit_wolf"
        )
        with pytest.raises(StorageConflictError):
            storage.runs.record(RunRecord("r1", "x", {}, {}, ""))
        assert storage.runs.delete("r1") and storage.runs.get("r1") is None

    def test_job_lifecycle(self, storage: Storage) -> None:
        from sobres.core.errors import StorageError

        job = storage.jobs.create(JobRecord(id="j1", command="optimize.backtest", params={"a": 1}))
        assert job.state == "queued" and job.progress == 0.0 and job.finished_at is None
        assert storage.jobs.next_queued() is not None and storage.jobs.next_queued().id == "j1"  # type: ignore[union-attr]
        running = storage.jobs.update("j1", state="running", progress=0.5, run_id="abc")
        assert running.state == "running" and running.progress == 0.5 and running.run_id == "abc"
        assert storage.jobs.next_queued() is None
        done = storage.jobs.update("j1", state="succeeded", result={"ok": True})
        assert done.finished_at is not None and done.result == {"ok": True}
        assert [j.id for j in storage.jobs.list(state="succeeded")] == ["j1"]
        with pytest.raises(ValueError):
            storage.jobs.update("j1", bogus=1)
        with pytest.raises(StorageError):
            storage.jobs.update("nope", state="failed")
        assert storage.jobs.get("nope") is None

    def test_cache_clear_never_touches_user_rows(self, storage: Storage) -> None:
        storage.portfolios.save(_portfolio())
        storage.watchlists.add("w", ["A"])
        storage.goals.save(GoalRecord("g", "goal", {}))
        storage.runs.record(RunRecord("r", "c", {}, {}, "s"))
        storage.jobs.create(JobRecord("j", "c", {}))
        storage.observations.upsert_observations([_obs(2, 1.0)])
        assert storage.observations.clear_observations() == 1
        assert storage.portfolios.get("core") and storage.watchlists.get("w")
        assert storage.goals.get("g") and storage.runs.get("r") and storage.jobs.get("j")

    def test_info_counts_every_table(self, storage: Storage) -> None:
        info = storage.info()
        for table in (
            "model_version",
            "model_event",
            "score_threshold",
            "recommendation_pointer",
            "recommendation_revision",
            "paper_position",
            "job_lease",
            "portfolio",
            "watchlist",
            "goal",
            "run",
            "job",
            "observation",
            "trade_intent",
            "trade_order",
            "trade_fill",
        ):
            assert table in info.table_rows

    # ------------------------------------------------------------ 0016 trading

    def test_trade_intent_orders_and_fills_round_trip(self, storage: Storage) -> None:
        """Scenario: Durable intent before submission. Scenario: Duplicate confirmation
        is refused. Scenario: Durable history."""
        intent = storage.trades.save_intent(
            TradeIntent(
                id="i1",
                kind="rebalance",
                broker="fake",
                account_id="A1",
                environment="paper",
                plan_hash="abc",
                plan={"budget": 1000},
                portfolio="core",
            )
        )
        assert intent.state == "confirmed" and intent.created_at is not None
        assert intent.created_at.tzinfo is not None
        with pytest.raises(StorageConflictError):  # same plan, account and environment
            storage.trades.save_intent(
                TradeIntent("i2", "rebalance", "fake", "A1", "paper", "abc", {})
            )
        other_env = storage.trades.save_intent(
            TradeIntent("i3", "rebalance", "fake", "A1", "live", "abc", {})
        )
        assert other_env.environment == "live"
        assert storage.trades.find_intent("abc", "fake", "A1", "paper") is not None
        assert storage.trades.find_intent("abc", "fake", "A2", "paper") is None
        order = storage.trades.save_order(
            TradeOrder(id="i1-01", intent_id="i1", symbol="AAPL", side="buy", quantity=6.0)
        )
        assert order.status == "new" and order.broker_order_id is None
        assert [o.id for o in storage.trades.list_orders(open_only=True)] == ["i1-01"]
        filled = storage.trades.update_order(
            "i1-01",
            status="filled",
            broker_order_id="b1",
            filled_quantity=6.0,
            filled_avg_price=100.0,
        )
        assert filled.filled_avg_price == 100.0 and filled.updated_at is not None
        assert storage.trades.list_orders(open_only=True) == []
        assert [o.id for o in storage.trades.list_orders("i1")] == ["i1-01"]
        with pytest.raises(ValueError):
            storage.trades.update_order("i1-01", bogus=1)
        with pytest.raises(StorageError):
            storage.trades.update_order("nope", status="filled")
        reconciled = storage.trades.update_intent("i1", state="reconciled")
        assert reconciled.state == "reconciled"
        assert [i.id for i in storage.trades.list_intents()][:1] == ["i3"]
        when = datetime(2026, 9, 16, 20, 0, tzinfo=UTC)
        fill = TradeFill("f1", "b1", "AAPL", "buy", 6.0, 100.0, when, "broker", "i1-01")
        assert storage.trades.add_fills([fill]) == 1
        assert storage.trades.add_fills([fill]) == 0  # already present: idempotent
        listed = storage.trades.list_fills("AAPL")
        assert len(listed) == 1 and listed[0].filled_at == when and listed[0].order_id == "i1-01"
        assert storage.trades.list_fills("MSFT") == []

    def test_cache_clear_preserves_trading_records(self, storage: Storage) -> None:
        """Scenario: Durable history."""
        storage.trades.save_intent(TradeIntent("i9", "close", "fake", "A1", "paper", "zzz", {}))
        storage.observations.upsert_observations([_obs(2, 1.0)])
        storage.observations.clear_observations()
        assert storage.trades.get_intent("i9") is not None


# ------------------------------------------------------------ 0018 options

T0 = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)


def _strategy(version: int, **spec: object) -> ModelVersionRecord:
    return ModelVersionRecord("strategy", "iv-ramp-long-call", version, spec or {"entry": "T-10"})


def _score(version: int) -> ModelVersionRecord:
    return ModelVersionRecord("score", "score", version, {"weights": {"ramp": 1.0}})


def _rev(
    revision: int, *, status: str = "published", checksum: str | None = None, **more: object
) -> RecommendationRevisionRecord:
    return RecommendationRevisionRecord(
        security_id="XYZ",
        fiscal_quarter="2026Q3",
        revision=revision,
        status=status,
        payload={"contract": "XYZ261120C00100000", "max_debit": 220.65},
        artifact_id=f"art-{revision}",
        checksum=checksum or f"sum-{revision}",
        expires_at=more.get("expires_at"),  # type: ignore[arg-type]
    )


def _position(pid: str, *, price: float = 2.2, deadline: date | None = None) -> PaperPositionRecord:
    return PaperPositionRecord(
        id=pid,
        security_id="XYZ",
        fiscal_quarter="2026Q3",
        contract_id="XYZ261120C00100000",
        contracts=1,
        entry_session=date(2026, 10, 12),
        entry_price=price,
        exit_deadline=deadline or date(2026, 10, 26),
        commission=0.65,
        actor="jj",
    )


class OptionsOperationalConformance:
    """Repositories added by 0018 C1; every backend must satisfy the same contract."""

    def test_versions_are_immutable_and_saving_never_promotes(self, storage: Storage) -> None:
        """OP3 Publish, promote and roll back: a retraining run alone neither promotes nor
        creates a model-change event."""
        saved = storage.models.save(_strategy(1))
        assert saved.state == "draft" and saved.created_at is not None
        assert storage.models.save(_strategy(1)).created_at == saved.created_at  # same spec
        with pytest.raises(StorageConflictError):
            storage.models.save(_strategy(1, entry="T-9"))
        storage.models.save(_strategy(2))
        storage.models.set_state("strategy", "iv-ramp-long-call", 2, "evaluated", {"passed": True})
        assert storage.models.current("strategy", "iv-ramp-long-call") is None
        assert storage.models.events() == []
        assert [m.version for m in storage.models.list("strategy")] == [1, 2]
        with pytest.raises(ValueError):
            storage.models.save(ModelVersionRecord("strategy", "x", 1, {}, state="promoted"))
        with pytest.raises(ValueError):
            storage.models.set_state("strategy", "iv-ramp-long-call", 2, "promoted")

    def test_promote_and_roll_back_pin_evidence_with_one_event(self, storage: Storage) -> None:
        """OP3 Publish, promote and roll back: one logical event per owner action, with actor,
        reason and the pinned evidence."""
        name = "iv-ramp-long-call"
        for v in (1, 2):
            storage.models.save(_strategy(v))
        with pytest.raises(StorageError):  # a draft is not promotable
            storage.models.promote(
                "strategy",
                name,
                1,
                actor="jj",
                reason="r",
                event_id="e0",
                evidence={"passed": True},
            )
        storage.models.set_state("strategy", name, 1, "evaluated", {"passed": True})
        storage.models.set_state("strategy", name, 2, "evaluated", {"passed": False})
        with pytest.raises(StorageError):  # evaluated but not passing
            storage.models.promote("strategy", name, 2, actor="jj", reason="r", event_id="e0")
        with pytest.raises(ValueError):
            storage.models.promote("strategy", name, 1, actor="", reason="r", event_id="e0")
        first = storage.models.promote(
            "strategy",
            name,
            1,
            actor="jj",
            reason="held-out table passes",
            event_id="e1",
            evidence={"data_checksum": "abc", "config_hash": "def"},
        )
        assert first.action == "promote" and first.actor == "jj" and first.version == 1
        current = storage.models.current("strategy", name)
        assert current is not None and current.version == 1
        assert current.evidence["data_checksum"] == "abc"
        # replaying the same logical event changes nothing and adds no second event
        assert (
            storage.models.promote("strategy", name, 1, actor="jj", reason="again", event_id="e1")
            == first
        )
        assert len(storage.models.events("strategy", name)) == 1
        # promote v2 once it passes, retiring v1, then roll back to v1
        storage.models.set_state("strategy", name, 2, "evaluated", {"passed": True})
        storage.models.promote("strategy", name, 2, actor="jj", reason="better", event_id="e2")
        assert storage.models.get("strategy", name, 1).state == "retired"  # type: ignore[union-attr]
        back = storage.models.rollback(
            "strategy", name, 1, actor="jj", reason="v2 drift", event_id="e3"
        )
        assert back.action == "rollback" and back.detail["previous_version"] == 2
        assert storage.models.current("strategy", name).version == 1  # type: ignore[union-attr]
        assert [e.action for e in storage.models.events("strategy", name)] == [
            "promote",
            "promote",
            "rollback",
        ]
        with pytest.raises(StorageError):  # v2 was retired by the rollback but cannot skip ahead
            storage.models.rollback("strategy", name, 9, actor="jj", reason="r", event_id="e4")

    def test_threshold_set_records_owner_and_one_event(self, storage: Storage) -> None:
        """EO10 threshold set: actor, reason and score version recorded, one model-change event."""
        with pytest.raises(StorageError):
            storage.thresholds.set(1, 0.7, actor="jj", reason="r", event_id="t0")
        storage.models.save(_score(1))
        with pytest.raises(ValueError):
            storage.thresholds.set(1, 1.5, actor="jj", reason="r", event_id="t0")
        with pytest.raises(ValueError):
            storage.thresholds.set(1, 0.7, actor="jj", reason=" ", event_id="t0")
        rec = storage.thresholds.set(1, 0.7, actor="jj", reason="calibrated", event_id="t1")
        assert (rec.score_version, rec.threshold, rec.actor) == (1, 0.7, "jj")
        assert storage.thresholds.set(1, 0.7, actor="jj", reason="x", event_id="t1") == rec
        storage.thresholds.set(1, 0.65, actor="jj", reason="tighter", event_id="t2")
        assert storage.thresholds.get(1).threshold == 0.65  # type: ignore[union-attr]
        assert storage.thresholds.get(2) is None and len(storage.thresholds.list()) == 1
        events = storage.models.events("score")
        assert [e.detail["previous"] for e in events] == [None, 0.7]

    def test_publish_moves_the_pointer_only_after_verification(self, storage: Storage) -> None:
        """OP5 Crash during publication: readers see the prior complete revision or the new
        complete one, never a pointer to unverified content."""
        first = storage.recommendations.publish(_rev(1))
        assert first.revision == 1 and first.created_at is not None
        with pytest.raises(StorageError):
            storage.recommendations.publish(_rev(2), verify=lambda rec: False)
        current = storage.recommendations.current("XYZ", "2026Q3")
        assert current is not None and current.revision == 1
        assert len(storage.recommendations.history("XYZ", "2026Q3")) == 1
        with pytest.raises(StorageConflictError):  # no gaps in the revision chain
            storage.recommendations.publish(_rev(3))
        storage.recommendations.publish(_rev(2), verify=lambda rec: rec.artifact_id == "art-2")
        assert storage.recommendations.current("XYZ", "2026Q3").revision == 2  # type: ignore[union-attr]

    def test_replayed_publication_is_not_duplicated(self, storage: Storage) -> None:
        """OP5 Crash during publication: recovery does not duplicate the logical publication,
        and orphan cleanup can see which artifacts are referenced."""
        storage.recommendations.publish(_rev(1))
        again = storage.recommendations.publish(_rev(1))  # the retry after a crash
        assert again.revision == 1
        assert len(storage.recommendations.history("XYZ", "2026Q3")) == 1
        with pytest.raises(StorageConflictError):
            storage.recommendations.publish(_rev(1, checksum="different"))
        assert storage.recommendations.referenced_artifacts() == {"art-1"}  # art-9 is an orphan

    def test_revision_expiry_and_invalidation_keep_history(self, storage: Storage) -> None:
        """OP4 Revision, expiry and stale inputs: state changes are retained history and an
        expired or invalidated candidate is not actionable."""
        soon = T0 + timedelta(days=1)
        storage.recommendations.publish(_rev(1, expires_at=soon))
        assert [r.revision for r in storage.recommendations.list_current(actionable_at=T0)] == [1]
        storage.recommendations.publish(_rev(2, status="revised", expires_at=soon))
        assert storage.recommendations.expire_due(T0) == []
        expired = storage.recommendations.expire_due(soon + timedelta(seconds=1))
        assert [r.status for r in expired] == ["expired"] and expired[0].revision == 3
        assert storage.recommendations.expire_due(soon + timedelta(days=9)) == []
        assert storage.recommendations.list_current(actionable_at=T0) == []
        assert [r.status for r in storage.recommendations.history("XYZ", "2026Q3")] == [
            "published",
            "revised",
            "expired",
        ]
        storage.recommendations.publish(_rev(4, expires_at=None))
        moved = storage.recommendations.transition(
            "XYZ", "2026Q3", "invalidated", reason="release moved earlier"
        )
        assert moved.status == "invalidated" and moved.reason == "release moved earlier"
        assert moved.payload == _rev(4).payload and not moved.actionable_at(T0)
        same = storage.recommendations.transition("XYZ", "2026Q3", "invalidated", reason="again")
        assert same.revision == moved.revision  # no duplicate history row
        with pytest.raises(StorageError):
            storage.recommendations.transition("NOPE", "2026Q3", "expired", reason="r")
        with pytest.raises(ValueError):
            storage.recommendations.transition("XYZ", "2026Q3", "published", reason="r")

    def test_overdue_paper_position_keeps_consuming_capacity(self, storage: Storage) -> None:
        """EO8 Exit deadline without confirmation: the position stays open and overdue and its
        debit stays committed until the user records the closure."""
        pos = storage.paper_positions.record(_position("p1"))
        assert pos.state == "open" and pos.committed == pytest.approx(220.65)
        past_deadline = date(2026, 10, 30)
        assert pos.status(date(2026, 10, 26)) == "open"
        assert pos.status(past_deadline) == "overdue"
        assert storage.paper_positions.get("p1").state == "open"  # type: ignore[union-attr]
        assert storage.paper_positions.committed_debit() == pytest.approx(220.65)
        with pytest.raises(StorageError):
            storage.paper_positions.close(
                "nope", exit_session=past_deadline, exit_price=1.0, actor="jj"
            )
        with pytest.raises(ValueError):
            storage.paper_positions.close(
                "p1", exit_session=date(2026, 10, 1), exit_price=1.0, actor="jj"
            )
        closed = storage.paper_positions.close(
            "p1", exit_session=date(2026, 10, 27), exit_price=1.1, actor="jj", note="late"
        )
        assert closed.state == "closed" and closed.status(past_deadline) == "closed"
        with pytest.raises(StorageConflictError):
            storage.paper_positions.close(
                "p1", exit_session=date(2026, 10, 28), exit_price=1.0, actor="jj"
            )
        assert storage.paper_positions.committed_debit() == 0.0

    def test_paper_cash_accounting_keeps_losses(self, storage: Storage) -> None:
        """EO7 Cap validation and cash accounting: exited losses reduce reusable cash rather
        than reset the sleeve, and open positions hold their debit once."""
        storage.paper_positions.record(_position("p1", price=2.2))
        storage.paper_positions.record(_position("p2", price=3.1))
        with pytest.raises(StorageConflictError):
            storage.paper_positions.record(_position("p1"))
        assert storage.paper_positions.committed_debit() == pytest.approx(220.65 + 310.65)
        storage.paper_positions.close(
            "p1", exit_session=date(2026, 10, 20), exit_price=1.2, actor="jj"
        )
        # (1.2 - 2.2) * 100 - 0.65 = -100.65 realized; only p2 still holds cash
        assert storage.paper_positions.realized_pnl() == pytest.approx(-100.65)
        assert storage.paper_positions.committed_debit() == pytest.approx(310.65)
        sleeve = 5000.0
        available = (
            sleeve
            + storage.paper_positions.realized_pnl()
            - storage.paper_positions.committed_debit()
        )
        assert available == pytest.approx(4588.70)
        assert [p.id for p in storage.paper_positions.list("open")] == ["p2"]

    def test_paper_position_ivs_round_trip(self, storage: Storage) -> None:
        """0029 PT3 storage: IV at purchase, target IV and the note round-trip; a position
        recorded without them reads back NULL, and closing keeps them."""
        from dataclasses import replace

        saved = storage.paper_positions.record(
            replace(_position("p1"), iv_at_purchase=0.4511, target_iv=0.4731)
        )
        assert (saved.iv_at_purchase, saved.target_iv, saved.iv_note) == (0.4511, 0.4731, None)
        bare = storage.paper_positions.record(_position("p2"))
        assert (bare.iv_at_purchase, bare.target_iv, bare.iv_note) == (None, None, None)
        noted = storage.paper_positions.record(replace(_position("p3"), iv_note="Dividend"))
        assert noted.iv_at_purchase is None and noted.iv_note == "Dividend"
        closed = storage.paper_positions.close(
            "p1", exit_session=date(2026, 10, 20), exit_price=1.0, actor="jj"
        )
        assert (closed.iv_at_purchase, closed.target_iv) == (0.4511, 0.4731)
        listed = {p.id: p for p in storage.paper_positions.list()}
        assert listed["p3"].iv_note == "Dividend" and listed["p2"].target_iv is None

    def test_paper_position_target_and_strategy_round_trip(self, storage: Storage) -> None:
        """0031 MX16 storage: the target price and strategy saved at record round-trip and
        survive a close; a position recorded without them reads back NULL."""
        from dataclasses import replace

        managed = storage.paper_positions.record(
            replace(_position("m1"), target_price=6.0, strategy="max-itm-call")
        )
        assert (managed.target_price, managed.strategy) == (6.0, "max-itm-call")
        bare = storage.paper_positions.record(_position("m2"))
        assert (bare.target_price, bare.strategy) == (None, None)
        closed = storage.paper_positions.close(
            "m1", exit_session=date(2026, 10, 20), exit_price=5.5, actor="jj"
        )
        assert (closed.target_price, closed.strategy) == (6.0, "max-itm-call")

    def test_job_lease_claim_heartbeat_and_takeover(self, storage: Storage) -> None:
        for jid in ("j1", "j2"):
            storage.jobs.create(JobRecord(jid, "options.sweep", {}))
        a = storage.job_leases.claim("worker-a", 60, now=T0)
        assert a is not None and a.id == "j1" and a.state == "running"
        lease = storage.job_leases.lease("j1")
        assert lease is not None and lease.owner == "worker-a"
        assert lease.expires_at == T0 + timedelta(seconds=60)
        b = storage.job_leases.claim("worker-b", 60, now=T0)
        assert b is not None and b.id == "j2"
        assert storage.job_leases.claim("worker-c", 60, now=T0) is None  # both leased, none lapsed
        assert storage.job_leases.heartbeat("j1", "worker-a", 60, now=T0 + timedelta(seconds=30))
        assert not storage.job_leases.heartbeat("j1", "worker-b", 60, now=T0)
        # j2's lease lapses; j1 was extended to T0+90s
        later = T0 + timedelta(seconds=61)
        taken = storage.job_leases.claim("worker-c", 60, now=later)
        assert taken is not None and taken.id == "j2"
        assert storage.job_leases.lease("j2").owner == "worker-c"  # type: ignore[union-attr]
        assert not storage.job_leases.release("j2", "worker-b")  # no longer the owner
        assert storage.job_leases.release("j2", "worker-c")
        assert storage.job_leases.lease("j2") is None
        with pytest.raises(ValueError):
            storage.job_leases.claim("w", 0)

    def test_job_lease_claim_filters_by_command(self, storage: Storage) -> None:
        storage.jobs.create(JobRecord("s1", "options.scan", {}))
        storage.jobs.create(JobRecord("s2", "options.sweep", {}))
        claimed = storage.job_leases.claim("w", 60, now=T0, command="options.sweep")
        assert claimed is not None and claimed.id == "s2"
        assert storage.jobs.get("s1").state == "queued"  # type: ignore[union-attr]

    def test_concurrent_claims_never_share_a_job(self, storage: Storage) -> None:
        for i in range(6):
            storage.jobs.create(JobRecord(f"c{i}", "options.sweep", {}))
        got: list[str] = []
        lock = threading.Lock()

        def worker(name: str) -> None:
            while True:
                job = storage.job_leases.claim(name, 300)
                if job is None:
                    return
                with lock:
                    got.append(job.id)

        threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        assert sorted(got) == [f"c{i}" for i in range(6)]

    def test_cache_clear_preserves_options_records(self, storage: Storage) -> None:
        """Cache and user data are never conflated: `cache clear` leaves 0018 state alone."""
        storage.models.save(_score(1))
        storage.thresholds.set(1, 0.6, actor="jj", reason="start", event_id="t1")
        storage.recommendations.publish(_rev(1))
        storage.paper_positions.record(_position("p1"))
        storage.jobs.create(JobRecord("j1", "options.scan", {}))
        storage.job_leases.claim("w", 60, now=T0)
        storage.observations.upsert_observations([_obs(2, 1.0)])
        assert storage.observations.clear_observations() == 1
        assert storage.models.get("score", "score", 1) is not None
        assert storage.thresholds.get(1) is not None
        assert storage.recommendations.current("XYZ", "2026Q3") is not None
        assert storage.paper_positions.get("p1") is not None
        assert storage.job_leases.lease("j1") is not None


class BacktestConformance:
    """Repositories added by 0030; every backend must satisfy the same contract."""

    @staticmethod
    def _strategy(version: int = 1, n: int = 10) -> Any:
        from sobres.data.storage.base import BacktestStrategyRecord

        return BacktestStrategyRecord(
            id=f"s{version}", name="bracket-call-v1", version=version, kind="bracket-call",
            instrument="option", title="t", description="d", spec_text="x",
            spec_sha256="h", params=tuple((f"p{i}", str(i)) for i in range(n)),
            param_space={"p0": [0, 1]},
        )  # fmt: skip

    def test_bh4_backtest_repositories_round_trip(self, storage: Storage) -> None:
        from sobres.data.storage.base import (
            BacktestRunRecord,
            BacktestTradeRecord,
            BacktestTrialRecord,
        )

        saved = storage.backtests.add_strategy(self._strategy())
        assert saved.params[9] == ("p9", "9") and saved.created_at is not None
        with pytest.raises(StorageConflictError):
            storage.backtests.add_strategy(self._strategy())
        storage.backtests.add_strategy(self._strategy(2, n=3))
        assert storage.backtests.get_strategy("bracket-call-v1").version == 2  # type: ignore[union-attr]
        assert storage.backtests.get_strategy("bracket-call-v1", 1).params == saved.params  # type: ignore[union-attr]
        run = BacktestRunRecord(
            id="r1", strategy_id="s1", status="complete", started_at=datetime.now(UTC),
            window_start=date(2024, 1, 1), window_end=date(2025, 12, 31), seed=7,
            optimizer="grid", objective="mean_return_lcb", n_trials=1, data_fingerprint="f",
            sobres_version="v", git_sha="g", selection_seasons=("2024Q1",),
            holdout_seasons=("2025Q4",), summary={"mean": 0.1},
        )  # fmt: skip
        trial = BacktestTrialRecord(
            id="t1", run_id="r1", number=0, split="selection", state="complete",
            params=(("leg", "bracket"),), n_events=2, n_trades=3,
            values={"mean_return": 0.1, "p95": 0.9}, metrics={"x": 1},
        )  # fmt: skip
        trade = BacktestTradeRecord(
            id="tr1", trial_id="t1", event_id="E", ticker="E", release_date=date(2024, 2, 1),
            season="2024Q1", leg="ITM", contract="O:E", cutoff_date=date(2024, 1, 15),
            status="resolved", fees=1.3, net_pnl=68.7, return_on_debit=0.2855,
        )  # fmt: skip
        storage.backtests.save_run(run, [trial], [trade])
        got = storage.backtests.get_run("r1")
        assert got is not None and got.holdout_seasons == ("2025Q4",) and got.seed == 7
        trials = storage.backtests.trials("r1")
        assert trials[0].values["p95"] == 0.9 and trials[0].values["p05"] is None
        assert trials[0].params == (("leg", "bracket"),)
        assert storage.backtests.trades("t1")[0].net_pnl == 68.7
        from dataclasses import replace

        storage.backtests.update_run(replace(got, holdout_contaminated=True))
        assert storage.backtests.get_run("r1").holdout_contaminated  # type: ignore[union-attr]
        assert storage.backtests.retire_strategy("bracket-call-v1") == 2
        assert storage.backtests.list_strategies() == []

    def test_bh5_cache_clear_keeps_backtest_rows(self, storage: Storage) -> None:
        """Scenario: BH5 Cache clear keeps backtests."""
        storage.backtests.add_strategy(self._strategy())
        storage.observations.clear_observations()
        assert storage.backtests.get_strategy("bracket-call-v1") is not None

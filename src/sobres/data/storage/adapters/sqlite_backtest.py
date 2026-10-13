"""SQLite repository for named strategies, backtest runs, trials and trades (0030).

``backtesting_strategies`` and ``backtest_trial`` carry ten ``param_N_name`` /
``param_N_value`` column pairs, filled in declared order and NULL past the last parameter.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from sobres.core.errors import StorageConflictError, StorageError
from sobres.data.storage.adapters import schema
from sobres.data.storage.base import (
    TRIAL_METRICS,
    BacktestRunRecord,
    BacktestStrategyRecord,
    BacktestTradeRecord,
    BacktestTrialRecord,
)

if TYPE_CHECKING:
    from sobres.data.storage.adapters.sqlite import SqliteStorage

MAX_PARAMS = 10


def _param_columns(params: Sequence[tuple[str, str]]) -> dict[str, str | None]:
    if len(params) > MAX_PARAMS:
        raise StorageError(f"at most {MAX_PARAMS} parameters, got {len(params)}")
    out: dict[str, str | None] = {}
    for i in range(MAX_PARAMS):
        name, value = params[i] if i < len(params) else (None, None)
        out[f"param_{i + 1}_name"] = name
        out[f"param_{i + 1}_value"] = value
    return out


def _params(row: Any) -> tuple[tuple[str, str], ...]:
    pairs = []
    for i in range(1, MAX_PARAMS + 1):
        name = getattr(row, f"param_{i}_name")
        if name is not None:
            pairs.append((name, getattr(row, f"param_{i}_value")))
    return tuple(pairs)


def _strategy(row: Any) -> BacktestStrategyRecord:
    return BacktestStrategyRecord(
        id=row.id,
        name=row.name,
        version=int(row.version),
        kind=row.kind,
        instrument=row.instrument,
        title=row.title,
        description=row.description,
        spec_text=row.spec_text,
        spec_sha256=row.spec_sha256,
        params=_params(row),
        param_space=row.param_space,
        created_at=row.created_at,
        retired_at=row.retired_at,
    )


def _run_values(r: BacktestRunRecord) -> dict[str, Any]:
    return {
        "id": r.id,
        "strategy_id": r.strategy_id,
        "status": r.status,
        "started_at": r.started_at,
        "finished_at": r.finished_at,
        "window_start": r.window_start,
        "window_end": r.window_end,
        "selection_seasons": list(r.selection_seasons),
        "holdout_seasons": list(r.holdout_seasons),
        "universe": r.universe,
        "flags": list(r.flags),
        "data_fingerprint": r.data_fingerprint,
        "seed": r.seed,
        "optimizer": r.optimizer,
        "objective": r.objective,
        "n_trials": r.n_trials,
        "sobres_version": r.sobres_version,
        "git_sha": r.git_sha,
        "report_path": r.report_path,
        "report_sha256": r.report_sha256,
        "summary": r.summary,
        "holdout_opened_at": r.holdout_opened_at,
        "holdout_trial_id": r.holdout_trial_id,
        "holdout_contaminated": r.holdout_contaminated,
    }


def _run(row: Any) -> BacktestRunRecord:
    return BacktestRunRecord(
        id=row.id,
        strategy_id=row.strategy_id,
        status=row.status,
        started_at=row.started_at,
        finished_at=row.finished_at,
        window_start=row.window_start,
        window_end=row.window_end,
        selection_seasons=tuple(row.selection_seasons),
        holdout_seasons=tuple(row.holdout_seasons),
        universe=row.universe,
        flags=tuple(row.flags),
        data_fingerprint=row.data_fingerprint,
        seed=int(row.seed),
        optimizer=row.optimizer,
        objective=row.objective,
        n_trials=int(row.n_trials),
        sobres_version=row.sobres_version,
        git_sha=row.git_sha,
        report_path=row.report_path,
        report_sha256=row.report_sha256,
        summary=row.summary,
        holdout_opened_at=row.holdout_opened_at,
        holdout_trial_id=row.holdout_trial_id,
        holdout_contaminated=bool(row.holdout_contaminated),
    )


def _trial_values(t: BacktestTrialRecord) -> dict[str, Any]:
    return {
        "id": t.id,
        "run_id": t.run_id,
        "number": t.number,
        "split": t.split,
        "state": t.state,
        **_param_columns(t.params),
        "params": dict(t.params),
        "n_events": t.n_events,
        "n_trades": t.n_trades,
        **{k: t.values.get(k) for k in TRIAL_METRICS},
        "metrics": t.metrics,
    }


def _trial(row: Any) -> BacktestTrialRecord:
    return BacktestTrialRecord(
        id=row.id,
        run_id=row.run_id,
        number=int(row.number),
        split=row.split,
        state=row.state,
        params=_params(row),
        n_events=int(row.n_events),
        n_trades=int(row.n_trades),
        values={k: getattr(row, k) for k in TRIAL_METRICS},
        metrics=row.metrics,
    )


TRADE_FIELDS = (
    "id", "trial_id", "event_id", "ticker", "release_date", "season", "leg", "contract",
    "cutoff_date", "entry_date", "exit_date", "entry_price", "exit_price", "fees", "net_pnl",
    "return_on_debit", "exit_rule", "status", "reason", "bs_target_price", "sector",
    "debit",
)  # fmt: skip


def _trade(row: Any) -> BacktestTradeRecord:
    return BacktestTradeRecord(**{f: getattr(row, f) for f in TRADE_FIELDS})


class _Backtests:
    def __init__(self, storage: SqliteStorage) -> None:
        self._s = storage

    def add_strategy(self, record: BacktestStrategyRecord) -> BacktestStrategyRecord:
        created = record.created_at or datetime.now(UTC)

        def write(conn: Connection) -> None:
            t = schema.backtesting_strategies
            clash = conn.execute(
                sa.select(t.c.id).where(t.c.name == record.name, t.c.version == record.version)
            ).first()
            if clash is not None:
                raise StorageConflictError(
                    f"strategy {record.name} version {record.version} already exists"
                )
            conn.execute(
                t.insert().values(
                    id=record.id,
                    name=record.name,
                    version=record.version,
                    kind=record.kind,
                    instrument=record.instrument,
                    title=record.title,
                    description=record.description,
                    spec_text=record.spec_text,
                    spec_sha256=record.spec_sha256,
                    **_param_columns(record.params),
                    param_space=record.param_space,
                    created_at=created,
                    retired_at=record.retired_at,
                )
            )

        self._s._run("backtest_strategy_add", write, entity="backtesting_strategies")
        saved = self.strategy_by_id(record.id)
        assert saved is not None
        return saved

    def get_strategy(self, name: str, version: int | None = None) -> BacktestStrategyRecord | None:
        def read(conn: Connection) -> BacktestStrategyRecord | None:
            t = schema.backtesting_strategies
            q = sa.select(t).where(t.c.name == name)
            q = q.where(t.c.version == version) if version is not None else q
            row = conn.execute(q.order_by(t.c.version.desc())).first()
            return None if row is None else _strategy(row)

        return self._s._run("backtest_strategy_get", read, entity="backtesting_strategies")

    def strategy_by_id(self, strategy_id: str) -> BacktestStrategyRecord | None:
        def read(conn: Connection) -> BacktestStrategyRecord | None:
            t = schema.backtesting_strategies
            row = conn.execute(sa.select(t).where(t.c.id == strategy_id)).first()
            return None if row is None else _strategy(row)

        return self._s._run("backtest_strategy_by_id", read, entity="backtesting_strategies")

    def list_strategies(self, *, include_retired: bool = False) -> list[BacktestStrategyRecord]:
        def read(conn: Connection) -> list[BacktestStrategyRecord]:
            t = schema.backtesting_strategies
            q = sa.select(t)
            if not include_retired:
                q = q.where(t.c.retired_at.is_(None))
            return [_strategy(r) for r in conn.execute(q.order_by(t.c.name, t.c.version))]

        return self._s._run("backtest_strategy_list", read, entity="backtesting_strategies")

    def retire_strategy(self, name: str) -> int:
        now = datetime.now(UTC)

        def write(conn: Connection) -> int:
            t = schema.backtesting_strategies
            result = conn.execute(
                t.update().where(t.c.name == name, t.c.retired_at.is_(None)).values(retired_at=now)
            )
            return int(result.rowcount or 0)

        return self._s._run("backtest_strategy_retire", write, entity="backtesting_strategies")

    def _insert(
        self,
        conn: Connection,
        trials: Sequence[BacktestTrialRecord],
        trades: Sequence[BacktestTradeRecord],
    ) -> None:
        if trials:
            conn.execute(schema.backtest_trial.insert(), [_trial_values(t) for t in trials])
        if trades:
            conn.execute(
                schema.backtest_trade.insert(),
                [{f: getattr(t, f) for f in TRADE_FIELDS} for t in trades],
            )

    def save_run(
        self,
        run: BacktestRunRecord,
        trials: Sequence[BacktestTrialRecord],
        trades: Sequence[BacktestTradeRecord],
    ) -> None:
        def write(conn: Connection) -> None:
            conn.execute(schema.backtest_run.insert().values(**_run_values(run)))
            self._insert(conn, trials, trades)

        self._s._run("backtest_run_save", write, entity="backtest_run")

    def update_run(self, run: BacktestRunRecord) -> None:
        def write(conn: Connection) -> None:
            t = schema.backtest_run
            values = _run_values(run)
            values.pop("id")
            result = conn.execute(t.update().where(t.c.id == run.id).values(**values))
            if not result.rowcount:
                raise StorageError(f"backtest run {run.id} does not exist")

        self._s._run("backtest_run_update", write, entity="backtest_run")

    def add_trials(
        self, trials: Sequence[BacktestTrialRecord], trades: Sequence[BacktestTradeRecord]
    ) -> None:
        self._s._run(
            "backtest_trials_add", lambda conn: self._insert(conn, trials, trades),
            entity="backtest_trial",
        )  # fmt: skip

    def reserve_holdout(
        self, run_id: str, trial_id: str, *, reopen: bool = False
    ) -> BacktestRunRecord:
        def reserve(conn: Connection) -> BacktestRunRecord:
            t = schema.backtest_run
            # Acquire SQLite's write lock BEFORE reading exposure state. Concurrent
            # processes serialize, including different run IDs and strategy names.
            conn.execute(t.update().where(t.c.id == run_id).values(status=t.c.status))
            row = conn.execute(sa.select(t).where(t.c.id == run_id)).first()
            if row is None:
                raise StorageError(f"no run {run_id}")
            current = _run(row)
            if current.holdout_opened_at is not None and not reopen:
                raise StorageConflictError("holdout already reserved; reopening is contaminated")
            held = set(current.holdout_seasons)
            exposed = []
            for other in conn.execute(sa.select(t).where(t.c.id != run_id)):
                # Conservative quarter overlap, independent of strategy/hash/name.
                # Known selection exposure always counts; opened holdouts also count.
                seasons = set(other.selection_seasons)
                if other.holdout_opened_at is not None:
                    seasons.update(other.holdout_seasons)
                if held & seasons:
                    exposed.append(other.id)
            updated = replace(
                current,
                holdout_opened_at=datetime.now(UTC),
                holdout_trial_id=trial_id,
                holdout_contaminated=current.holdout_contaminated or bool(exposed) or reopen,
                summary={
                    **current.summary,
                    "holdout_reservation": {
                        "trial_id": trial_id,
                        "overlapping_runs": sorted(exposed),
                        "scope": "conservative quarter overlap across all strategies",
                        "state": "reserved_before_fetch",
                    },
                },
            )
            conn.execute(t.update().where(t.c.id == run_id).values(**_run_values(updated)))
            return updated

        return self._s._run("backtest.reserve_holdout", reserve)

    def get_run(self, run_id: str) -> BacktestRunRecord | None:
        def read(conn: Connection) -> BacktestRunRecord | None:
            t = schema.backtest_run
            row = conn.execute(sa.select(t).where(t.c.id == run_id)).first()
            return None if row is None else _run(row)

        return self._s._run("backtest_run_get", read, entity="backtest_run")

    def list_runs(self, strategy_id: str | None = None) -> list[BacktestRunRecord]:
        def read(conn: Connection) -> list[BacktestRunRecord]:
            t = schema.backtest_run
            q = sa.select(t)
            if strategy_id is not None:
                q = q.where(t.c.strategy_id == strategy_id)
            return [_run(r) for r in conn.execute(q.order_by(t.c.started_at, t.c.id))]

        return self._s._run("backtest_run_list", read, entity="backtest_run")

    def trials(self, run_id: str) -> list[BacktestTrialRecord]:
        def read(conn: Connection) -> list[BacktestTrialRecord]:
            t = schema.backtest_trial
            q = sa.select(t).where(t.c.run_id == run_id).order_by(t.c.split.desc(), t.c.number)
            return [_trial(r) for r in conn.execute(q)]

        return self._s._run("backtest_trials", read, entity="backtest_trial")

    def trades(self, trial_id: str) -> list[BacktestTradeRecord]:
        def read(conn: Connection) -> list[BacktestTradeRecord]:
            t = schema.backtest_trade
            q = sa.select(t).where(t.c.trial_id == trial_id)
            q = q.order_by(t.c.release_date, t.c.event_id, t.c.leg)
            return [_trade(r) for r in conn.execute(q)]

        return self._s._run("backtest_trades", read, entity="backtest_trade")

"""One forward-only migration set, applied by the adapter, no branching on backend.

Lives under ``adapters/`` because it is expressed through SQLAlchemy Core, the
dialect layer that must never be imported above the port.

A migration is never edited after release; a correction is a new migration.
Each step receives a SQLAlchemy Core connection and creates or alters tables
through the shared ``schema`` metadata, so it runs unchanged on every backend.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa

from sobres.data.storage.adapters import schema


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[Any], None]


def _v1_initial(conn: Any) -> None:
    schema.metadata.create_all(
        conn,
        tables=[
            schema.schema_version,
            schema.observation,
            schema.fetch_log,
            schema.series_meta,
            schema.kv,
        ],
    )


def _v2_application_state(conn: Any) -> None:
    """0003: saved portfolios, watchlists, goals, run history and job records."""
    schema.metadata.create_all(
        conn,
        tables=[schema.portfolio, schema.watchlist, schema.goal, schema.run, schema.job],
    )


def _v3_trading_records(conn: Any) -> None:
    """0016: trade intents, orders and fills behind the broker port."""
    schema.metadata.create_all(
        conn, tables=[schema.trade_intent, schema.trade_order, schema.trade_fill]
    )


def _v4_options_operational(conn: Any) -> None:
    """0018: model versions and events, thresholds, recommendations, paper positions, leases."""
    schema.metadata.create_all(
        conn,
        tables=[
            schema.model_version,
            schema.model_event,
            schema.score_threshold,
            schema.recommendation_pointer,
            schema.recommendation_revision,
            schema.paper_position,
            schema.job_lease,
        ],
    )


def _v5_backtesting(conn: Any) -> None:
    """0030: named strategies, backtest runs, optimizer trials and simulated trades."""
    schema.metadata.create_all(
        conn,
        tables=[
            schema.backtesting_strategies,
            schema.backtest_run,
            schema.backtest_trial,
            schema.backtest_trade,
        ],
    )


def _v6_position_ivs(conn: Any) -> None:
    """0029: IV at purchase, target IV and the reason either is missing, on paper positions.

    A database created by this release already has the columns (version 4
    creates the table from the current metadata), so only the missing ones are added.
    ``ALTER TABLE ... ADD COLUMN`` with a nullable column is portable across SQLite,
    PostgreSQL and DuckDB.
    """
    _add_missing_columns(conn, schema.paper_position, schema.PAPER_POSITION_IV_COLUMNS)


def _v7_position_strategy(conn: Any) -> None:
    """0031: the target price fixed at entry and the strategy a paper position belongs to.

    Positions recorded before it keep NULL in both, which ``options check`` lists as
    ``not_managed``. Same portable ``ADD COLUMN`` as version 6.
    """
    _add_missing_columns(conn, schema.paper_position, schema.PAPER_POSITION_STRATEGY_COLUMNS)


def _add_missing_columns(conn: Any, table: sa.Table, names: tuple[str, ...]) -> None:
    """Add each nullable column in ``names`` that ``table`` lacks; a fresh database has them."""
    present = {c["name"] for c in sa.inspect(conn).get_columns(table.name)}
    for name in names:
        if name in present:
            continue
        kind = table.c[name].type.compile(dialect=conn.dialect)
        conn.execute(sa.text(f"ALTER TABLE {table.name} ADD COLUMN {name} {kind}"))


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "initial-cache-and-kv", _v1_initial),
    Migration(2, "application-state", _v2_application_state),
    Migration(3, "trading-records", _v3_trading_records),
    Migration(4, "options-operational", _v4_options_operational),
    Migration(5, "backtesting", _v5_backtesting),
    Migration(6, "paper-position-ivs", _v6_position_ivs),
    Migration(7, "paper-position-strategy", _v7_position_strategy),
)

CURRENT_VERSION = MIGRATIONS[-1].version

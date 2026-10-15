"""The shared schema, inside the SQLite / PostgreSQL / DuckDB intersection.

Portable column types only (integer, real, text, boolean, date, UTC timestamp,
JSON-as-text), application-generated identifiers, no backend-specific SQL.
``tests/data/test_portability.py`` walks this metadata and fails on anything
outside the portable set.

SQLAlchemy Core is the dialect layer *below* the port; nothing outside
``data/storage/`` sees a ``Table`` or a ``Row``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    Float,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.types import TypeDecorator


class UtcTimestamp(TypeDecorator[datetime]):
    """A timestamp stored as ISO-8601 UTC text and read back tz-aware.

    Every candidate backend handles local time differently; storing the
    canonical UTC string removes the question rather than answering it per
    dialect.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("timestamps must be timezone-aware UTC before storage")
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    def process_result_value(self, value: str | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)


class JsonText(TypeDecorator[Any]):
    """JSON encoded as text; the application encodes and decodes."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        return json.dumps(value, sort_keys=True, separators=(",", ":"))

    def process_result_value(self, value: str | None, dialect: Any) -> Any:
        if value is None:
            return None
        return json.loads(value)


PORTABLE_TYPES: tuple[type[Any], ...] = (
    Integer,
    Float,
    Text,
    Boolean,
    Date,
    UtcTimestamp,
    JsonText,
)

metadata = MetaData()

schema_version = Table(
    "schema_version",
    metadata,
    Column("version", Integer, primary_key=True),
    Column("name", Text, nullable=False),
    Column("applied_at", UtcTimestamp, nullable=False),
)

observation = Table(
    "observation",
    metadata,
    Column("provider", Text, nullable=False),
    Column("dataset", Text, nullable=False),
    Column("symbol", Text, nullable=False),
    Column("date", Date, nullable=False),
    Column("value", Float, nullable=True),
    PrimaryKeyConstraint("provider", "dataset", "symbol", "date", name="pk_observation"),
)

fetch_log = Table(
    "fetch_log",
    metadata,
    Column("id", Text, primary_key=True),  # application-generated
    Column("provider", Text, nullable=False),
    Column("dataset", Text, nullable=False),
    Column("symbol", Text, nullable=False),
    Column("range_start", Date, nullable=False),
    Column("range_end", Date, nullable=False),
    Column("fetched_at", UtcTimestamp, nullable=False),
    Column("ttl_seconds", Integer, nullable=False),
)

series_meta = Table(
    "series_meta",
    metadata,
    Column("provider", Text, nullable=False),
    Column("dataset", Text, nullable=False),
    Column("symbol", Text, nullable=False),
    Column("meta", JsonText, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
    PrimaryKeyConstraint("provider", "dataset", "symbol", name="pk_series_meta"),
)

kv = Table(
    "kv",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", JsonText, nullable=True),
    Column("updated_at", UtcTimestamp, nullable=False),
)

# --------------------------------------------------------------------- 0003
portfolio = Table(
    "portfolio",
    metadata,
    Column("name", Text, primary_key=True),
    Column("tickers", JsonText, nullable=False),
    Column("weights", JsonText, nullable=True),
    Column("created_at", UtcTimestamp, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
)

watchlist = Table(
    "watchlist",
    metadata,
    Column("name", Text, primary_key=True),
    Column("symbols", JsonText, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
)

goal = Table(
    "goal",
    metadata,
    Column("name", Text, primary_key=True),
    Column("kind", Text, nullable=False),
    Column("params", JsonText, nullable=False),
    Column("created_at", UtcTimestamp, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
)

run = Table(
    "run",
    metadata,
    Column("id", Text, primary_key=True),  # application-generated
    Column("command", Text, nullable=False),
    Column("params", JsonText, nullable=False),
    Column("estimators", JsonText, nullable=False),
    Column("window", JsonText, nullable=False),
    Column("result", JsonText, nullable=False),
    Column("summary", Text, nullable=False),
    Column("created_at", UtcTimestamp, nullable=False),
)

job = Table(
    "job",
    metadata,
    Column("id", Text, primary_key=True),  # application-generated
    Column("command", Text, nullable=False),
    Column("params", JsonText, nullable=False),
    Column("state", Text, nullable=False),
    Column("progress", Float, nullable=False),
    Column("result", JsonText, nullable=True),
    Column("error", JsonText, nullable=True),
    Column("run_id", Text, nullable=True),
    Column("trace_context", JsonText, nullable=True),
    Column("created_at", UtcTimestamp, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
    Column("finished_at", UtcTimestamp, nullable=True),
)

# --------------------------------------------------------------------- 0016
trade_intent = Table(
    "trade_intent",
    metadata,
    Column("id", Text, primary_key=True),  # application-generated
    Column("kind", Text, nullable=False),
    Column("broker", Text, nullable=False),
    Column("account_id", Text, nullable=False),
    Column("environment", Text, nullable=False),
    Column("plan_hash", Text, nullable=False),
    Column("plan", JsonText, nullable=False),
    Column("portfolio", Text, nullable=True),
    Column("run_id", Text, nullable=True),
    Column("state", Text, nullable=False),
    Column("created_at", UtcTimestamp, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
)

trade_order = Table(
    "trade_order",
    metadata,
    Column("id", Text, primary_key=True),  # the client order id, application-generated
    Column("intent_id", Text, nullable=False),
    Column("symbol", Text, nullable=False),
    Column("side", Text, nullable=False),
    Column("quantity", Float, nullable=False),
    Column("status", Text, nullable=False),
    Column("broker_order_id", Text, nullable=True),
    Column("filled_quantity", Float, nullable=False),
    Column("filled_avg_price", Float, nullable=True),
    Column("submitted_at", UtcTimestamp, nullable=True),
    Column("updated_at", UtcTimestamp, nullable=False),
    Column("raw", JsonText, nullable=True),
)

trade_fill = Table(
    "trade_fill",
    metadata,
    Column("id", Text, primary_key=True),  # application-generated, deterministic
    Column("broker_order_id", Text, nullable=False),
    Column("order_id", Text, nullable=True),
    Column("symbol", Text, nullable=False),
    Column("side", Text, nullable=False),
    Column("quantity", Float, nullable=False),
    Column("price", Float, nullable=False),
    Column("filled_at", UtcTimestamp, nullable=False),
    Column("source", Text, nullable=False),
)

# --------------------------------------------------------------------- 0018
model_version = Table(
    "model_version",
    metadata,
    Column("kind", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("spec", JsonText, nullable=False),
    Column("state", Text, nullable=False),
    Column("evidence", JsonText, nullable=False),
    Column("created_at", UtcTimestamp, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
    PrimaryKeyConstraint("kind", "name", "version", name="pk_model_version"),
)

model_event = Table(
    "model_event",
    metadata,
    Column("id", Text, primary_key=True),  # application-generated, one per logical event
    Column("action", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("actor", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("detail", JsonText, nullable=False),
    Column("created_at", UtcTimestamp, nullable=False),
)

score_threshold = Table(
    "score_threshold",
    metadata,
    Column("score_version", Integer, primary_key=True),
    Column("threshold", Float, nullable=False),
    Column("actor", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
)

recommendation_pointer = Table(
    "recommendation_pointer",
    metadata,
    Column("security_id", Text, nullable=False),
    Column("fiscal_quarter", Text, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
    PrimaryKeyConstraint("security_id", "fiscal_quarter", name="pk_recommendation_pointer"),
)

recommendation_revision = Table(
    "recommendation_revision",
    metadata,
    Column("security_id", Text, nullable=False),
    Column("fiscal_quarter", Text, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("status", Text, nullable=False),
    Column("payload", JsonText, nullable=False),
    Column("artifact_id", Text, nullable=False),
    Column("checksum", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("expires_at", UtcTimestamp, nullable=True),
    Column("created_at", UtcTimestamp, nullable=False),
    PrimaryKeyConstraint(
        "security_id", "fiscal_quarter", "revision", name="pk_recommendation_revision"
    ),
)

paper_position = Table(
    "paper_position",
    metadata,
    Column("id", Text, primary_key=True),  # application-generated
    Column("security_id", Text, nullable=False),
    Column("fiscal_quarter", Text, nullable=False),
    Column("contract_id", Text, nullable=False),
    Column("contracts", Integer, nullable=False),
    Column("entry_session", Date, nullable=False),
    Column("entry_price", Float, nullable=False),
    Column("exit_deadline", Date, nullable=False),
    Column("commission", Float, nullable=False),
    Column("exit_session", Date, nullable=True),
    Column("exit_price", Float, nullable=True),
    Column("state", Text, nullable=False),
    Column("actor", Text, nullable=False),
    Column("note", Text, nullable=False),
    Column("created_at", UtcTimestamp, nullable=False),
    Column("updated_at", UtcTimestamp, nullable=False),
    # 0029, added by migration 5: NULL for positions recorded before it
    Column("iv_at_purchase", Float, nullable=True),
    Column("target_iv", Float, nullable=True),
    Column("iv_note", Text, nullable=True),
    # 0031, added by migration 7: NULL for positions recorded before it
    Column("target_price", Float, nullable=True),
    Column("strategy", Text, nullable=True),
)

PAPER_POSITION_IV_COLUMNS: tuple[str, ...] = ("iv_at_purchase", "target_iv", "iv_note")
"""The columns migration 6 adds to ``paper_position``."""
PAPER_POSITION_STRATEGY_COLUMNS: tuple[str, ...] = ("target_price", "strategy")
"""The columns migration 7 adds to ``paper_position`` (0031)."""

job_lease = Table(
    "job_lease",
    metadata,
    Column("job_id", Text, primary_key=True),
    Column("owner", Text, nullable=False),
    Column("acquired_at", UtcTimestamp, nullable=False),
    Column("expires_at", UtcTimestamp, nullable=False),
    Column("heartbeat_at", UtcTimestamp, nullable=False),
)


# --------------------------------------------------------------------- 0030
backtesting_strategies = Table(
    "backtesting_strategies",
    metadata,
    Column("id", Text, primary_key=True),  # application-generated
    Column("name", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("kind", Text, nullable=False),
    Column("instrument", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("spec_text", Text, nullable=False),
    Column("spec_sha256", Text, nullable=False),
    Column("param_1_name", Text, nullable=True),
    Column("param_1_value", Text, nullable=True),
    Column("param_2_name", Text, nullable=True),
    Column("param_2_value", Text, nullable=True),
    Column("param_3_name", Text, nullable=True),
    Column("param_3_value", Text, nullable=True),
    Column("param_4_name", Text, nullable=True),
    Column("param_4_value", Text, nullable=True),
    Column("param_5_name", Text, nullable=True),
    Column("param_5_value", Text, nullable=True),
    Column("param_6_name", Text, nullable=True),
    Column("param_6_value", Text, nullable=True),
    Column("param_7_name", Text, nullable=True),
    Column("param_7_value", Text, nullable=True),
    Column("param_8_name", Text, nullable=True),
    Column("param_8_value", Text, nullable=True),
    Column("param_9_name", Text, nullable=True),
    Column("param_9_value", Text, nullable=True),
    Column("param_10_name", Text, nullable=True),
    Column("param_10_value", Text, nullable=True),
    Column("param_space", JsonText, nullable=False),
    Column("created_at", UtcTimestamp, nullable=False),
    Column("retired_at", UtcTimestamp, nullable=True),
    UniqueConstraint("name", "version", name="uq_backtesting_strategies_name_version"),
)

backtest_run = Table(
    "backtest_run",
    metadata,
    Column("id", Text, primary_key=True),
    Column("strategy_id", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("started_at", UtcTimestamp, nullable=False),
    Column("finished_at", UtcTimestamp, nullable=True),
    Column("window_start", Date, nullable=False),
    Column("window_end", Date, nullable=False),
    Column("selection_seasons", JsonText, nullable=False),
    Column("holdout_seasons", JsonText, nullable=False),
    Column("universe", JsonText, nullable=False),
    Column("flags", JsonText, nullable=False),
    Column("data_fingerprint", Text, nullable=False),
    Column("seed", Integer, nullable=False),
    Column("optimizer", Text, nullable=False),
    Column("objective", Text, nullable=False),
    Column("n_trials", Integer, nullable=False),
    Column("sobres_version", Text, nullable=False),
    Column("git_sha", Text, nullable=False),
    Column("report_path", Text, nullable=True),
    Column("report_sha256", Text, nullable=True),
    Column("summary", JsonText, nullable=False),
    Column("holdout_opened_at", UtcTimestamp, nullable=True),
    Column("holdout_trial_id", Text, nullable=True),
    Column("holdout_contaminated", Boolean, nullable=False),
)

backtest_trial = Table(
    "backtest_trial",
    metadata,
    Column("id", Text, primary_key=True),
    Column("run_id", Text, nullable=False),
    Column("number", Integer, nullable=False),
    Column("split", Text, nullable=False),  # selection | holdout
    Column("state", Text, nullable=False),
    Column("param_1_name", Text, nullable=True),
    Column("param_1_value", Text, nullable=True),
    Column("param_2_name", Text, nullable=True),
    Column("param_2_value", Text, nullable=True),
    Column("param_3_name", Text, nullable=True),
    Column("param_3_value", Text, nullable=True),
    Column("param_4_name", Text, nullable=True),
    Column("param_4_value", Text, nullable=True),
    Column("param_5_name", Text, nullable=True),
    Column("param_5_value", Text, nullable=True),
    Column("param_6_name", Text, nullable=True),
    Column("param_6_value", Text, nullable=True),
    Column("param_7_name", Text, nullable=True),
    Column("param_7_value", Text, nullable=True),
    Column("param_8_name", Text, nullable=True),
    Column("param_8_value", Text, nullable=True),
    Column("param_9_name", Text, nullable=True),
    Column("param_9_value", Text, nullable=True),
    Column("param_10_name", Text, nullable=True),
    Column("param_10_value", Text, nullable=True),
    Column("params", JsonText, nullable=False),
    Column("n_events", Integer, nullable=False),
    Column("n_trades", Integer, nullable=False),
    Column("mean_return", Float, nullable=True),
    Column("sd_return", Float, nullable=True),
    Column("p05", Float, nullable=True),
    Column("p25", Float, nullable=True),
    Column("p50", Float, nullable=True),
    Column("p75", Float, nullable=True),
    Column("p95", Float, nullable=True),
    Column("ci_low", Float, nullable=True),
    Column("ci_high", Float, nullable=True),
    Column("p_value", Float, nullable=True),
    Column("win_rate", Float, nullable=True),
    Column("sharpe", Float, nullable=True),
    Column("max_drawdown", Float, nullable=True),
    Column("cvar05", Float, nullable=True),
    Column("expected_pnl", Float, nullable=True),
    Column("objective", Float, nullable=True),
    Column("metrics", JsonText, nullable=False),
)

backtest_trade = Table(
    "backtest_trade",
    metadata,
    Column("id", Text, primary_key=True),
    Column("trial_id", Text, nullable=False),
    Column("event_id", Text, nullable=False),
    Column("ticker", Text, nullable=False),
    Column("release_date", Date, nullable=False),
    Column("season", Text, nullable=False),
    Column("leg", Text, nullable=False),
    Column("contract", Text, nullable=False),
    Column("cutoff_date", Date, nullable=False),
    Column("entry_date", Date, nullable=True),
    Column("exit_date", Date, nullable=True),
    Column("entry_price", Float, nullable=True),
    Column("exit_price", Float, nullable=True),
    Column("fees", Float, nullable=False),
    Column("net_pnl", Float, nullable=True),
    Column("return_on_debit", Float, nullable=True),
    Column("exit_rule", Text, nullable=True),
    Column("status", Text, nullable=False),
    Column("reason", Text, nullable=True),
    Column("bs_target_price", Float, nullable=True),
    Column("sector", Text, nullable=True),
    Column("debit", Float, nullable=True),
)

CACHE_TABLES: tuple[str, ...] = ("observation", "fetch_log", "series_meta")
"""Tables ``sobres cache clear`` may touch. Everything else is user-authored."""

USER_TABLES: tuple[str, ...] = (
    "portfolio",
    "watchlist",
    "goal",
    "run",
    "job",
    "trade_intent",
    "trade_order",
    "trade_fill",
    "model_version",
    "model_event",
    "score_threshold",
    "recommendation_pointer",
    "recommendation_revision",
    "paper_position",
    "job_lease",
    "backtesting_strategies",
    "backtest_run",
    "backtest_trial",
    "backtest_trade",
)
"""Tables that hold user-authored state: never touched by cache maintenance."""

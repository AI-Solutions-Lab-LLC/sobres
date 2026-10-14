"""SQLite specifics of the 0018 C1 operational repositories.

Scenarios: OP5 Crash during publication; EO8 Exit deadline without confirmation.
The behavior every backend shares lives in ``OptionsOperationalConformance``; this
file covers the upgrade from the schema before C1, WAL-safe export and the
table-ownership guard.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from sobres.data.storage.adapters import schema
from sobres.data.storage.adapters.migrations import CURRENT_VERSION, MIGRATIONS
from sobres.data.storage.base import (
    ModelVersionRecord,
    OpenOptions,
    PaperPositionRecord,
    RecommendationRevisionRecord,
    open_storage,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
OPTIONS_TABLES = {
    "model_version",
    "model_event",
    "score_threshold",
    "recommendation_pointer",
    "recommendation_revision",
    "paper_position",
    "job_lease",
}


def _url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def test_every_table_is_cache_or_user_owned() -> None:
    """A new table must be classified, or `cache clear` could reach user state."""
    owned = set(schema.CACHE_TABLES) | set(schema.USER_TABLES) | {"schema_version", "kv"}
    assert {t.name for t in schema.metadata.sorted_tables} == owned
    assert set(schema.USER_TABLES) >= OPTIONS_TABLES
    assert not OPTIONS_TABLES & set(schema.CACHE_TABLES)


def test_options_migration_is_the_latest_and_upgrades_the_prior_schema(tmp_path: Path) -> None:
    assert MIGRATIONS[3].name == "options-operational" and CURRENT_VERSION >= 4
    assert MIGRATIONS[5].name == "paper-position-ivs"  # 0029
    path = tmp_path / "v3.db"
    conn = sqlite3.connect(path)
    conn.executescript((FIXTURES / "v3.sql").read_text(encoding="utf-8"))
    conn.close()
    store = open_storage(_url(path), OpenOptions())
    try:
        assert store.schema_version() == CURRENT_VERSION
        counts = store.info().table_rows
        assert set(counts) >= OPTIONS_TABLES and all(counts[t] == 0 for t in OPTIONS_TABLES)
        assert store.observations.cache_stats().entries == 2  # rows from v3 survive
        store.models.save(ModelVersionRecord("score", "score", 1, {"weights": {"a": 1.0}}))
        assert store.models.get("score", "score", 1) is not None
    finally:
        store.close()


def test_export_carries_uncheckpointed_options_rows(tmp_path: Path) -> None:
    """The export is a standalone, consistent file even while the live one has an open WAL."""
    live = tmp_path / "live.db"
    store = open_storage(_url(live), OpenOptions())
    try:
        store.recommendations.publish(
            RecommendationRevisionRecord("XYZ", "2026Q3", 1, "published", {"a": 1}, "art-1", "s1")
        )
        store.paper_positions.record(
            PaperPositionRecord(
                "p1", "XYZ", "2026Q3", "C1", 1, date(2026, 10, 12), 2.2, date(2026, 10, 26)
            )
        )
        wal = live.with_name(live.name + "-wal")
        assert wal.exists() and wal.stat().st_size > 0  # committed rows still sit in the WAL
        dest = tmp_path / "out" / "copy.db"
        store.export_to(dest)
    finally:
        store.close()
    copy = sqlite3.connect(dest)
    try:
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert copy.execute("SELECT count(*) FROM recommendation_revision").fetchone()[0] == 1
        assert copy.execute("SELECT count(*) FROM paper_position").fetchone()[0] == 1
    finally:
        copy.close()
    reopened = open_storage(_url(dest), OpenOptions())
    try:
        assert reopened.recommendations.current("XYZ", "2026Q3") is not None
        assert reopened.paper_positions.get("p1").state == "open"  # type: ignore[union-attr]
    finally:
        reopened.close()


def test_a_publication_survives_reopen_and_stays_single(tmp_path: Path) -> None:
    """OP5 Crash during publication: after a restart the replayed publish adds no second row."""
    path = tmp_path / "crash.db"
    rec = RecommendationRevisionRecord("XYZ", "2026Q3", 1, "published", {}, "art-1", "s1")
    first = open_storage(_url(path), OpenOptions())
    first.recommendations.publish(rec)
    first.close()
    second = open_storage(_url(path), OpenOptions())
    try:
        second.recommendations.publish(rec)
        assert len(second.recommendations.history("XYZ", "2026Q3")) == 1
    finally:
        second.close()


def test_overdue_position_survives_a_restart(tmp_path: Path) -> None:
    """EO8 Exit deadline without confirmation: nothing closes the position on its own."""
    path = tmp_path / "overdue.db"
    pos = PaperPositionRecord(
        "p1", "XYZ", "2026Q3", "C1", 2, date(2026, 10, 12), 1.0, date(2026, 10, 26), commission=1.3
    )
    store = open_storage(_url(path), OpenOptions())
    store.paper_positions.record(pos)
    store.close()
    store = open_storage(_url(path), OpenOptions())
    try:
        held = store.paper_positions.get("p1")
        assert held is not None and held.status(date(2027, 1, 4)) == "overdue"
        assert store.paper_positions.committed_debit() == 201.3
    finally:
        store.close()

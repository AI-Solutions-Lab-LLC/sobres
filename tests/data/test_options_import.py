"""Licensed file import and immutable Parquet artifacts (0018 A2).

Scenarios: OD3 Imported data and provider failure; OD7 Dataset later changes.
Fixtures are tiny synthetic CSVs written per test, labelled synthetic, not a vendor's.
"""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

pytest.importorskip("pyarrow")

from sobres.core.errors import ConfigurationError, UsageError
from sobres.data.options.artifacts import (
    ArtifactIntegrityError,
    ImportQualityError,
    LocalArtifactStore,
    diff_artifacts,
)

HEADER = "contract_id,session,bid,ask,bid_size,ask_size,underlying_price,quoted_at,delta,iv\n"
ROW_A = "XYZ261120C105,2026-10-20,2.10,2.30,10,12,100.5,2026-10-20T16:00:00-04:00,0.52,0.41\n"
ROW_B = "XYZ261120P095,2026-10-20,1.10,1.25,5,7,100.5,2026-10-20T16:00:00-04:00,,\n"
LICENCE = {"provider": "massive", "dataset": "options-eod", "entitlement": "options-advanced"}
T0 = datetime(2026, 10, 21, 1, 0, tzinfo=UTC)


def _csv(tmp_path: Path, body: str, name: str = "quotes.csv") -> Path:
    path = tmp_path / name
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def _store(tmp_path: Path) -> LocalArtifactStore:
    return LocalArtifactStore(tmp_path / "artifacts", clock=lambda: T0)


def test_import_writes_an_immutable_parquet_with_licence_metadata(tmp_path: Path) -> None:
    """OD3 Imported data and provider failure: identity, entitlement, timestamps, hashes kept."""
    store = _store(tmp_path)
    result = store.import_quotes(_csv(tmp_path, ROW_A + ROW_B), **LICENCE)
    rec = result.record
    assert result.created
    assert (rec.provider, rec.dataset, rec.entitlement) == (
        "massive",
        "options-eod",
        "options-advanced",
    )
    assert rec.rows == 2
    assert rec.first_session == rec.last_session == date(2026, 10, 20)
    assert rec.imported_at == T0
    assert len(rec.artifact_id) == 64 and len(rec.file_sha256) == 64
    parquet = store.root / f"quotes-{rec.artifact_id}.parquet"
    assert parquet.is_file()
    assert not parquet.stat().st_mode & 0o222  # read-only on disk
    assert rec.provenance().content_hash == rec.artifact_id


def test_reimport_is_idempotent_across_row_order_and_file_layout(tmp_path: Path) -> None:
    """OD3 Imported data and provider failure: deduplicate safely; exact duplicates collapse."""
    store = _store(tmp_path)
    first = store.import_quotes(_csv(tmp_path, ROW_A + ROW_B, "a.csv"), **LICENCE)
    shuffled = _csv(tmp_path, ROW_B + ROW_A + ROW_A, "b.csv")  # reordered plus an exact duplicate
    second = store.import_quotes(shuffled, **LICENCE)
    assert not second.created
    assert second.record.artifact_id == first.record.artifact_id
    assert len(list(store.root.glob("*.parquet"))) == 1
    assert len(store.list_records()) == 1


def test_round_trip_returns_the_quotes_as_imported(tmp_path: Path) -> None:
    """OD3 Imported data and provider failure: no missing value is replaced silently."""
    store = _store(tmp_path)
    rec = store.import_quotes(_csv(tmp_path, ROW_A + ROW_B), **LICENCE).record
    quotes = {q.contract_id: q for q in store.read_quotes(rec.artifact_id)}
    call = quotes["XYZ261120C105"]
    assert (call.bid, call.ask, call.bid_size, call.ask_size) == (2.10, 2.30, 10, 12)
    assert call.quoted_at == datetime(2026, 10, 20, 20, 0, tzinfo=UTC)  # 16:00 New York, EDT
    assert (call.delta, call.iv) == (0.52, 0.41)
    put = quotes["XYZ261120P095"]
    assert put.delta is None and put.iv is None  # blank stays missing, never zero
    assert call.source == "massive" and call.ingested_at == T0


def test_a_vendor_revision_is_a_new_artifact_and_the_original_replays(tmp_path: Path) -> None:
    """OD7 Dataset later changes: original inputs still resolve; the revision differs explicitly."""
    store = _store(tmp_path)
    original = store.import_quotes(_csv(tmp_path, ROW_A + ROW_B, "v1.csv"), **LICENCE).record
    revised_row = ROW_A.replace("2.10,2.30", "2.15,2.30")
    revision = store.import_quotes(_csv(tmp_path, revised_row + ROW_B, "v2.csv"), **LICENCE)
    assert revision.created and revision.record.artifact_id != original.artifact_id
    replay = store.read_quotes(original.artifact_id)
    assert {q.contract_id: q.bid for q in replay}["XYZ261120C105"] == 2.10
    diff = diff_artifacts(replay, store.read_quotes(revision.record.artifact_id))
    assert diff.changed == (("XYZ261120C105", date(2026, 10, 20)),)
    assert not diff.added and not diff.removed and not diff.identical
    assert len(store.list_records()) == 2


def test_the_licence_is_part_of_the_artifact_identity(tmp_path: Path) -> None:
    """OD3 Imported data and provider failure: the same rows under another entitlement differ."""
    store = _store(tmp_path)
    path = _csv(tmp_path, ROW_A)
    one = store.import_quotes(path, **LICENCE).record
    other = store.import_quotes(path, **{**LICENCE, "entitlement": "options-developer"}).record
    assert one.artifact_id != other.artifact_id


def test_a_tampered_artifact_fails_its_checksum(tmp_path: Path) -> None:
    """OD7 Dataset later changes: an edited file is refused, not replayed."""
    store = _store(tmp_path)
    rec = store.import_quotes(_csv(tmp_path, ROW_A), **LICENCE).record
    parquet = store.root / f"quotes-{rec.artifact_id}.parquet"
    parquet.chmod(0o644)
    parquet.write_bytes(parquet.read_bytes() + b"x")
    with pytest.raises(ArtifactIntegrityError) as excinfo:
        store.read_quotes(rec.artifact_id)
    assert "SHA-256" in str(excinfo.value)
    with pytest.raises(ArtifactIntegrityError):
        store.import_quotes(_csv(tmp_path, ROW_A, "again.csv"), **LICENCE)


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        (ROW_A.replace("2.10,2.30", "2.40,2.30"), "line 2: crossed market"),
        (ROW_A.replace("2.10", "abc"), "line 2: bid 'abc' is not a number"),
        (ROW_A.replace("2.10", "-1"), "line 2: bid -1.0 is negative"),
        (ROW_A.replace("-04:00", ""), "line 2: quoted_at"),
        (ROW_A.replace("2026-10-20,", "10/20/2026,", 1), "line 2: session"),
        (ROW_A.replace(",10,12,", ",10.5,12,"), "line 2: bid_size"),
        (
            ROW_A + ROW_A.replace("2.10", "2.05"),
            "line 3: XYZ261120C105 on 2026-10-20 conflicts with line 2",
        ),
    ],
)
def test_bad_rows_raise_an_actionable_error_and_write_nothing(
    tmp_path: Path, body: str, fragment: str
) -> None:
    """OD3 Imported data and provider failure: actionable errors, nothing partial stored."""
    store = _store(tmp_path)
    with pytest.raises(ImportQualityError) as excinfo:
        store.import_quotes(_csv(tmp_path, body), **LICENCE)
    assert fragment in str(excinfo.value)
    assert "fix the file" in (excinfo.value.hint or "")
    assert not store.root.exists() or not list(store.root.iterdir())


def test_missing_columns_and_empty_files_are_named(tmp_path: Path) -> None:
    """OD3 Imported data and provider failure: header problems say which column is absent."""
    store = _store(tmp_path)
    bad = tmp_path / "bad.csv"
    bad.write_text("contract_id,session,bid\nX,2026-10-20,1\n", encoding="utf-8")
    with pytest.raises(ImportQualityError, match=r"missing column.*ask"):
        store.import_quotes(bad, **LICENCE)
    empty = tmp_path / "empty.csv"
    empty.write_text(HEADER, encoding="utf-8")
    with pytest.raises(ImportQualityError, match="no data rows"):
        store.import_quotes(empty, **LICENCE)
    with pytest.raises(UsageError, match="no such file"):
        store.import_quotes(tmp_path / "nope.csv", **LICENCE)


def test_every_problem_is_listed_up_to_a_cap(tmp_path: Path) -> None:
    """OD3 Imported data and provider failure: one pass reports all the lines to fix."""
    rows = "".join(ROW_A.replace("XYZ261120C105", f"C{i}").replace("2.10", "x") for i in range(30))
    with pytest.raises(ImportQualityError) as excinfo:
        _store(tmp_path).import_quotes(_csv(tmp_path, rows), **LICENCE)
    assert excinfo.value.total == 30 and len(excinfo.value.issues) == 20
    assert "first 20 of 30 shown" in str(excinfo.value)


def test_the_licence_fields_are_required(tmp_path: Path) -> None:
    """OD3 Imported data and provider failure: an import without entitlement is refused."""
    with pytest.raises(UsageError, match="entitlement is required"):
        _store(tmp_path).import_quotes(
            _csv(tmp_path, ROW_A), provider="massive", dataset="options-eod", entitlement=" "
        )


def test_without_pyarrow_the_error_names_the_extra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OD3 Imported data and provider failure: a base install gets the fix, not a traceback."""
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    with pytest.raises(ConfigurationError) as excinfo:
        _store(tmp_path).import_quotes(_csv(tmp_path, ROW_A), **LICENCE)
    assert "sobres[parquet]" in (excinfo.value.hint or "")

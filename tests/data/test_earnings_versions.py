"""Earnings event versions, as-of joins and immutable manifests (0018 A3).

Scenarios: OD2 Replaying event and feature availability; OD7 Dataset later changes.
Fixtures are tiny synthetic events written in the test, labelled synthetic, not a vendor's.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("pyarrow")

from sobres.core.errors import UsageError
from sobres.core.options.models import EarningsEventVersion
from sobres.data.options.artifacts import ArtifactIntegrityError, LocalArtifactStore
from sobres.data.options.base import EarningsCapabilities
from sobres.data.options.events import (
    EventStore,
    ManifestStore,
    diff_event_versions,
    diff_manifests,
    resolve_events_as_of,
)

T0 = datetime(2026, 10, 21, 1, 0, tzinfo=UTC)


def _at(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 10, day, hour, 0, tzinfo=UTC)


def _version(
    security: str,
    version: int,
    *,
    status: str,
    available: datetime,
    release: datetime,
) -> EarningsEventVersion:
    return EarningsEventVersion(
        security_id=security,
        fiscal_quarter="2026Q3",
        version=version,
        release_at=release,
        session="AMC",
        status=status,  # type: ignore[arg-type]
        source_url="https://example.invalid/synthetic",
        published_at=available,
        observed_at=T0,
        available_at=available,
    )


# XYZ: estimated on Oct 1, confirmed for Oct 27 on Oct 10, moved earlier to Oct 26 on Oct 15.
# ABC: one confirmed version first available on Oct 18. DEF: never confirmed.
XYZ1 = _version("XYZ", 1, status="estimated", available=_at(1), release=_at(28, 20))
XYZ2 = _version("XYZ", 2, status="confirmed", available=_at(10), release=_at(27, 20))
XYZ3 = _version("XYZ", 3, status="confirmed", available=_at(15), release=_at(26, 20))
ABC1 = _version("ABC", 1, status="confirmed", available=_at(18), release=_at(29, 13))
DEF1 = _version("DEF", 1, status="estimated", available=_at(2), release=_at(30, 20))
ALL = (XYZ1, XYZ2, XYZ3, ABC1, DEF1)


class _Source:
    name = "synthetic-earnings"
    capabilities = EarningsCapabilities(name=name)

    def __init__(self, versions: tuple[EarningsEventVersion, ...]) -> None:
        self._versions = list(versions)

    def events(self, start: date, end: date) -> list[EarningsEventVersion]:
        return list(self._versions)


def _stores(tmp_path: Path) -> tuple[LocalArtifactStore, EventStore, ManifestStore]:
    root = tmp_path / "artifacts"
    quotes = LocalArtifactStore(root, clock=lambda: T0)
    events = EventStore(root, clock=lambda: T0)
    return quotes, events, ManifestStore(quotes, events, clock=lambda: T0)


WINDOW = (date(2026, 10, 1), date(2026, 11, 15))


def test_the_join_uses_only_the_version_known_at_the_cutoff() -> None:
    """OD2 Replaying event and feature availability: a later move is not visible earlier."""
    on_12th = {r.security_id: r for r in resolve_events_as_of(ALL, _at(12)).resolutions}
    assert on_12th["XYZ"].version == XYZ2  # v3 (Oct 15) does not exist yet
    assert on_12th["XYZ"].versions_seen == 2
    on_16th = {r.security_id: r for r in resolve_events_as_of(ALL, _at(16)).resolutions}
    assert on_16th["XYZ"].version == XYZ3
    assert on_16th["XYZ"].release_date == date(2026, 10, 26)


def test_unprovable_confirmation_is_excluded_with_a_reason_and_counted() -> None:
    """OD2 Replaying event and feature availability: excluded events show in coverage."""
    joined = resolve_events_as_of(ALL, _at(12))
    reasons = {r.security_id: r.reason for r in joined.resolutions}
    assert reasons == {"ABC": "unavailable_at_cutoff", "DEF": "unconfirmed_at_cutoff", "XYZ": None}
    assert joined.coverage == {
        "unavailable_at_cutoff": 1,
        "unconfirmed_at_cutoff": 1,
        "eligible": 1,
    }
    assert [r.security_id for r in joined.eligible] == ["XYZ"]


def test_an_estimate_known_at_the_cutoff_is_not_a_confirmed_event() -> None:
    """OD2 Replaying event and feature availability: before confirmation the event is excluded."""
    reasons = {r.security_id: r.reason for r in resolve_events_as_of(ALL, _at(5)).resolutions}
    assert reasons["XYZ"] == "unconfirmed_at_cutoff"  # only the Oct 1 estimate is known


def test_a_naive_cutoff_is_a_usage_error() -> None:
    """OD2 Replaying event and feature availability: a guessed time zone is a lookahead bug."""
    with pytest.raises(UsageError):
        resolve_events_as_of(ALL, datetime(2026, 10, 12, 12, 0))


def test_calendar_ingestion_round_trips_every_version(tmp_path: Path) -> None:
    """OD2 Replaying event and feature availability: revisions are kept, never collapsed."""
    _, events, _ = _stores(tmp_path)
    result = events.ingest_calendar(_Source(ALL), *WINDOW)
    rec = result.record
    assert result.created and (rec.rows, rec.events) == (5, 3)
    assert rec.provider == "synthetic-earnings" and rec.fetched_at == T0
    assert (rec.window_start, rec.window_end) == WINDOW
    assert not (events.root / f"events-{rec.artifact_id}.parquet").stat().st_mode & 0o222
    back = events.read_versions(rec.artifact_id)
    assert sorted(back, key=lambda v: (v.security_id, v.version)) == sorted(
        ALL, key=lambda v: (v.security_id, v.version)
    )


def test_ingesting_the_same_calendar_again_writes_nothing(tmp_path: Path) -> None:
    """OD7 Dataset later changes: identical content, in any order, is the same artifact."""
    _, events, _ = _stores(tmp_path)
    first = events.ingest_calendar(_Source(ALL), *WINDOW)
    again = events.ingest_calendar(_Source(tuple(reversed(ALL))), *WINDOW)
    assert not again.created and again.record.artifact_id == first.record.artifact_id
    assert len(list(events.root.glob("events-*.parquet"))) == 1


def test_a_vendor_revision_is_a_second_artifact_with_an_explicit_diff(tmp_path: Path) -> None:
    """OD7 Dataset later changes: a new revision is distinct, with the differences named."""
    _, events, _ = _stores(tmp_path)
    original = events.ingest_calendar(_Source(ALL), *WINDOW).record
    moved = replace(XYZ3, release_at=_at(25, 20))
    revised = events.ingest_calendar(_Source((XYZ1, XYZ2, moved, ABC1, DEF1)), *WINDOW)
    assert revised.created and revised.record.artifact_id != original.artifact_id
    diff = diff_event_versions(
        events.read_versions(original.artifact_id),
        events.read_versions(revised.record.artifact_id),
    )
    assert diff.changed == (("XYZ", "2026Q3", 3),) and not diff.added and not diff.removed
    assert diff_event_versions(ALL, ALL).identical


def test_conflicting_duplicates_and_empty_calendars_are_refused(tmp_path: Path) -> None:
    """OD3 Imported data and provider failure: no silent choice between two values."""
    _, events, _ = _stores(tmp_path)
    clash = replace(XYZ2, status="estimated")
    with pytest.raises(UsageError, match="appears twice"):
        events.ingest_calendar(_Source((XYZ2, clash)), *WINDOW)
    with pytest.raises(UsageError, match="no event versions"):
        events.ingest_calendar(_Source(()), *WINDOW)
    with pytest.raises(UsageError, match="ends"):
        events.ingest_calendar(_Source(ALL), WINDOW[1], WINDOW[0])
    assert not events.root.exists() or not list(events.root.glob("events-*"))


def test_a_tampered_event_artifact_fails_its_checksum(tmp_path: Path) -> None:
    """OD7 Dataset later changes: an edited file is refused, not replayed."""
    _, events, _ = _stores(tmp_path)
    rec = events.ingest_calendar(_Source(ALL), *WINDOW).record
    parquet = events.root / f"events-{rec.artifact_id}.parquet"
    parquet.chmod(0o644)
    parquet.write_bytes(parquet.read_bytes() + b"x")
    with pytest.raises(ArtifactIntegrityError):
        events.read_versions(rec.artifact_id)


def test_replay_with_the_original_manifest_ignores_a_later_revision(tmp_path: Path) -> None:
    """OD7 Dataset later changes: the original manifest resolves the original retained inputs."""
    _, events, manifests = _stores(tmp_path)
    original = events.ingest_calendar(_Source(ALL), *WINDOW).record
    first = manifests.create(
        event_artifacts=[original.artifact_id], revision_cutoff=_at(20), pins={"model": "m1"}
    )
    before = manifests.read_events(first.manifest_id)
    moved = replace(XYZ3, release_at=_at(25, 20))
    revised = events.ingest_calendar(_Source((XYZ1, XYZ2, moved, ABC1, DEF1)), *WINDOW).record
    second = manifests.create(
        event_artifacts=[revised.artifact_id], revision_cutoff=_at(20), pins={"model": "m1"}
    )
    assert manifests.read_events(first.manifest_id) == before  # numerically the same inputs
    assert second.manifest_id != first.manifest_id
    diff = diff_manifests(first, second)
    assert [e.artifact_id for e in diff.removed] == [original.artifact_id]
    assert [e.artifact_id for e in diff.added] == [revised.artifact_id]
    assert not diff.identical


def test_the_revision_cutoff_hides_versions_that_appeared_after_it(tmp_path: Path) -> None:
    """OD2 Replaying event and feature availability: the manifest's cutoff bounds the data."""
    _, events, manifests = _stores(tmp_path)
    rec = events.ingest_calendar(_Source(ALL), *WINDOW).record
    early = manifests.create(event_artifacts=[rec.artifact_id], revision_cutoff=_at(12))
    got = manifests.read_events(early.manifest_id)
    assert {(v.security_id, v.version) for v in got} == {
        ("XYZ", 1),
        ("XYZ", 2),
        ("DEF", 1),
    }
    late = manifests.create(
        event_artifacts=[rec.artifact_id], revision_cutoff=_at(12) + timedelta(days=9)
    )
    assert len(manifests.read_events(late.manifest_id)) == 5
    assert diff_manifests(early, late).changed_settings[0].startswith("revision_cutoff:")


def test_identical_pins_give_the_same_manifest_and_any_change_gives_a_new_one(
    tmp_path: Path,
) -> None:
    """OD7 Dataset later changes: identity is content, not the clock."""
    _, events, manifests = _stores(tmp_path)
    rec = events.ingest_calendar(_Source(ALL), *WINDOW).record
    args = {"event_artifacts": [rec.artifact_id], "revision_cutoff": _at(20)}
    a = manifests.create(**args, pins={"code": "abc", "model": "m1"})
    b = manifests.create(**args, pins={"model": "m1", "code": "abc"})
    assert a.manifest_id == b.manifest_id and a == b
    c = manifests.create(**args, pins={"code": "abd", "model": "m1"})
    assert c.manifest_id != a.manifest_id
    assert diff_manifests(a, c).changed_settings == ("pin code: abc -> abd",)
    assert diff_manifests(a, a).identical
    assert len(list(events.root.glob("manifest-*.json"))) == 2


def test_a_manifest_pins_quotes_and_events_together(tmp_path: Path) -> None:
    """OD7 Dataset later changes: one manifest names every artifact the run read."""
    quotes, events, manifests = _stores(tmp_path)
    csv = tmp_path / "q.csv"
    csv.write_text(
        "contract_id,session,bid,ask,bid_size,ask_size,underlying_price,quoted_at\n"
        "XYZ261120C105,2026-10-20,2.10,2.30,10,12,100.5,2026-10-20T16:00:00-04:00\n",
        encoding="utf-8",
    )
    q = quotes.import_quotes(
        csv, provider="massive", dataset="options-eod", entitlement="adv"
    ).record
    e = events.ingest_calendar(_Source(ALL), *WINDOW).record
    m = manifests.create(
        quote_artifacts=[q.artifact_id], event_artifacts=[e.artifact_id], revision_cutoff=_at(20)
    )
    assert {(x.kind, x.file_sha256) for x in m.entries} == {
        ("quotes", q.file_sha256),
        ("events", e.file_sha256),
    }
    assert m.calendar_version == "nyse-rules-1" and m.timezone == "America/New_York"
    assert [x.contract_id for x in manifests.read_quotes(m.manifest_id)] == ["XYZ261120C105"]


def test_resolving_a_manifest_refuses_a_changed_artifact_or_manifest(tmp_path: Path) -> None:
    """OD7 Dataset later changes: replay never runs over inputs that no longer match."""
    _, events, manifests = _stores(tmp_path)
    rec = events.ingest_calendar(_Source(ALL), *WINDOW).record
    m = manifests.create(event_artifacts=[rec.artifact_id], revision_cutoff=_at(20))
    path = events.root / f"manifest-{m.manifest_id}.json"
    path.chmod(0o644)
    path.write_text(
        path.read_text(encoding="utf-8").replace("nyse-rules-1", "nyse-rules-2"), encoding="utf-8"
    )
    with pytest.raises(ArtifactIntegrityError, match="no longer matches"):
        manifests.resolve(m.manifest_id)
    with pytest.raises(UsageError, match="no manifest"):
        manifests.resolve("0" * 64)
    with pytest.raises(UsageError, match="at least one artifact"):
        manifests.create(revision_cutoff=_at(20))
    with pytest.raises(UsageError, match="timezone-aware"):
        manifests.create(event_artifacts=[rec.artifact_id], revision_cutoff=datetime(2026, 10, 20))

"""Artifact-first local publication (0018 C3).

Scenarios: OP3 Publish, promote and roll back; OP4 Revision, expiry and stale inputs;
OP5 Crash during publication; OP6 Secret privacy.

Expected values are read off the inputs (revision numbers, checksums recomputed from the
file bytes, the sentinel string), never off what the code under test returned.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sobres.core.errors import StorageError
from sobres.data.options.publication import (
    PublicationStore,
    audit_trail,
    canonical,
    invalidate_recommendation,
    publish_recommendation,
    referenced_artifacts,
)
from sobres.data.storage.base import (
    ModelVersionRecord,
    OpenOptions,
    Storage,
    open_storage,
)
from tests.conftest import SENTINEL_KEY

NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(days=5)
PAYLOAD: dict[str, Any] = {
    "ticker": "ALFA",
    "score": 0.62,
    "contract": "ALFA260918C00105000",
    "exit_by": "2026-09-15",
    "contracts": 2,
    "max_debit": 310.0,
}


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Storage]:
    store = open_storage(f"sqlite:///{(tmp_path / 'p.db').as_posix()}", OpenOptions())
    yield store
    store.close()


@pytest.fixture
def store(tmp_path: Path) -> PublicationStore:
    return PublicationStore(
        tmp_path / "artifacts", clock=lambda: datetime.now(UTC), secrets=[SENTINEL_KEY]
    )


def _publish(
    db: Storage, store: PublicationStore, payload: dict[str, Any] | None = None, **kw: Any
) -> Any:
    return publish_recommendation(
        db,
        store,
        security_id="ALFA",
        fiscal_quarter="2026Q2",
        payload=payload or PAYLOAD,
        expires_at=kw.pop("expires_at", LATER),
        reason=kw.pop("reason", "scan"),
        now=kw.pop("now", NOW),
    )


def _evaluated_strategy(db: Storage, version: int, *, passed: bool = True) -> None:
    db.models.save(
        ModelVersionRecord("strategy", "pre-earnings-long-call", version, {"v": version})
    )
    db.models.set_state(
        "strategy",
        "pre-earnings-long-call",
        version,
        "evaluated",
        {"passed": passed, "heldout_n": 40},
    )


# --- OP3 ------------------------------------------------------------------------------


def test_publish_writes_the_artifact_before_the_pointer_and_pins_its_checksum(
    db: Storage, store: PublicationStore
) -> None:
    """Scenario: OP3 Publish, promote and roll back."""
    outcome = _publish(db, store)
    record = outcome.record
    path = store.path_for(record.artifact_id)
    assert outcome.action == "published" and record.revision == 1
    document = json.loads(path.read_text(encoding="utf-8"))
    body = document["body"]
    # the checksum is the SHA-256 of the artifact body, recomputed here from the bytes
    assert hashlib.sha256(canonical(body).encode("utf-8")).hexdigest() == record.checksum
    assert document["checksum"] == record.checksum
    assert body["payload"] == PAYLOAD and body["security_id"] == "ALFA"
    assert store.read(record.artifact_id) == body
    assert record.artifact_id in referenced_artifacts(db)


def test_promotion_and_rollback_pin_evidence_and_make_one_event_each(
    db: Storage, store: PublicationStore
) -> None:
    """Scenario: OP3 Publish, promote and roll back.

    A retraining run (save + evaluate) makes no event; each owner action makes exactly one,
    naming actor and reason, with the pinned evidence artifact on the event.
    """
    _evaluated_strategy(db, 1)
    _evaluated_strategy(db, 2)
    assert audit_trail(db) == []  # retraining alone: no model-change event

    def act(action: str, version: int, actor: str, reason: str, event_id: str) -> Any:
        record = db.models.get("strategy", "pre-earnings-long-call", version)
        assert record is not None
        written = store.write_model_evidence(
            action=action,
            kind="strategy",
            name="pre-earnings-long-call",
            version=version,
            spec=record.spec,
            evidence=record.evidence,
            actor=actor,
            reason=reason,
            event_id=event_id,
        )
        run = db.models.promote if action == "promote" else db.models.rollback
        return run(
            "strategy",
            "pre-earnings-long-call",
            version,
            actor=actor,
            reason=reason,
            event_id=event_id,
            evidence={"artifact_id": written.artifact_id},
        )

    act("promote", 1, "jj", "first", "e1" + "0" * 30)
    act("promote", 2, "jj", "better held-out", "e2" + "0" * 30)
    rolled = act("rollback", 1, "jj", "v2 drifted", "e3" + "0" * 30)
    trail = audit_trail(db)
    assert [(e.action, e.version, e.actor) for e in trail] == [
        ("promote", 1, "jj"),
        ("promote", 2, "jj"),
        ("rollback", 1, "jj"),
    ]
    assert rolled.reason == "v2 drifted"
    current = db.models.current("strategy", "pre-earnings-long-call")
    assert current is not None and current.version == 1
    pinned = store.read(rolled.detail["evidence"]["artifact_id"])
    assert pinned is not None
    assert pinned["model"] == {"kind": "strategy", "name": "pre-earnings-long-call", "version": 1}
    assert pinned["evidence"]["passed"] is True and pinned["action"] == "rollback"
    assert referenced_artifacts(db) >= {
        e.detail["evidence"]["artifact_id"] for e in trail
    }  # every event's artifact is pointed to, so none is an orphan


def test_a_version_without_passing_evidence_cannot_be_promoted(db: Storage) -> None:
    """Scenario: OP3 Publish, promote and roll back."""
    _evaluated_strategy(db, 1, passed=False)
    with pytest.raises(StorageError, match="passing evaluation evidence"):
        db.models.promote(
            "strategy", "pre-earnings-long-call", 1, actor="jj", reason="r", event_id="x"
        )
    assert audit_trail(db) == []


# --- OP4 ------------------------------------------------------------------------------


def test_material_change_adds_a_revision_and_a_cosmetic_rerun_adds_none(
    db: Storage, store: PublicationStore
) -> None:
    """Scenario: OP4 Revision, expiry and stale inputs."""
    first = _publish(db, store)
    same = _publish(db, store, {**PAYLOAD, "call_mid": 3.05}, reason="later scan")
    assert same.action == "unchanged" and same.record == first.record
    moved = _publish(db, store, {**PAYLOAD, "contract": "ALFA260925C00105000"})
    assert moved.action == "revised" and moved.record.revision == 2
    history = db.recommendations.history("ALFA", "2026Q2")
    assert [(h.revision, h.status) for h in history] == [(1, "published"), (2, "revised")]
    assert history[0].payload["contract"] == "ALFA260918C00105000"  # history is never rewritten
    assert store.verify_revision(history[0]) and store.verify_revision(history[1])


def test_invalidation_and_expiry_are_retained_history_and_never_actionable(
    db: Storage, store: PublicationStore
) -> None:
    """Scenario: OP4 Revision, expiry and stale inputs."""
    _publish(db, store)
    stale = "required quote went stale"
    out = invalidate_recommendation(db, store, "ALFA", "2026Q2", reason=stale)
    assert out.action == "invalidated" and out.record.status == "invalidated"
    assert (
        invalidate_recommendation(db, store, "ALFA", "2026Q2", reason="again").action == "unchanged"
    )
    assert db.recommendations.list_current(actionable_at=NOW) == []
    history = db.recommendations.history("ALFA", "2026Q2")
    assert [h.status for h in history] == ["published", "invalidated"]
    assert history[-1].reason == "required quote went stale"

    republished = _publish(db, store, reason="fresh quote")
    assert republished.action == "revised" and republished.record.revision == 3
    expired = db.recommendations.expire_due(LATER + timedelta(days=1))
    assert [e.status for e in expired] == ["expired"]
    assert db.recommendations.list_current(actionable_at=LATER + timedelta(days=1)) == []
    assert [h.status for h in db.recommendations.history("ALFA", "2026Q2")] == [
        "published",
        "invalidated",
        "revised",
        "expired",
    ]


def test_eo3_a_release_moved_earlier_invalidates_the_recommendation_with_a_revision(
    db: Storage, store: PublicationStore
) -> None:
    """Scenario: EO3 Calendar revision after entry: the published row is invalidated by a
    recorded revision that names the moved date; the earlier row is never rewritten."""
    _publish(db, store)
    reason = "release moved earlier to 2026-10-27; planned exit 2026-10-28 would follow the print"
    out = invalidate_recommendation(db, store, "ALFA", "2026Q2", reason=reason)
    assert out.action == "invalidated" and out.record.revision == 2
    history = db.recommendations.history("ALFA", "2026Q2")
    assert [h.status for h in history] == ["published", "invalidated"]
    assert history[-1].reason == reason and history[0].reason != reason
    assert db.recommendations.list_current(actionable_at=NOW) == []


# --- OP5 ------------------------------------------------------------------------------


def test_a_crash_between_the_artifact_and_the_pointer_shows_the_prior_revision(
    db: Storage, store: PublicationStore
) -> None:
    """Scenario: OP5 Crash during publication."""
    first = _publish(db, store).record
    # the process dies after the file of revision 2 is written and before the pointer commits
    crashed = store.write_revision(
        security_id="ALFA",
        fiscal_quarter="2026Q2",
        revision=2,
        status="revised",
        payload={**PAYLOAD, "score": 0.9},
        reason="scan",
        expires_at=LATER,
    )
    assert crashed.path.is_file()
    seen = db.recommendations.current("ALFA", "2026Q2")
    assert seen == first  # readers still see the prior complete revision
    assert store.orphans(referenced_artifacts(db)) == [crashed.artifact_id]

    removed = store.cleanup(referenced_artifacts(db))
    assert removed == [crashed.artifact_id] and not crashed.path.exists()
    assert store.verify_revision(first)  # the committed artifact is untouched


def test_a_retry_after_the_crash_publishes_once(db: Storage, store: PublicationStore) -> None:
    """Scenario: OP5 Crash during publication."""
    _publish(db, store)
    changed = {**PAYLOAD, "score": 0.9}
    store.write_revision(  # the crashed attempt: artifact only
        security_id="ALFA",
        fiscal_quarter="2026Q2",
        revision=2,
        status="revised",
        payload=changed,
        reason="scan",
        expires_at=LATER,
    )
    retried = _publish(db, store, changed)
    assert retried.action == "revised" and retried.record.revision == 2
    again = _publish(db, store, changed)
    assert again.action == "unchanged"  # the replay did not add a third revision
    assert len(db.recommendations.history("ALFA", "2026Q2")) == 2
    assert store.orphans(referenced_artifacts(db)) == []  # the retry adopted the file


def test_a_pointer_never_names_unverified_content(db: Storage, store: PublicationStore) -> None:
    """Scenario: OP5 Crash during publication."""
    first = _publish(db, store).record
    written = store.write_revision(
        security_id="ALFA",
        fiscal_quarter="2026Q2",
        revision=2,
        status="revised",
        payload={**PAYLOAD, "score": 0.9},
        reason="scan",
        expires_at=LATER,
    )
    written.path.chmod(0o600)
    written.path.write_text('{"checksum": "x", "body": {}}\n', encoding="utf-8")  # tampered
    from sobres.data.storage.base import RecommendationRevisionRecord

    record = RecommendationRevisionRecord(
        "ALFA", "2026Q2", 2, "revised", {**PAYLOAD, "score": 0.9}, written.artifact_id,
        written.checksum, "scan", LATER,
    )  # fmt: skip
    with pytest.raises(StorageError, match="failed verification"):
        db.recommendations.publish(record, verify=store.verify_revision)
    assert db.recommendations.current("ALFA", "2026Q2") == first  # the pointer did not move
    written.path.unlink()
    with pytest.raises(StorageError, match="failed verification"):
        db.recommendations.publish(record, verify=store.verify_revision)  # missing file too


def test_cleanup_leaves_young_files_and_removes_temp_leftovers(
    db: Storage, store: PublicationStore
) -> None:
    """Scenario: OP5 Crash during publication."""
    written = store.write_revision(
        security_id="BRVO",
        fiscal_quarter="2026Q2",
        revision=1,
        status="published",
        payload=PAYLOAD,
        reason="scan",
        expires_at=None,
    )
    leftover = store.root / "half-written.json.tmp"
    leftover.write_text("{", encoding="utf-8")
    assert store.cleanup(set(), min_age_seconds=3600 * 24 * 365) == []  # too young: maybe live
    assert written.path.exists() and not leftover.exists()
    assert store.cleanup(set()) == [written.artifact_id]


# --- OP6 ------------------------------------------------------------------------------


def test_a_credential_in_a_payload_or_reason_never_reaches_disk_or_logs(
    db: Storage, store: PublicationStore, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Scenario: OP6 Secret privacy."""
    url = f"https://api.massive.example/v3/quotes?apiKey={SENTINEL_KEY}&limit=5"
    dirty = {**PAYLOAD, "source_url": url, "api_key": SENTINEL_KEY, "note": f"key {SENTINEL_KEY}"}
    for level in (logging.DEBUG, logging.INFO, logging.WARNING):
        caplog.set_level(level)
        out = _publish(db, store, {**dirty, "level": level}, reason=f"failed at {url}")
        assert out.record is not None
    files = list((tmp_path / "artifacts").rglob("*.json"))
    assert files
    for path in files:
        assert SENTINEL_KEY not in path.read_text(encoding="utf-8")
    for record in db.recommendations.history("ALFA", "2026Q2"):
        assert SENTINEL_KEY not in json.dumps(record.payload) + record.reason
        assert store.verify_revision(record)  # scrubbing happened before the checksum
    assert SENTINEL_KEY not in caplog.text
    body = store.read(db.recommendations.current("ALFA", "2026Q2").artifact_id)  # type: ignore[union-attr]
    assert body is not None and body["payload"]["api_key"] == "[REDACTED]"
    assert "apiKey=[REDACTED]" in body["payload"]["source_url"]


def test_model_evidence_artifacts_are_scrubbed_too(store: PublicationStore) -> None:
    """Scenario: OP6 Secret privacy."""
    written = store.write_model_evidence(
        action="promote",
        kind="strategy",
        name="s",
        version=1,
        spec={"token": SENTINEL_KEY},
        evidence={"log": f"https://h/x?api_key={SENTINEL_KEY}"},
        actor="jj",
        reason=f"because {SENTINEL_KEY} was in the way".replace(SENTINEL_KEY, "bearer abc123"),
        event_id="e" * 32,
    )
    text = written.path.read_text(encoding="utf-8")
    assert SENTINEL_KEY not in text and "abc123" not in text

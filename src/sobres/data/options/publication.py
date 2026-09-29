"""Artifact-first local publication (0018 C3, OP3 to OP6).

Publishing a recommendation revision or promoting a model writes an evidence artifact to
the local artifact store first, then advances the durable pointer in the database. The
order is the whole design:

* an artifact is a JSON file named by its own SHA-256, written to a temporary file and
  renamed into place, so a reader never sees a partial file;
* the pointer commit runs a ``verify`` callback that re-reads the file and compares the
  checksum, so a pointer never names content that is missing or altered;
* a crash between the two leaves an orphan file and the prior revision current. The retry
  writes the same bytes to the same name (idempotent) and commits once, so the logical
  publication happens once. ``cleanup`` removes files nothing points to.

Every payload and reason passes the redaction helpers, plus a literal strip of the configured
credential values, before it is written or committed, so a credential never reaches disk
(OP6). Model promotions pin the evidence version, its data and its spec in one artifact whose
id is stored on the model event.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sobres.data.storage.base import (
    ModelEventRecord,
    RecommendationRevisionRecord,
    Storage,
)
from sobres.observability.redaction import REDACTED, scrub_text, scrub_value

REVISION_PREFIX = "rec"
MODEL_PREFIX = "model"
_MATERIAL_KEYS = (
    "contract",
    "exit_by",
    "score",
    "contracts",
    "max_debit",
    "score_version",
    "strategy_version",
)


def canonical(value: Any) -> str:
    """Stable JSON text: sorted keys, no whitespace, so equal content hashes equal."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def checksum_of(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text)


@dataclass(frozen=True)
class WrittenArtifact:
    artifact_id: str
    checksum: str
    path: Path
    created: bool
    """False when the identical artifact already existed (a replay after a crash)."""


class PublicationStore:
    """JSON evidence artifacts under ``<artifact root>/publications``."""

    def __init__(
        self,
        root: Path,
        *,
        clock: Callable[[], datetime] | None = None,
        secrets: Sequence[str] = (),
    ) -> None:
        self.root = root / "publications"
        self._clock = clock or (lambda: datetime.now(UTC))
        # Configured credential values, longest first, stripped from any text that is written.
        self._secrets = tuple(sorted({s for s in secrets if len(s) >= 8}, key=len, reverse=True))

    def clean_text(self, text: str) -> str:
        """Strip URL/query credentials, then any configured credential value, from ``text``."""
        text = scrub_text(text)
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        return text

    def clean(self, value: Any, key: str | None = None) -> Any:
        """``scrub_value`` plus literal configured credentials, at any depth."""
        if isinstance(value, Mapping):
            return {str(k): self.clean(v, str(k)) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [self.clean(v) for v in value]
        cleaned = scrub_value(key, value)
        return self.clean_text(cleaned) if isinstance(cleaned, str) else cleaned

    def path_for(self, artifact_id: str) -> Path:
        return self.root / f"{artifact_id}.json"

    # ---- writing -------------------------------------------------------------------

    def _write(self, artifact_id: str, body: Mapping[str, Any], checksum: str) -> WrittenArtifact:
        path = self.path_for(artifact_id)
        if path.is_file() and self._file_checksum(path) == checksum:
            return WrittenArtifact(artifact_id, checksum, path, created=False)
        self.root.mkdir(parents=True, exist_ok=True)
        document = {"checksum": checksum, "body": body}
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temp, path)
        path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        return WrittenArtifact(artifact_id, checksum, path, created=True)

    def write_revision(
        self,
        *,
        security_id: str,
        fiscal_quarter: str,
        revision: int,
        status: str,
        payload: Mapping[str, Any],
        reason: str,
        expires_at: datetime | None,
    ) -> WrittenArtifact:
        """Write one recommendation revision's evidence; the checksum covers all of it."""
        body: dict[str, Any] = {
            "kind": "recommendation",
            "security_id": security_id,
            "fiscal_quarter": fiscal_quarter,
            "revision": revision,
            "status": status,
            "reason": self.clean_text(reason),
            "expires_at": None if expires_at is None else expires_at.isoformat(),
            "payload": self.clean(payload),
        }
        checksum = checksum_of(body)
        artifact_id = (
            f"{REVISION_PREFIX}-{_slug(security_id)}-{_slug(fiscal_quarter)}"
            f"-r{revision}-{checksum[:12]}"
        )
        return self._write(artifact_id, body, checksum)

    def write_model_evidence(
        self,
        *,
        action: str,
        kind: str,
        name: str,
        version: int,
        spec: Mapping[str, Any],
        evidence: Mapping[str, Any],
        actor: str,
        reason: str,
        event_id: str,
    ) -> WrittenArtifact:
        """Pin the exact model, data and config evidence behind one owner action (OP3)."""
        body: dict[str, Any] = {
            "kind": "model-evidence",
            "action": action,
            "model": {"kind": kind, "name": name, "version": version},
            "spec": self.clean(spec),
            "evidence": self.clean(evidence),
            "actor": self.clean_text(actor),
            "reason": self.clean_text(reason),
            "event_id": event_id,
        }
        checksum = checksum_of(body)
        artifact_id = f"{MODEL_PREFIX}-{_slug(kind)}-{_slug(name)}-v{version}-{event_id[:12]}"
        return self._write(artifact_id, body, checksum)

    # ---- reading and verifying -------------------------------------------------------

    @staticmethod
    def _file_checksum(path: Path) -> str | None:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            recorded = str(document["checksum"])
            return recorded if checksum_of(document["body"]) == recorded else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def read(self, artifact_id: str) -> dict[str, Any] | None:
        """The artifact body, or None when the file is missing or fails its checksum."""
        path = self.path_for(artifact_id)
        if self._file_checksum(path) is None:
            return None
        body: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["body"]
        return body

    def verify_revision(self, record: RecommendationRevisionRecord) -> bool:
        """True when the file exists, is intact and is the one the record's checksum names."""
        return self._file_checksum(self.path_for(record.artifact_id)) == record.checksum

    # ---- orphan cleanup --------------------------------------------------------------

    def discard(self, artifact_id: str) -> None:
        """Remove one artifact this process wrote and never committed."""
        path = self.path_for(artifact_id)
        if path.is_file():
            path.chmod(stat.S_IRUSR | stat.S_IWUSR)
            path.unlink()

    def orphans(self, referenced: set[str]) -> list[str]:
        if not self.root.is_dir():
            return []
        found = {p.stem for p in self.root.glob("*.json")}
        return sorted(found - referenced)

    def cleanup(self, referenced: set[str], *, min_age_seconds: float = 0.0) -> list[str]:
        """Delete files no pointer or model event names; returns the ids removed."""
        removed: list[str] = []
        now = self._clock().timestamp()
        for artifact_id in self.orphans(referenced):
            path = self.path_for(artifact_id)
            if min_age_seconds > 0 and now - path.stat().st_mtime < min_age_seconds:
                continue  # possibly a publication in flight
            path.chmod(stat.S_IRUSR | stat.S_IWUSR)
            path.unlink()
            removed.append(artifact_id)
        for leftover in self.root.glob("*.json.tmp") if self.root.is_dir() else []:
            leftover.unlink()
        return removed


def referenced_artifacts(storage: Storage) -> set[str]:
    """Every artifact id a revision pointer or a model event names."""
    ids = set(storage.recommendations.referenced_artifacts())
    for event in storage.models.events():
        pinned = (event.detail or {}).get("evidence") or {}
        artifact = pinned.get("artifact_id")
        if artifact:
            ids.add(str(artifact))
    return ids


# --------------------------------------------------------------------------- publish


@dataclass(frozen=True)
class PublishOutcome:
    record: RecommendationRevisionRecord | None
    action: str
    """``published``, ``revised``, ``unchanged`` or ``invalidated``."""


def material_change(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    """True when the contract, exit, score or sizing moved (a cosmetic re-run does not)."""
    return any(before.get(k) != after.get(k) for k in _MATERIAL_KEYS)


def publish_recommendation(
    storage: Storage,
    store: PublicationStore,
    *,
    security_id: str,
    fiscal_quarter: str,
    payload: Mapping[str, Any],
    expires_at: datetime | None,
    reason: str,
    now: datetime,
) -> PublishOutcome:
    """Publish the next revision of one event's recommendation, artifact first.

    No current revision publishes revision 1. A current one that is still live and whose
    material fields are unchanged is left alone. A material change, or a re-publication of
    an expired or invalidated row, is the next revision with status ``revised``.
    """
    repo = storage.recommendations
    current = repo.current(security_id, fiscal_quarter)
    if current is None:
        revision, status = 1, "published"
    else:
        live = current.status in ("published", "revised") and (
            current.expires_at is None or current.expires_at > now
        )
        if live and not material_change(current.payload, payload):
            return PublishOutcome(current, "unchanged")
        revision, status = current.revision + 1, "revised"
    written = store.write_revision(
        security_id=security_id,
        fiscal_quarter=fiscal_quarter,
        revision=revision,
        status=status,
        payload=payload,
        reason=reason,
        expires_at=expires_at,
    )
    record = RecommendationRevisionRecord(
        security_id=security_id,
        fiscal_quarter=fiscal_quarter,
        revision=revision,
        status=status,
        payload=store.clean(payload),
        artifact_id=written.artifact_id,
        checksum=written.checksum,
        reason=store.clean_text(reason),
        expires_at=expires_at,
    )
    stored = repo.publish(record, verify=store.verify_revision)
    return PublishOutcome(stored, status)


def invalidate_recommendation(
    storage: Storage,
    store: PublicationStore,
    security_id: str,
    fiscal_quarter: str,
    *,
    reason: str,
) -> PublishOutcome:
    """Append an ``invalidated`` revision when the event lost a required fresh input (OP4)."""
    current = storage.recommendations.current(security_id, fiscal_quarter)
    if current is None or current.status not in ("published", "revised"):
        return PublishOutcome(current, "unchanged")
    stored = storage.recommendations.transition(
        security_id, fiscal_quarter, "invalidated", reason=store.clean_text(reason)
    )
    return PublishOutcome(stored, "invalidated")


# --------------------------------------------------------------------------- models


def audit_trail(storage: Storage) -> list[ModelEventRecord]:
    """Promotions, rollbacks and threshold changes, oldest first, each with actor and reason."""
    return list(storage.models.events())

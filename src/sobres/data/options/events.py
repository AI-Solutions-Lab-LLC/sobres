"""Earnings event versions, as-of joins and immutable input manifests (0018 A3, OD2, OD7).

Three pieces sit on the artifact store from A2:

* ``EventStore`` writes every retained version of every earnings event from an
  ``EarningsCalendarSource`` as one immutable Parquet artifact with a checksum
  sidecar. The artifact id is a SHA-256 of the normalized versions plus the licence,
  so fetching the same calendar twice writes nothing, and a vendor revision is a
  second artifact beside the first (OD7).
* ``resolve_events_as_of`` is the as-of join. For each ``(security, fiscal quarter)``
  it picks the highest version whose ``available_at`` is not after the cutoff, then
  applies the confirmation gate. An event with no version known by then, or whose
  known version is not confirmed, is excluded with a reason and counted (OD2). The
  join never looks at a version that appeared later, however much better it is.
* ``ManifestStore`` pins a run's inputs: artifact ids with their file checksums, the
  revision cutoff, the calendar and normalization versions and the time zone. The
  manifest id is a SHA-256 of that content, so the same pins give the same id and a
  changed pin gives a new one. Replaying a manifest re-verifies every checksum and
  reads only the artifacts it names, so a later vendor revision cannot reach it (OD7).

Nothing here does math and nothing logs; the join reuses ``event_eligibility`` from
``core.options.eligibility`` so backtest and live scan share one rule.
"""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sobres.core.errors import UsageError
from sobres.core.options.calendar import CALENDAR_VERSION, release_date
from sobres.core.options.eligibility import coverage, event_eligibility
from sobres.core.options.models import EarningsEventVersion, OptionQuote
from sobres.data.options.artifacts import (
    ArtifactIntegrityError,
    LocalArtifactStore,
    _require_parquet,
    artifacts_dir,
    file_sha256,
)
from sobres.data.options.base import EarningsCalendarSource, Provenance, content_hash

NORMALIZATION_VERSION = "options-normalize-1"
"""Bump when the parsing or normalization of stored artifacts changes meaning."""
MANIFEST_TIMEZONE = "America/New_York"

EventKey = tuple[str, str]


def _identity(v: EarningsEventVersion) -> tuple[Any, ...]:
    """Every delivered field except the local observation time, which is not data."""
    return (
        v.security_id,
        v.fiscal_quarter,
        v.version,
        v.release_at.astimezone(UTC).isoformat(),
        v.session,
        v.status,
        v.source_url,
        v.published_at.astimezone(UTC).isoformat(),
        v.available_at.astimezone(UTC).isoformat(),
        v.time_uncertain,
    )


def event_artifact_id(
    versions: Iterable[EarningsEventVersion], *, provider: str, dataset: str, entitlement: str
) -> str:
    """SHA-256 over the sorted normalized versions and the licence identity."""
    return content_hash(provider, dataset, entitlement, sorted(_identity(v) for v in versions))


@dataclass(frozen=True)
class EventRecord:
    """The sidecar beside an event artifact: identity, licence, window and checksum."""

    artifact_id: str
    provider: str
    dataset: str
    entitlement: str
    rows: int
    events: int
    window_start: date
    window_end: date
    file_sha256: str
    fetched_at: datetime

    def provenance(self) -> Provenance:
        return Provenance(
            provider=self.provider,
            dataset=self.dataset,
            entitlement=self.entitlement,
            fetched_at=self.fetched_at,
            content_hash=self.artifact_id,
        )


@dataclass(frozen=True)
class EventIngest:
    record: EventRecord
    created: bool
    """False when identical content was already stored; nothing was written."""


@dataclass(frozen=True)
class EventDiff:
    added: tuple[tuple[str, str, int], ...]
    removed: tuple[tuple[str, str, int], ...]
    changed: tuple[tuple[str, str, int], ...]

    @property
    def identical(self) -> bool:
        return not (self.added or self.removed or self.changed)


def diff_event_versions(
    before: Sequence[EarningsEventVersion], after: Sequence[EarningsEventVersion]
) -> EventDiff:
    """What a vendor revision changed, by (security, quarter, version) key (OD7)."""
    old = {(v.security_id, v.fiscal_quarter, v.version): _identity(v) for v in before}
    new = {(v.security_id, v.fiscal_quarter, v.version): _identity(v) for v in after}
    return EventDiff(
        added=tuple(sorted(new.keys() - old.keys())),
        removed=tuple(sorted(old.keys() - new.keys())),
        changed=tuple(sorted(k for k in old.keys() & new.keys() if old[k] != new[k])),
    )


def _events_frame(versions: Sequence[EarningsEventVersion]) -> Any:
    import pandas as pd

    ordered = sorted(versions, key=lambda v: (v.security_id, v.fiscal_quarter, v.version))
    return pd.DataFrame(
        {
            "security_id": [v.security_id for v in ordered],
            "fiscal_quarter": [v.fiscal_quarter for v in ordered],
            "version": pd.array([v.version for v in ordered], dtype="int64"),
            "release_at": pd.to_datetime([v.release_at for v in ordered], utc=True),
            "session": [v.session for v in ordered],
            "status": [v.status for v in ordered],
            "source_url": [v.source_url for v in ordered],
            "published_at": pd.to_datetime([v.published_at for v in ordered], utc=True),
            "observed_at": pd.to_datetime([v.observed_at for v in ordered], utc=True),
            "available_at": pd.to_datetime([v.available_at for v in ordered], utc=True),
            "time_uncertain": pd.array([v.time_uncertain for v in ordered], dtype="bool"),
        }
    )


def _write_readonly_json(path: Path, payload: Mapping[str, Any]) -> None:
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)
    path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)


class EventStore:
    """Immutable Parquet event artifacts plus a JSON sidecar each, in the artifacts directory."""

    def __init__(self, root: Path | None = None, *, clock: Callable[[], datetime] | None = None):
        self.root = root if root is not None else artifacts_dir()
        self._clock = clock or (lambda: datetime.now(UTC))

    def _data_path(self, artifact_id: str) -> Path:
        return self.root / f"events-{artifact_id}.parquet"

    def _record_path(self, artifact_id: str) -> Path:
        return self.root / f"events-{artifact_id}.json"

    def ingest_calendar(
        self,
        source: EarningsCalendarSource,
        start: date,
        end: date,
        *,
        dataset: str = "earnings calendar",
        entitlement: str = "",
    ) -> EventIngest:
        """Fetch every retained version in ``[start, end]`` and store it once (OD2, OD3)."""
        if end < start:
            raise UsageError(
                f"window ends ({end}) before it starts ({start})",
                hint="pass --from on or before --to",
            )
        versions = source.events(start, end)
        return self.store_versions(
            versions,
            provider=source.name,
            dataset=dataset,
            entitlement=entitlement or source.name,
            window=(start, end),
        )

    def store_versions(
        self,
        versions: Sequence[EarningsEventVersion],
        *,
        provider: str,
        dataset: str,
        entitlement: str,
        window: tuple[date, date],
    ) -> EventIngest:
        if not versions:
            raise UsageError(
                "the calendar returned no event versions for this window",
                hint="widen the window or check the provider's entitlement with sobres doctor",
            )
        self._check_versions(versions)
        artifact_id = event_artifact_id(
            versions, provider=provider, dataset=dataset, entitlement=entitlement
        )
        existing = self.record(artifact_id)
        if existing is not None:
            self.verify(artifact_id)
            return EventIngest(existing, created=False)
        _require_parquet()
        self.root.mkdir(parents=True, exist_ok=True)
        data_path = self._data_path(artifact_id)
        temp = data_path.with_suffix(".parquet.tmp")
        _events_frame(versions).to_parquet(temp, engine="pyarrow", index=False)
        os.replace(temp, data_path)
        data_path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        record = EventRecord(
            artifact_id=artifact_id,
            provider=provider,
            dataset=dataset,
            entitlement=entitlement,
            rows=len(versions),
            events=len({(v.security_id, v.fiscal_quarter) for v in versions}),
            window_start=window[0],
            window_end=window[1],
            file_sha256=file_sha256(data_path),
            fetched_at=self._clock(),
        )
        _write_readonly_json(
            self._record_path(artifact_id),
            {
                "artifact_id": record.artifact_id,
                "provider": record.provider,
                "dataset": record.dataset,
                "entitlement": record.entitlement,
                "rows": record.rows,
                "events": record.events,
                "window_start": record.window_start.isoformat(),
                "window_end": record.window_end.isoformat(),
                "file_sha256": record.file_sha256,
                "fetched_at": record.fetched_at.isoformat(),
            },
        )
        return EventIngest(record, created=True)

    @staticmethod
    def _check_versions(versions: Sequence[EarningsEventVersion]) -> None:
        seen: dict[tuple[str, str, int], tuple[Any, ...]] = {}
        for v in versions:
            key = (v.security_id, v.fiscal_quarter, v.version)
            ident = _identity(v)
            if key in seen and seen[key] != ident:
                raise UsageError(
                    f"{v.security_id} {v.fiscal_quarter} version {v.version} appears twice "
                    "with different values",
                    hint="the source must number each revision once; nothing was written",
                )
            seen[key] = ident

    def record(self, artifact_id: str) -> EventRecord | None:
        path = self._record_path(artifact_id)
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        return EventRecord(
            artifact_id=raw["artifact_id"],
            provider=raw["provider"],
            dataset=raw["dataset"],
            entitlement=raw["entitlement"],
            rows=int(raw["rows"]),
            events=int(raw["events"]),
            window_start=date.fromisoformat(raw["window_start"]),
            window_end=date.fromisoformat(raw["window_end"]),
            file_sha256=raw["file_sha256"],
            fetched_at=datetime.fromisoformat(raw["fetched_at"]),
        )

    def list_records(self) -> list[EventRecord]:
        if not self.root.is_dir():
            return []
        records = [
            r
            for p in sorted(self.root.glob("events-*.json"))
            if (r := self.record(p.stem.removeprefix("events-"))) is not None
        ]
        return sorted(records, key=lambda r: (r.fetched_at, r.artifact_id))

    def verify(self, artifact_id: str) -> EventRecord:
        record = self.record(artifact_id)
        if record is None:
            raise UsageError(
                f"no event artifact {artifact_id[:12]}",
                hint="list what is stored with the event store's list_records()",
            )
        data_path = self._data_path(artifact_id)
        if not data_path.is_file():
            raise ArtifactIntegrityError(artifact_id, "the Parquet file is missing")
        if file_sha256(data_path) != record.file_sha256:
            raise ArtifactIntegrityError(
                artifact_id, "the file's SHA-256 changed since it was written"
            )
        return record

    def read_versions(self, artifact_id: str) -> list[EarningsEventVersion]:
        """The versions exactly as stored, after the checksum passes."""
        self.verify(artifact_id)
        _require_parquet()
        import pandas as pd

        frame = pd.read_parquet(self._data_path(artifact_id))
        rows: list[Any] = frame.to_dict("records")
        return [
            EarningsEventVersion(
                security_id=str(r["security_id"]),
                fiscal_quarter=str(r["fiscal_quarter"]),
                version=int(r["version"]),
                release_at=r["release_at"].to_pydatetime(),
                session=str(r["session"]),  # type: ignore[arg-type]
                status=str(r["status"]),  # type: ignore[arg-type]
                source_url=str(r["source_url"]),
                published_at=r["published_at"].to_pydatetime(),
                observed_at=r["observed_at"].to_pydatetime(),
                available_at=r["available_at"].to_pydatetime(),
                time_uncertain=bool(r["time_uncertain"]),
            )
            for r in rows
        ]


@dataclass(frozen=True)
class EventResolution:
    """One event at one cutoff: the version a replay may use, or why it may not."""

    security_id: str
    fiscal_quarter: str
    version: EarningsEventVersion | None
    reason: str | None
    versions_seen: int
    """Versions available at the cutoff. Later ones are not counted or read."""

    @property
    def release_date(self) -> date | None:
        return None if self.version is None else release_date(self.version)


@dataclass(frozen=True)
class AsOfEvents:
    cutoff: datetime
    resolutions: tuple[EventResolution, ...]

    @property
    def eligible(self) -> tuple[EventResolution, ...]:
        return tuple(r for r in self.resolutions if r.reason is None)

    @property
    def coverage(self) -> dict[str, int]:
        """Counts per exclusion reason, with ``eligible`` for usable events (OD2)."""
        return coverage(r.reason for r in self.resolutions)


def resolve_events_as_of(versions: Iterable[EarningsEventVersion], cutoff: datetime) -> AsOfEvents:
    """The as-of join: per event, the version known at ``cutoff`` and the confirmation gate.

    Grouping is by ``(security_id, fiscal_quarter)``. An event with no version known by
    the cutoff is ``unavailable_at_cutoff``; one whose known version is an estimate is
    ``unconfirmed_at_cutoff``. Both are kept in the result so coverage is countable.
    """
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise UsageError("cutoff must be timezone-aware")
    groups: dict[EventKey, list[EarningsEventVersion]] = {}
    for v in versions:
        groups.setdefault((v.security_id, v.fiscal_quarter), []).append(v)
    out: list[EventResolution] = []
    for (security, quarter), group in sorted(groups.items()):
        chosen, reason = event_eligibility(group, cutoff)
        known = sum(1 for v in group if v.available_at <= cutoff)
        out.append(EventResolution(security, quarter, chosen, reason, known))
    return AsOfEvents(cutoff=cutoff, resolutions=tuple(out))


@dataclass(frozen=True)
class ManifestEntry:
    kind: str
    """``quotes`` or ``events``."""
    artifact_id: str
    file_sha256: str
    provider: str
    dataset: str
    entitlement: str


@dataclass(frozen=True)
class DataManifest:
    """The pinned inputs of one run. Identity is the SHA-256 of everything but the clock."""

    manifest_id: str
    entries: tuple[ManifestEntry, ...]
    revision_cutoff: datetime
    calendar_version: str
    normalization_version: str
    timezone: str
    pins: tuple[tuple[str, str], ...]
    """Extra pinned values (model, configuration, code version) as sorted name/value pairs."""
    created_at: datetime


@dataclass(frozen=True)
class ManifestDiff:
    added: tuple[ManifestEntry, ...]
    removed: tuple[ManifestEntry, ...]
    changed_settings: tuple[str, ...]
    """One line per pinned value that differs, e.g. ``revision_cutoff: A -> B``."""

    @property
    def identical(self) -> bool:
        return not (self.added or self.removed or self.changed_settings)


def _manifest_body(
    entries: Sequence[ManifestEntry],
    revision_cutoff: datetime,
    calendar_version: str,
    normalization_version: str,
    timezone: str,
    pins: Sequence[tuple[str, str]],
) -> dict[str, Any]:
    return {
        "entries": [
            {
                "kind": e.kind,
                "artifact_id": e.artifact_id,
                "file_sha256": e.file_sha256,
                "provider": e.provider,
                "dataset": e.dataset,
                "entitlement": e.entitlement,
            }
            for e in sorted(entries, key=lambda e: (e.kind, e.artifact_id))
        ],
        "revision_cutoff": revision_cutoff.astimezone(UTC).isoformat(),
        "calendar_version": calendar_version,
        "normalization_version": normalization_version,
        "timezone": timezone,
        "pins": [list(p) for p in sorted(pins)],
    }


def _manifest_id(body: Mapping[str, Any]) -> str:
    return content_hash(json.dumps(body, sort_keys=True, separators=(",", ":")))


@dataclass
class ManifestStore:
    """Immutable manifests in the artifacts directory, resolving through the two stores."""

    quotes: LocalArtifactStore
    events: EventStore
    root: Path | None = None
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.root is None:
            self.root = self.quotes.root

    def _path(self, manifest_id: str) -> Path:
        assert self.root is not None
        return self.root / f"manifest-{manifest_id}.json"

    def create(
        self,
        *,
        quote_artifacts: Sequence[str] = (),
        event_artifacts: Sequence[str] = (),
        revision_cutoff: datetime,
        pins: Mapping[str, str] | None = None,
        calendar_version: str = CALENDAR_VERSION,
        normalization_version: str = NORMALIZATION_VERSION,
        timezone: str = MANIFEST_TIMEZONE,
    ) -> DataManifest:
        """Pin artifacts by id with their recorded checksums. Same pins, same manifest id."""
        if revision_cutoff.tzinfo is None or revision_cutoff.utcoffset() is None:
            raise UsageError("revision_cutoff must be timezone-aware")
        if not quote_artifacts and not event_artifacts:
            raise UsageError(
                "a manifest needs at least one artifact",
                hint="import quotes or ingest a calendar first, then pin their ids",
            )
        entries: list[ManifestEntry] = []
        for artifact_id in sorted(set(quote_artifacts)):
            q = self.quotes.verify(artifact_id)
            entries.append(
                ManifestEntry(
                    "quotes", q.artifact_id, q.file_sha256, q.provider, q.dataset, q.entitlement
                )
            )
        for artifact_id in sorted(set(event_artifacts)):
            e = self.events.verify(artifact_id)
            entries.append(
                ManifestEntry(
                    "events", e.artifact_id, e.file_sha256, e.provider, e.dataset, e.entitlement
                )
            )
        pin_pairs = tuple(sorted((pins or {}).items()))
        body = _manifest_body(
            entries, revision_cutoff, calendar_version, normalization_version, timezone, pin_pairs
        )
        manifest_id = _manifest_id(body)
        existing = self.load(manifest_id)
        if existing is not None:
            return existing
        manifest = DataManifest(
            manifest_id=manifest_id,
            entries=tuple(sorted(entries, key=lambda e: (e.kind, e.artifact_id))),
            revision_cutoff=revision_cutoff.astimezone(UTC),
            calendar_version=calendar_version,
            normalization_version=normalization_version,
            timezone=timezone,
            pins=pin_pairs,
            created_at=self.clock(),
        )
        assert self.root is not None
        self.root.mkdir(parents=True, exist_ok=True)
        _write_readonly_json(
            self._path(manifest_id),
            {**body, "manifest_id": manifest_id, "created_at": manifest.created_at.isoformat()},
        )
        return manifest

    def load(self, manifest_id: str) -> DataManifest | None:
        path = self._path(manifest_id)
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = tuple(ManifestEntry(**e) for e in raw["entries"])
        cutoff = datetime.fromisoformat(raw["revision_cutoff"])
        pins = tuple((str(k), str(v)) for k, v in raw["pins"])
        body = _manifest_body(
            entries,
            cutoff,
            raw["calendar_version"],
            raw["normalization_version"],
            raw["timezone"],
            pins,
        )
        if _manifest_id(body) != manifest_id:
            raise ArtifactIntegrityError(
                manifest_id, "the manifest content no longer matches its id"
            )
        return DataManifest(
            manifest_id=manifest_id,
            entries=entries,
            revision_cutoff=cutoff,
            calendar_version=raw["calendar_version"],
            normalization_version=raw["normalization_version"],
            timezone=raw["timezone"],
            pins=pins,
            created_at=datetime.fromisoformat(raw["created_at"]),
        )

    def resolve(self, manifest_id: str) -> DataManifest:
        """Load a manifest and re-verify every artifact it names against its pinned checksum."""
        manifest = self.load(manifest_id)
        if manifest is None:
            raise UsageError(
                f"no manifest {manifest_id[:12]}",
                hint="a run's manifest id is printed with its result",
            )
        for entry in manifest.entries:
            store_record = (
                self.quotes.verify(entry.artifact_id)
                if entry.kind == "quotes"
                else self.events.verify(entry.artifact_id)
            )
            if store_record.file_sha256 != entry.file_sha256:
                raise ArtifactIntegrityError(
                    entry.artifact_id,
                    "the stored checksum differs from the one the manifest pinned",
                )
        return manifest

    def read_events(self, manifest_id: str) -> list[EarningsEventVersion]:
        """Versions from the pinned event artifacts, none available after the revision cutoff."""
        manifest = self.resolve(manifest_id)
        out: list[EarningsEventVersion] = []
        for entry in manifest.entries:
            if entry.kind == "events":
                out.extend(
                    v
                    for v in self.events.read_versions(entry.artifact_id)
                    if v.available_at <= manifest.revision_cutoff
                )
        return out

    def read_quotes(self, manifest_id: str) -> list[OptionQuote]:
        """Quotes from the pinned quote artifacts."""
        manifest = self.resolve(manifest_id)
        out: list[OptionQuote] = []
        for entry in manifest.entries:
            if entry.kind == "quotes":
                out.extend(self.quotes.read_quotes(entry.artifact_id))
        return out


def diff_manifests(before: DataManifest, after: DataManifest) -> ManifestDiff:
    """Explicit differences between two manifests: artifacts and pinned settings (OD7)."""
    old = {(e.kind, e.artifact_id): e for e in before.entries}
    new = {(e.kind, e.artifact_id): e for e in after.entries}
    settings: list[str] = []
    for name in ("revision_cutoff", "calendar_version", "normalization_version", "timezone"):
        a, b = getattr(before, name), getattr(after, name)
        if a != b:
            settings.append(
                f"{name}: {a.isoformat() if isinstance(a, datetime) else a} -> "
                f"{b.isoformat() if isinstance(b, datetime) else b}"
            )
    old_pins, new_pins = dict(before.pins), dict(after.pins)
    for key in sorted(old_pins.keys() | new_pins.keys()):
        if old_pins.get(key) != new_pins.get(key):
            settings.append(f"pin {key}: {old_pins.get(key)} -> {new_pins.get(key)}")
    return ManifestDiff(
        added=tuple(new[k] for k in sorted(new.keys() - old.keys())),
        removed=tuple(old[k] for k in sorted(old.keys() - new.keys())),
        changed_settings=tuple(settings),
    )

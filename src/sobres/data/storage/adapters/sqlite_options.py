"""SQLite repositories for the options research change (0018 C1).

Model versions and their owner actions, thresholds, recommendation revisions
behind an atomic current pointer, paper positions and job leases. Split from
``sqlite.py`` only for size; the rules of that module apply: no driver type
escapes, timestamps are UTC, ids are application-generated.

Every state change an owner makes (promote, rollback, threshold) writes its row
change and its ``model_event`` in one transaction, so the audit trail cannot
disagree with the state. Events carry a caller-supplied id, so replaying a
half-finished action is a no-op rather than a second logical event.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from sobres.core.errors import StorageConflictError, StorageError
from sobres.data.storage.adapters import schema
from sobres.data.storage.base import (
    MODEL_KINDS,
    JobRecord,
    LeaseRecord,
    ModelEventRecord,
    ModelVersionRecord,
    PaperPositionRecord,
    RecommendationRevisionRecord,
    ThresholdRecord,
)

if TYPE_CHECKING:
    from sobres.data.storage.adapters.sqlite import SqliteStorage

_SAVE_STATES = ("draft", "evaluated", "rejected")
_TRANSITION_STATUSES = ("invalidated", "expired")
_PUBLISH_STATUSES = ("candidate", "published", "revised")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


# ------------------------------------------------------------------- models


def _model(row: Any) -> ModelVersionRecord:
    return ModelVersionRecord(
        kind=row.kind,
        name=row.name,
        version=int(row.version),
        spec=dict(row.spec),
        state=row.state,
        evidence=dict(row.evidence),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _event(row: Any) -> ModelEventRecord:
    return ModelEventRecord(
        id=row.id,
        action=row.action,
        kind=row.kind,
        name=row.name,
        version=int(row.version),
        actor=row.actor,
        reason=row.reason,
        detail=dict(row.detail),
        created_at=row.created_at,
    )


def _require_kind(kind: str) -> None:
    if kind not in MODEL_KINDS:
        raise ValueError(f"model kind must be one of {list(MODEL_KINDS)}, got {kind!r}")


def _require_owner(actor: str, reason: str) -> None:
    if not actor.strip() or not reason.strip():
        raise ValueError("an owner action records both an actor and a reason")


class _Models:
    def __init__(self, storage: SqliteStorage) -> None:
        self._s = storage

    def save(self, record: ModelVersionRecord) -> ModelVersionRecord:
        _require_kind(record.kind)
        if record.state not in _SAVE_STATES:
            raise ValueError(
                f"a saved version starts as one of {list(_SAVE_STATES)}; "
                "promotion goes through promote()"
            )
        now = datetime.now(UTC)

        def write(conn: Connection) -> int:
            t = schema.model_version
            existing = conn.execute(
                sa.select(t).where(
                    t.c.kind == record.kind,
                    t.c.name == record.name,
                    t.c.version == record.version,
                )
            ).first()
            if existing is not None:
                if _canonical(existing.spec) != _canonical(record.spec):
                    raise StorageConflictError(
                        f"{record.kind} version {record.name} v{record.version} exists with a "
                        "different spec; versions are immutable, save a new version"
                    )
                return 0
            conn.execute(
                t.insert().values(
                    kind=record.kind,
                    name=record.name,
                    version=record.version,
                    spec=record.spec,
                    state=record.state,
                    evidence=record.evidence,
                    created_at=now,
                    updated_at=now,
                )
            )
            return 1

        self._s._run("model_save", write, entity="model_version")
        saved = self.get(record.kind, record.name, record.version)
        assert saved is not None
        return saved

    def get(self, kind: str, name: str, version: int) -> ModelVersionRecord | None:
        def read(conn: Connection) -> ModelVersionRecord | None:
            t = schema.model_version
            row = conn.execute(
                sa.select(t).where(t.c.kind == kind, t.c.name == name, t.c.version == version)
            ).first()
            return None if row is None else _model(row)

        return self._s._run("model_get", read, entity="model_version")

    def events(self, kind: str | None = None, name: str | None = None) -> list[ModelEventRecord]:
        def read(conn: Connection) -> list[ModelEventRecord]:
            ev = schema.model_event
            stmt = sa.select(ev).order_by(ev.c.created_at, ev.c.id)
            if kind is not None:
                stmt = stmt.where(ev.c.kind == kind)
            if name is not None:
                stmt = stmt.where(ev.c.name == name)
            return [_event(r) for r in conn.execute(stmt)]

        return self._s._run("model_events", read, entity="model_event")

    def list(self, kind: str | None = None) -> list[ModelVersionRecord]:
        def read(conn: Connection) -> list[ModelVersionRecord]:
            t = schema.model_version
            stmt = sa.select(t).order_by(t.c.kind, t.c.name, t.c.version)
            if kind is not None:
                stmt = stmt.where(t.c.kind == kind)
            return [_model(r) for r in conn.execute(stmt)]

        return self._s._run("model_list", read, entity="model_version")

    def current(self, kind: str, name: str) -> ModelVersionRecord | None:
        def read(conn: Connection) -> ModelVersionRecord | None:
            t = schema.model_version
            row = conn.execute(
                sa.select(t).where(t.c.kind == kind, t.c.name == name, t.c.state == "promoted")
            ).first()
            return None if row is None else _model(row)

        return self._s._run("model_current", read, entity="model_version")

    def set_state(
        self, kind: str, name: str, version: int, state: str, evidence: dict[str, Any] | None = None
    ) -> ModelVersionRecord:
        if state not in _SAVE_STATES:
            raise ValueError(
                f"set_state moves a version to one of {list(_SAVE_STATES)}; "
                "promoted and retired are reached through promote() and rollback()"
            )
        now = datetime.now(UTC)

        def write(conn: Connection) -> int:
            t = schema.model_version
            row = conn.execute(
                sa.select(t).where(t.c.kind == kind, t.c.name == name, t.c.version == version)
            ).first()
            if row is None:
                raise StorageError(f"{kind} version {name} v{version} does not exist")
            if row.state in ("promoted", "retired"):
                raise StorageError(
                    f"{kind} version {name} v{version} is {row.state}; "
                    "its state changes only through an owner action"
                )
            merged = {**dict(row.evidence), **(evidence or {})}
            conn.execute(
                t.update()
                .where(t.c.kind == kind, t.c.name == name, t.c.version == version)
                .values(state=state, evidence=merged, updated_at=now)
            )
            return 1

        self._s._run("model_set_state", write, entity="model_version")
        saved = self.get(kind, name, version)
        assert saved is not None
        return saved

    def promote(
        self,
        kind: str,
        name: str,
        version: int,
        *,
        actor: str,
        reason: str,
        event_id: str,
        evidence: dict[str, Any] | None = None,
    ) -> ModelEventRecord:
        return self._activate("promote", kind, name, version, actor, reason, event_id, evidence)

    def rollback(
        self,
        kind: str,
        name: str,
        version: int,
        *,
        actor: str,
        reason: str,
        event_id: str,
        evidence: dict[str, Any] | None = None,
    ) -> ModelEventRecord:
        return self._activate("rollback", kind, name, version, actor, reason, event_id, evidence)

    def _activate(
        self,
        action: str,
        kind: str,
        name: str,
        version: int,
        actor: str,
        reason: str,
        event_id: str,
        evidence: dict[str, Any] | None,
    ) -> ModelEventRecord:
        _require_kind(kind)
        _require_owner(actor, reason)
        now = datetime.now(UTC)

        def write(conn: Connection) -> int:
            ev = schema.model_event
            if conn.execute(sa.select(ev.c.id).where(ev.c.id == event_id)).first() is not None:
                return 0  # the same logical event, replayed
            t = schema.model_version
            row = conn.execute(
                sa.select(t).where(t.c.kind == kind, t.c.name == name, t.c.version == version)
            ).first()
            if row is None:
                raise StorageError(f"{kind} version {name} v{version} does not exist")
            merged = {**dict(row.evidence), **(evidence or {})}
            if action == "promote":
                if row.state != "evaluated":
                    raise StorageError(
                        f"only an evaluated version can be promoted; {name} v{version} is "
                        f"{row.state}"
                    )
            else:
                prior = conn.execute(
                    sa.select(ev.c.id).where(
                        ev.c.kind == kind,
                        ev.c.name == name,
                        ev.c.version == version,
                        ev.c.action.in_(("promote", "rollback")),
                    )
                ).first()
                if row.state != "retired" or prior is None:
                    raise StorageError(
                        f"rollback needs a previously promoted version; {name} v{version} is "
                        f"{row.state}"
                    )
            if merged.get("passed") is not True:
                raise StorageError(
                    f"{name} v{version} has no passing evaluation evidence (passed=true)"
                )
            previous = conn.execute(
                sa.select(t.c.version).where(
                    t.c.kind == kind, t.c.name == name, t.c.state == "promoted"
                )
            ).scalar()
            conn.execute(
                t.update()
                .where(t.c.kind == kind, t.c.name == name, t.c.state == "promoted")
                .values(state="retired", updated_at=now)
            )
            conn.execute(
                t.update()
                .where(t.c.kind == kind, t.c.name == name, t.c.version == version)
                .values(state="promoted", evidence=merged, updated_at=now)
            )
            conn.execute(
                ev.insert().values(
                    id=event_id,
                    action=action,
                    kind=kind,
                    name=name,
                    version=version,
                    actor=actor,
                    reason=reason,
                    detail={
                        "previous_version": None if previous is None else int(previous),
                        "evidence": merged,
                    },
                    created_at=now,
                )
            )
            return 1

        self._s._run(f"model_{action}", write, entity="model_version")
        found = self._event_by_id(event_id)
        assert found is not None
        return found

    def _event_by_id(self, event_id: str) -> ModelEventRecord | None:
        def read(conn: Connection) -> ModelEventRecord | None:
            ev = schema.model_event
            row = conn.execute(sa.select(ev).where(ev.c.id == event_id)).first()
            return None if row is None else _event(row)

        return self._s._run("model_event_get", read, entity="model_event")


# --------------------------------------------------------------- thresholds


def _threshold(row: Any) -> ThresholdRecord:
    return ThresholdRecord(
        score_version=int(row.score_version),
        threshold=float(row.threshold),
        actor=row.actor,
        reason=row.reason,
        updated_at=row.updated_at,
    )


class _Thresholds:
    def __init__(self, storage: SqliteStorage) -> None:
        self._s = storage

    def set(
        self, score_version: int, threshold: float, *, actor: str, reason: str, event_id: str
    ) -> ThresholdRecord:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError(f"threshold must be within [0, 1], got {threshold}")
        _require_owner(actor, reason)
        now = datetime.now(UTC)

        def write(conn: Connection) -> int:
            ev = schema.model_event
            if conn.execute(sa.select(ev.c.id).where(ev.c.id == event_id)).first() is not None:
                return 0
            m = schema.model_version
            model = conn.execute(
                sa.select(m.c.name).where(m.c.kind == "score", m.c.version == score_version)
            ).first()
            if model is None:
                raise StorageError(f"score version {score_version} does not exist")
            t = schema.score_threshold
            previous = conn.execute(
                sa.select(t.c.threshold).where(t.c.score_version == score_version)
            ).scalar()
            values = {"threshold": threshold, "actor": actor, "reason": reason, "updated_at": now}
            if previous is None:
                conn.execute(t.insert().values(score_version=score_version, **values))
            else:
                conn.execute(t.update().where(t.c.score_version == score_version).values(**values))
            conn.execute(
                ev.insert().values(
                    id=event_id,
                    action="threshold",
                    kind="score",
                    name=model.name,
                    version=score_version,
                    actor=actor,
                    reason=reason,
                    detail={
                        "threshold": threshold,
                        "previous": None if previous is None else float(previous),
                    },
                    created_at=now,
                )
            )
            return 1

        self._s._run("threshold_set", write, entity="score_threshold")
        saved = self.get(score_version)
        assert saved is not None
        return saved

    def get(self, score_version: int) -> ThresholdRecord | None:
        def read(conn: Connection) -> ThresholdRecord | None:
            t = schema.score_threshold
            row = conn.execute(sa.select(t).where(t.c.score_version == score_version)).first()
            return None if row is None else _threshold(row)

        return self._s._run("threshold_get", read, entity="score_threshold")

    def list(self) -> list[ThresholdRecord]:
        def read(conn: Connection) -> list[ThresholdRecord]:
            t = schema.score_threshold
            return [_threshold(r) for r in conn.execute(sa.select(t).order_by(t.c.score_version))]

        return self._s._run("threshold_list", read, entity="score_threshold")


# ---------------------------------------------------------- recommendations


def _revision(row: Any) -> RecommendationRevisionRecord:
    return RecommendationRevisionRecord(
        security_id=row.security_id,
        fiscal_quarter=row.fiscal_quarter,
        revision=int(row.revision),
        status=row.status,
        payload=dict(row.payload),
        artifact_id=row.artifact_id,
        checksum=row.checksum,
        reason=row.reason,
        expires_at=row.expires_at,
        created_at=row.created_at,
    )


def _current_join() -> Any:
    p, r = schema.recommendation_pointer, schema.recommendation_revision
    return r.join(
        p,
        sa.and_(
            r.c.security_id == p.c.security_id,
            r.c.fiscal_quarter == p.c.fiscal_quarter,
            r.c.revision == p.c.revision,
        ),
    )


def _current_row(conn: Connection, security_id: str, fiscal_quarter: str) -> Any:
    p, r = schema.recommendation_pointer, schema.recommendation_revision
    return conn.execute(
        sa.select(r)
        .select_from(_current_join())
        .where(p.c.security_id == security_id, p.c.fiscal_quarter == fiscal_quarter)
    ).first()


def _append_transition(
    conn: Connection, current: Any, status: str, reason: str, at: datetime
) -> None:
    """Add a status-only revision and move the pointer to it, in the caller's transaction."""
    r, p = schema.recommendation_revision, schema.recommendation_pointer
    revision = int(current.revision) + 1
    conn.execute(
        r.insert().values(
            security_id=current.security_id,
            fiscal_quarter=current.fiscal_quarter,
            revision=revision,
            status=status,
            payload=dict(current.payload),
            artifact_id=current.artifact_id,
            checksum=current.checksum,
            reason=reason,
            expires_at=current.expires_at,
            created_at=at,
        )
    )
    conn.execute(
        p.update()
        .where(
            p.c.security_id == current.security_id,
            p.c.fiscal_quarter == current.fiscal_quarter,
            p.c.revision == current.revision,
        )
        .values(revision=revision, updated_at=at)
    )


class _Recommendations:
    def __init__(self, storage: SqliteStorage) -> None:
        self._s = storage

    def publish(
        self,
        record: RecommendationRevisionRecord,
        *,
        verify: Callable[[RecommendationRevisionRecord], bool] | None = None,
    ) -> RecommendationRevisionRecord:
        if record.status not in _PUBLISH_STATUSES:
            raise ValueError(
                f"publish takes status in {list(_PUBLISH_STATUSES)}; "
                "invalidated and expired go through transition()"
            )
        if verify is not None and not verify(record):
            raise StorageError(
                f"artifact {record.artifact_id!r} failed verification; "
                "the previous revision stays current"
            )
        now = datetime.now(UTC)

        def write(conn: Connection) -> int:
            r, p = schema.recommendation_revision, schema.recommendation_pointer
            existing = conn.execute(
                sa.select(r.c.checksum).where(
                    r.c.security_id == record.security_id,
                    r.c.fiscal_quarter == record.fiscal_quarter,
                    r.c.revision == record.revision,
                )
            ).first()
            if existing is not None:
                if existing.checksum == record.checksum:
                    return 0  # a retry after a crash: already published
                raise StorageConflictError(
                    f"revision {record.revision} of {record.security_id} {record.fiscal_quarter} "
                    "exists with a different checksum"
                )
            pointer = conn.execute(
                sa.select(p.c.revision).where(
                    p.c.security_id == record.security_id,
                    p.c.fiscal_quarter == record.fiscal_quarter,
                )
            ).scalar()
            expected = 1 if pointer is None else int(pointer) + 1
            if record.revision != expected:
                raise StorageConflictError(
                    f"expected revision {expected} for {record.security_id} "
                    f"{record.fiscal_quarter}, got {record.revision}"
                )
            conn.execute(
                r.insert().values(
                    security_id=record.security_id,
                    fiscal_quarter=record.fiscal_quarter,
                    revision=record.revision,
                    status=record.status,
                    payload=record.payload,
                    artifact_id=record.artifact_id,
                    checksum=record.checksum,
                    reason=record.reason,
                    expires_at=record.expires_at,
                    created_at=record.created_at or now,
                )
            )
            if pointer is None:
                conn.execute(
                    p.insert().values(
                        security_id=record.security_id,
                        fiscal_quarter=record.fiscal_quarter,
                        revision=record.revision,
                        updated_at=now,
                    )
                )
            else:
                conn.execute(
                    p.update()
                    .where(
                        p.c.security_id == record.security_id,
                        p.c.fiscal_quarter == record.fiscal_quarter,
                    )
                    .values(revision=record.revision, updated_at=now)
                )
            return 1

        self._s._run("recommendation_publish", write, entity="recommendation")
        history = self.history(record.security_id, record.fiscal_quarter)
        return next(h for h in history if h.revision == record.revision)

    def transition(
        self,
        security_id: str,
        fiscal_quarter: str,
        status: str,
        *,
        reason: str,
        at: datetime | None = None,
    ) -> RecommendationRevisionRecord:
        if status not in _TRANSITION_STATUSES:
            raise ValueError(f"transition takes status in {list(_TRANSITION_STATUSES)}")
        when = at or datetime.now(UTC)

        def write(conn: Connection) -> int:
            current = _current_row(conn, security_id, fiscal_quarter)
            if current is None:
                raise StorageError(f"no recommendation for {security_id} {fiscal_quarter}")
            if current.status == status:
                return 0
            _append_transition(conn, current, status, reason, when)
            return 1

        self._s._run("recommendation_transition", write, entity="recommendation")
        found = self.current(security_id, fiscal_quarter)
        assert found is not None
        return found

    def expire_due(self, now: datetime) -> list[RecommendationRevisionRecord]:
        def write(conn: Connection) -> list[tuple[str, str]]:
            r = schema.recommendation_revision
            rows = conn.execute(
                sa.select(r)
                .select_from(_current_join())
                .where(
                    r.c.status.in_(("published", "revised")),
                    r.c.expires_at.is_not(None),
                    r.c.expires_at <= now,
                )
                .order_by(r.c.security_id, r.c.fiscal_quarter)
            ).all()
            for row in rows:
                _append_transition(conn, row, "expired", "expired", now)
            return [(row.security_id, row.fiscal_quarter) for row in rows]

        keys = self._s._run("recommendation_expire", write, entity="recommendation")
        out: list[RecommendationRevisionRecord] = []
        for security_id, quarter in keys:
            found = self.current(security_id, quarter)
            assert found is not None
            out.append(found)
        return out

    def current(self, security_id: str, fiscal_quarter: str) -> RecommendationRevisionRecord | None:
        def read(conn: Connection) -> RecommendationRevisionRecord | None:
            row = _current_row(conn, security_id, fiscal_quarter)
            return None if row is None else _revision(row)

        return self._s._run("recommendation_current", read, entity="recommendation")

    def list_current(
        self, *, actionable_at: datetime | None = None
    ) -> list[RecommendationRevisionRecord]:
        def read(conn: Connection) -> list[RecommendationRevisionRecord]:
            r = schema.recommendation_revision
            rows = conn.execute(
                sa.select(r)
                .select_from(_current_join())
                .order_by(r.c.security_id, r.c.fiscal_quarter)
            )
            return [_revision(row) for row in rows]

        records = self._s._run("recommendation_list", read, entity="recommendation")
        if actionable_at is None:
            return records
        return [rec for rec in records if rec.actionable_at(actionable_at)]

    def history(self, security_id: str, fiscal_quarter: str) -> list[RecommendationRevisionRecord]:
        def read(conn: Connection) -> list[RecommendationRevisionRecord]:
            r = schema.recommendation_revision
            rows = conn.execute(
                sa.select(r)
                .where(r.c.security_id == security_id, r.c.fiscal_quarter == fiscal_quarter)
                .order_by(r.c.revision)
            )
            return [_revision(row) for row in rows]

        return self._s._run("recommendation_history", read, entity="recommendation")

    def referenced_artifacts(self) -> set[str]:
        def read(conn: Connection) -> set[str]:
            r = schema.recommendation_revision
            return {str(row[0]) for row in conn.execute(sa.select(r.c.artifact_id).distinct())}

        return self._s._run("recommendation_artifacts", read, entity="recommendation")


# ----------------------------------------------------------- paper positions


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _position(row: Any) -> PaperPositionRecord:
    return PaperPositionRecord(
        id=row.id,
        security_id=row.security_id,
        fiscal_quarter=row.fiscal_quarter,
        contract_id=row.contract_id,
        contracts=int(row.contracts),
        entry_session=_as_date(row.entry_session),
        entry_price=float(row.entry_price),
        exit_deadline=_as_date(row.exit_deadline),
        commission=float(row.commission),
        exit_session=None if row.exit_session is None else _as_date(row.exit_session),
        exit_price=None if row.exit_price is None else float(row.exit_price),
        state=row.state,
        actor=row.actor,
        note=row.note,
        created_at=row.created_at,
        updated_at=row.updated_at,
        iv_at_purchase=None if row.iv_at_purchase is None else float(row.iv_at_purchase),
        target_iv=None if row.target_iv is None else float(row.target_iv),
        iv_note=row.iv_note,
        target_price=None if row.target_price is None else float(row.target_price),
        strategy=row.strategy,
    )


class _PaperPositions:
    def __init__(self, storage: SqliteStorage) -> None:
        self._s = storage

    def record(self, position: PaperPositionRecord) -> PaperPositionRecord:
        if position.contracts <= 0 or position.entry_price < 0 or position.commission < 0:
            raise ValueError("a paper position needs whole contracts and non-negative prices")
        if position.exit_deadline < position.entry_session:
            raise ValueError("the exit deadline cannot precede the entry session")
        now = datetime.now(UTC)

        def write(conn: Connection) -> int:
            conn.execute(
                schema.paper_position.insert().values(
                    id=position.id,
                    security_id=position.security_id,
                    fiscal_quarter=position.fiscal_quarter,
                    contract_id=position.contract_id,
                    contracts=position.contracts,
                    entry_session=position.entry_session,
                    entry_price=position.entry_price,
                    exit_deadline=position.exit_deadline,
                    commission=position.commission,
                    exit_session=None,
                    exit_price=None,
                    state="open",
                    actor=position.actor,
                    note=position.note,
                    created_at=now,
                    updated_at=now,
                    iv_at_purchase=position.iv_at_purchase,
                    target_iv=position.target_iv,
                    iv_note=position.iv_note,
                    target_price=position.target_price,
                    strategy=position.strategy,
                )
            )
            return 1

        self._s._run("paper_record", write, entity="paper_position")
        saved = self.get(position.id)
        assert saved is not None
        return saved

    def close(
        self,
        position_id: str,
        *,
        exit_session: date,
        exit_price: float,
        actor: str,
        note: str = "",
        commission: float | None = None,
    ) -> PaperPositionRecord:
        if exit_price < 0:
            raise ValueError("exit price cannot be negative")
        now = datetime.now(UTC)

        def write(conn: Connection) -> int:
            t = schema.paper_position
            row = conn.execute(sa.select(t).where(t.c.id == position_id)).first()
            if row is None:
                raise StorageError(f"paper position {position_id!r} does not exist")
            if row.state == "closed":
                raise StorageConflictError(f"paper position {position_id!r} is already closed")
            if exit_session < _as_date(row.entry_session):
                raise ValueError("the exit session cannot precede the entry session")
            conn.execute(
                t.update()
                .where(t.c.id == position_id)
                .values(
                    state="closed",
                    exit_session=exit_session,
                    exit_price=exit_price,
                    commission=float(row.commission) if commission is None else commission,
                    actor=actor or row.actor,
                    note=note or row.note,
                    updated_at=now,
                )
            )
            return 1

        self._s._run("paper_close", write, entity="paper_position")
        saved = self.get(position_id)
        assert saved is not None
        return saved

    def get(self, position_id: str) -> PaperPositionRecord | None:
        def read(conn: Connection) -> PaperPositionRecord | None:
            t = schema.paper_position
            row = conn.execute(sa.select(t).where(t.c.id == position_id)).first()
            return None if row is None else _position(row)

        return self._s._run("paper_get", read, entity="paper_position")

    def list(self, state: str | None = None) -> list[PaperPositionRecord]:
        def read(conn: Connection) -> list[PaperPositionRecord]:
            t = schema.paper_position
            stmt = sa.select(t).order_by(t.c.entry_session, t.c.id)
            if state is not None:
                stmt = stmt.where(t.c.state == state)
            return [_position(r) for r in conn.execute(stmt)]

        return self._s._run("paper_list", read, entity="paper_position")

    def committed_debit(self) -> float:
        return sum(p.committed for p in self.list(state="open"))

    def realized_pnl(self) -> float:
        return sum(p.realized_pnl or 0.0 for p in self.list(state="closed"))


# --------------------------------------------------------------- job leases


def _lease(row: Any) -> LeaseRecord:
    return LeaseRecord(
        job_id=row.job_id,
        owner=row.owner,
        acquired_at=row.acquired_at,
        expires_at=row.expires_at,
        heartbeat_at=row.heartbeat_at,
    )


class _JobLeases:
    def __init__(self, storage: SqliteStorage) -> None:
        self._s = storage

    def claim(
        self,
        owner: str,
        ttl_seconds: float,
        *,
        now: datetime | None = None,
        command: str | None = None,
    ) -> JobRecord | None:
        if ttl_seconds <= 0:
            raise ValueError("a lease needs a positive ttl")
        at = now or datetime.now(UTC)
        expires = at + timedelta(seconds=ttl_seconds)

        def write(conn: Connection) -> str | None:
            j, ls = schema.job, schema.job_lease
            queued = sa.select(j.c.id).where(j.c.state == "queued")
            if command is not None:
                queued = queued.where(j.c.command == command)
            row = conn.execute(queued.order_by(j.c.created_at, j.c.id).limit(1)).first()
            if row is not None:
                took = conn.execute(
                    j.update()
                    .where(j.c.id == row.id, j.c.state == "queued")
                    .values(state="running", updated_at=at)
                )
                if took.rowcount == 1:
                    conn.execute(sa.delete(ls).where(ls.c.job_id == row.id))
                    conn.execute(
                        ls.insert().values(
                            job_id=row.id,
                            owner=owner,
                            acquired_at=at,
                            expires_at=expires,
                            heartbeat_at=at,
                        )
                    )
                    return str(row.id)
            lapsed = (
                sa.select(ls.c.job_id, ls.c.owner, ls.c.expires_at)
                .select_from(ls.join(j, j.c.id == ls.c.job_id))
                .where(j.c.state == "running", ls.c.expires_at <= at)
            )
            if command is not None:
                lapsed = lapsed.where(j.c.command == command)
            stale = conn.execute(lapsed.order_by(ls.c.expires_at, ls.c.job_id).limit(1)).first()
            if stale is None:
                return None
            taken = conn.execute(
                ls.update()
                .where(
                    ls.c.job_id == stale.job_id,
                    ls.c.owner == stale.owner,
                    ls.c.expires_at == stale.expires_at,
                )
                .values(owner=owner, acquired_at=at, expires_at=expires, heartbeat_at=at)
            )
            return str(stale.job_id) if taken.rowcount == 1 else None

        job_id = self._s._run("job_claim", write, entity="job_lease")
        if job_id is None:
            return None
        return self._s.jobs.get(job_id)

    def heartbeat(
        self, job_id: str, owner: str, ttl_seconds: float, *, now: datetime | None = None
    ) -> bool:
        if ttl_seconds <= 0:
            raise ValueError("a lease needs a positive ttl")
        at = now or datetime.now(UTC)

        def write(conn: Connection) -> int:
            ls = schema.job_lease
            result = conn.execute(
                ls.update()
                .where(ls.c.job_id == job_id, ls.c.owner == owner)
                .values(expires_at=at + timedelta(seconds=ttl_seconds), heartbeat_at=at)
            )
            return int(result.rowcount)

        return self._s._run("job_heartbeat", write, entity="job_lease") > 0

    def release(self, job_id: str, owner: str) -> bool:
        def write(conn: Connection) -> int:
            ls = schema.job_lease
            return int(
                conn.execute(
                    sa.delete(ls).where(ls.c.job_id == job_id, ls.c.owner == owner)
                ).rowcount
            )

        return self._s._run("job_release", write, entity="job_lease") > 0

    def lease(self, job_id: str) -> LeaseRecord | None:
        def read(conn: Connection) -> LeaseRecord | None:
            ls = schema.job_lease
            row = conn.execute(sa.select(ls).where(ls.c.job_id == job_id)).first()
            return None if row is None else _lease(row)

        return self._s._run("job_lease_get", read, entity="job_lease")

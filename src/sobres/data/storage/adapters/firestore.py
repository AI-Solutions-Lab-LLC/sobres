"""Firestore storage adapter (0018 D1): the hosted profile's operational store.

``SOBRES_DB_URL=firestore://<project>/<database>`` opens it; the Terraform
module sets exactly that on the Cloud Run service and jobs, pointing at the
database it created. Every repository of the storage port is implemented
here over Firestore documents, and the shared conformance suite is what says
it behaves like the SQLite adapter.

Layout: one collection per table of the SQLite schema, one document per
row, the row's identity as the document id. Scalar fields the queries filter
or order on are stored as Firestore fields; free-form JSON (parameters,
results, plans) is stored as JSON text, the repository rule for every
backend. Dates and timestamps are ISO-8601 strings (timestamps in UTC), so
ordering is lexical and portable.

Unit of work: ``transaction()`` buffers writes and commits them as one atomic
batch; reads inside the unit see their own writes. Concurrency between
processes is Firestore's (last write wins per document); the hosted profile's
fencing rules (OH4) build on ``create``-only writes, which fail with
``StorageConflictError`` when the document exists.

Two document backends sit under the same adapter: the Google SDK
(``driver=google``, the default, imported lazily so the base install needs
no SDK) and an in-memory one (``driver=memory``) the conformance suite runs
against without a project or an emulator.
"""

from __future__ import annotations

import contextlib
import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol, TypeVar
from urllib.parse import parse_qs, quote, urlsplit

import pandas as pd

from sobres.core.errors import (
    ConfigurationError,
    StorageConflictError,
    StorageConstraintError,
    StorageError,
)
from sobres.data.storage.adapters.migrations import CURRENT_VERSION, MIGRATIONS
from sobres.data.storage.base import (
    TERMINAL_JOB_STATES,
    CacheStats,
    DateRange,
    FetchRecord,
    GoalRecord,
    JobRecord,
    Observation,
    ObservationQuery,
    OpenOptions,
    PortfolioRecord,
    RunRecord,
    SeriesKey,
    StorageInfo,
    TradeFill,
    TradeIntent,
    TradeOrder,
    WatchlistRecord,
    register_backend,
)
from sobres.observability import get_logger, span

BACKEND = "firestore"
T = TypeVar("T")
COLLECTIONS: tuple[str, ...] = (
    "observation",
    "fetch_log",
    "series_meta",
    "kv",
    "portfolio",
    "watchlist",
    "goal",
    "run",
    "job",
    "trade_intent",
    "trade_order",
    "trade_fill",
)
SCHEMA_COLLECTION = "schema_version"
IN_LIMIT = 30
"""Firestore accepts at most this many values in an ``in`` filter."""
BATCH_LIMIT = 500
"""Firestore commits at most this many writes in one batch."""
_TERMINAL_ORDER_STATES: frozenset[str] = frozenset({"filled", "cancelled", "rejected", "expired"})

Filter = tuple[str, str, Any]
"""(field, operator, value) with operators ==, in, >=, <=, >, <."""
Order = tuple[str, bool]
"""(field, descending)."""


@dataclass(frozen=True)
class Write:
    collection: str
    doc_id: str
    data: dict[str, Any] | None
    """None deletes the document."""
    create_only: bool = False
    """Fail with ``StorageConflictError`` when the document already exists."""


class Documents(Protocol):
    """The handful of document operations the adapter needs from a backend."""

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None: ...

    def query(
        self,
        collection: str,
        filters: Sequence[Filter] = (),
        order: Sequence[Order] = (),
        limit: int | None = None,
        fields: Sequence[str] | None = None,
    ) -> list[tuple[str, dict[str, Any]]]: ...

    def count(self, collection: str) -> int: ...

    def write(self, writes: Sequence[Write]) -> None:
        """Apply every write atomically, or none of them."""
        ...

    def size_bytes(self) -> int: ...

    def ping(self) -> bool: ...

    def close(self) -> None: ...


# --------------------------------------------------------------------------- #
# Shared matching and ordering (memory backend, and read-your-writes overlay)
# --------------------------------------------------------------------------- #


def _matches(data: dict[str, Any], filters: Sequence[Filter]) -> bool:
    for field_name, op, value in filters:
        actual = data.get(field_name)
        if op == "==":
            if actual != value:
                return False
        elif op == "in":
            if actual not in value:
                return False
        elif op == "not-in":
            if actual in value:
                return False
        elif actual is None:
            return False
        elif op == ">=":
            if not actual >= value:
                return False
        elif op == "<=":
            if not actual <= value:
                return False
        elif op == ">":
            if not actual > value:
                return False
        elif op == "<":
            if not actual < value:
                return False
        else:
            raise StorageError(f"unsupported filter operator {op!r}")
    return True


def _ordered(
    items: list[tuple[str, dict[str, Any]]], order: Sequence[Order]
) -> list[tuple[str, dict[str, Any]]]:
    out = list(items)
    # Least significant key first; each pass is a stable sort, and ``reverse=True`` keeps
    # that stability for equal keys (reversing the list afterwards would not: it flips the
    # order of ties decided by the earlier passes, which a coarse clock produces).
    for field_name, descending in reversed(list(order)):
        out.sort(
            key=lambda item: (item[1].get(field_name) is None, item[1].get(field_name)),
            reverse=descending,
        )
    return out


def _project(data: dict[str, Any], fields: Sequence[str] | None) -> dict[str, Any]:
    if fields is None:
        return dict(data)
    return {k: data[k] for k in fields if k in data}


class MemoryDocuments:
    """A process-local document store with the same contract; the conformance driver."""

    def __init__(self) -> None:
        self._data: dict[str, dict[str, dict[str, Any]]] = {}
        self._lock = threading.RLock()

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            doc = self._data.get(collection, {}).get(doc_id)
            return None if doc is None else json.loads(json.dumps(doc))

    def query(
        self,
        collection: str,
        filters: Sequence[Filter] = (),
        order: Sequence[Order] = (),
        limit: int | None = None,
        fields: Sequence[str] | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        with self._lock:
            rows = [
                (doc_id, json.loads(json.dumps(data)))
                for doc_id, data in self._data.get(collection, {}).items()
                if _matches(data, filters)
            ]
        rows = _ordered(rows, order)
        if limit is not None:
            rows = rows[:limit]
        return [(doc_id, _project(data, fields)) for doc_id, data in rows]

    def count(self, collection: str) -> int:
        with self._lock:
            return len(self._data.get(collection, {}))

    def write(self, writes: Sequence[Write]) -> None:
        with self._lock:
            for w in writes:
                if w.create_only and w.doc_id in self._data.get(w.collection, {}):
                    raise StorageConflictError(
                        f"{w.collection} {w.doc_id!r} already exists", hint="use --force to replace"
                    )
            for w in writes:
                bucket = self._data.setdefault(w.collection, {})
                if w.data is None:
                    bucket.pop(w.doc_id, None)
                else:
                    bucket[w.doc_id] = json.loads(json.dumps(w.data))

    def size_bytes(self) -> int:
        with self._lock:
            return len(json.dumps(self._data).encode("utf-8"))

    def ping(self) -> bool:
        return True

    def close(self) -> None:
        return None


class GoogleDocuments:
    """The Google SDK backend; imported here and nowhere else."""

    def __init__(self, project: str, database: str) -> None:
        try:
            from google.cloud import firestore
            from google.cloud.firestore_v1.base_query import FieldFilter
        except ImportError as exc:
            raise ConfigurationError(
                "the Firestore backend needs the Google Cloud SDK, which is not installed",
                hint='run: pip install "sobres[cloud]"',
            ) from exc
        self._firestore: Any = firestore
        self._field_filter: Any = FieldFilter
        self._client: Any = firestore.Client(project=project, database=database)

    def _translate(self, exc: Exception) -> StorageError:
        name = type(exc).__name__
        if name == "AlreadyExists":
            return StorageConflictError(str(exc), hint="use --force to replace")
        if name in {"FailedPrecondition", "InvalidArgument"}:
            return StorageConstraintError(str(exc))
        return StorageError(f"Firestore: {exc}")

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        try:
            snapshot = self._client.collection(collection).document(doc_id).get()
        except Exception as exc:
            raise self._translate(exc) from exc
        data = snapshot.to_dict() if snapshot.exists else None
        return None if data is None else dict(data)

    def query(
        self,
        collection: str,
        filters: Sequence[Filter] = (),
        order: Sequence[Order] = (),
        limit: int | None = None,
        fields: Sequence[str] | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        query: Any = self._client.collection(collection)
        for field_name, op, value in filters:
            query = query.where(filter=self._field_filter(field_name, op, value))
        for field_name, descending in order:
            direction = (
                self._firestore.Query.DESCENDING if descending else self._firestore.Query.ASCENDING
            )
            query = query.order_by(field_name, direction=direction)
        if limit is not None:
            query = query.limit(limit)
        if fields is not None:
            query = query.select(list(fields))
        try:
            return [(doc.id, dict(doc.to_dict() or {})) for doc in query.stream()]
        except Exception as exc:
            raise self._translate(exc) from exc

    def count(self, collection: str) -> int:
        try:
            result = self._client.collection(collection).count().get()
        except Exception as exc:
            raise self._translate(exc) from exc
        try:
            return int(result[0][0].value)
        except (IndexError, AttributeError, TypeError):
            return 0

    def write(self, writes: Sequence[Write]) -> None:
        for start in range(0, len(writes), BATCH_LIMIT):
            batch = self._client.batch()
            for w in writes[start : start + BATCH_LIMIT]:
                ref = self._client.collection(w.collection).document(w.doc_id)
                if w.data is None:
                    batch.delete(ref)
                elif w.create_only:
                    batch.create(ref, w.data)
                else:
                    batch.set(ref, w.data)
            try:
                batch.commit()
            except Exception as exc:
                raise self._translate(exc) from exc

    def size_bytes(self) -> int:
        return 0  # Firestore does not report storage size per database through the SDK

    def ping(self) -> bool:
        try:
            self._client.collection(SCHEMA_COLLECTION).limit(1).get()
        except Exception:
            return False
        return True

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._client.close()


# --------------------------------------------------------------------------- #
# Value encoding
# --------------------------------------------------------------------------- #


def _doc_id(*parts: Any) -> str:
    """Document ids may not contain ``/``; every part is percent-encoded and joined."""
    return "|".join(quote(str(p), safe="") for p in parts)


def _ts(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _dt(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    parsed = datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _day(value: date) -> str:
    return value.isoformat()


def _as_date(value: Any) -> date:
    return date.fromisoformat(str(value)[:10])


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _loads(text: Any) -> Any:
    return None if text is None else json.loads(str(text))


def _require(data: dict[str, Any], *fields: str) -> None:
    for field_name in fields:
        if data.get(field_name) in (None, ""):
            raise StorageConstraintError(f"NOT NULL constraint failed: {field_name}")


# --------------------------------------------------------------------------- #
# The storage
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class FirestoreTarget:
    project: str
    database: str
    driver: str


def parse_url(url: str) -> FirestoreTarget:
    parts = urlsplit(url)
    project = parts.netloc
    database = parts.path.strip("/")
    driver = parse_qs(parts.query).get("driver", ["google"])[0]
    if not project or not database:
        raise ConfigurationError(
            f"Firestore URL {url!r} must name the project and the database",
            hint="use firestore://<project>/<database>",
        )
    if driver not in ("google", "memory"):
        raise ConfigurationError(
            f"unknown Firestore driver {driver!r}", hint="use driver=google or driver=memory"
        )
    return FirestoreTarget(project, database, driver)


class FirestoreStorage:
    """One opened Firestore database (or its in-memory stand-in)."""

    backend = BACKEND

    def __init__(self, url: str, options: OpenOptions, documents: Documents | None = None) -> None:
        self.url = url
        self.target = parse_url(url)
        self._options = options
        self._log = get_logger("sobres.storage.firestore")
        self._tx_lock = threading.RLock()
        self._tx: list[Write] | None = None
        if documents is not None:
            self._docs: Documents = documents
        elif self.target.driver == "memory":
            self._docs = MemoryDocuments()
        else:
            self._docs = GoogleDocuments(self.target.project, self.target.database)
        self.observations = _Observations(self)
        self.kv = _KeyValue(self)
        self.portfolios = _Portfolios(self)
        self.watchlists = _Watchlists(self)
        self.goals = _Goals(self)
        self.runs = _Runs(self)
        self.jobs = _Jobs(self)
        self.trades = _Trades(self)
        if options.check_integrity and not self.integrity_check():
            raise ConfigurationError(
                f"Firestore database {self.location} is not reachable",
                hint="check gcloud auth application-default login and the project id",
            )
        if options.migrate:
            self.migrate()

    # ----------------------------------------------------------------- basics
    @property
    def location(self) -> str:
        return f"firestore://{self.target.project}/{self.target.database}"

    def close(self) -> None:
        self._docs.close()

    @contextlib.contextmanager
    def transaction(self) -> Iterator[None]:
        with self._tx_lock:
            if self._tx is not None:  # nested: join the outer unit of work
                yield
                return
            self._tx = []
            try:
                yield
            except BaseException:
                self._tx = None
                raise
            buffered, self._tx = self._tx, None
        if buffered:
            self._run("commit", lambda: self._docs.write(buffered), rows=len(buffered))

    # --------------------------------------------------------- document ops
    def _run(self, op: str, fn: Callable[[], T], **attrs: Any) -> T:
        started = time.perf_counter()
        with span(f"storage.{op}", {"db.system": BACKEND, **attrs}) as sp:
            result = fn()
            elapsed_ms = (time.perf_counter() - started) * 1000
            rows = result if isinstance(result, int) else None
            sp.set_attribute("db.rows", rows if rows is not None else -1)
            sp.set_attribute("elapsed_ms", round(elapsed_ms, 3))
            fields: dict[str, Any] = {"rows": rows, **attrs, "op": op}
            if elapsed_ms > self._options.slow_query_ms:
                self._log.warning("storage.slow", elapsed_ms=round(elapsed_ms, 1), **fields)
            else:
                self._log.debug("storage.op", elapsed_ms=round(elapsed_ms, 3), **fields)
        return result

    def _pending(self, collection: str, doc_id: str) -> tuple[bool, dict[str, Any] | None]:
        """(buffered?, data) for a document written earlier in the open unit of work."""
        if self._tx is None:
            return False, None
        for w in reversed(self._tx):
            if w.collection == collection and w.doc_id == doc_id:
                return True, w.data
        return False, None

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        buffered, data = self._pending(collection, doc_id)
        if buffered:
            return None if data is None else dict(data)
        return self._run(f"{collection}_get", lambda: self._docs.get(collection, doc_id))

    def query(
        self,
        collection: str,
        filters: Sequence[Filter] = (),
        order: Sequence[Order] = (),
        limit: int | None = None,
        fields: Sequence[str] | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        rows = self._run(
            f"{collection}_query",
            lambda: self._docs.query(collection, filters, order, limit, fields),
            filters=len(filters),
        )
        if self._tx is None or not any(w.collection == collection for w in self._tx):
            return rows
        # Read your own writes: overlay the unit of work's buffered changes.
        merged = dict(rows)
        for w in self._tx:
            if w.collection != collection:
                continue
            if w.data is None:
                merged.pop(w.doc_id, None)
            elif _matches(w.data, filters):
                merged[w.doc_id] = _project(w.data, fields)
            else:
                merged.pop(w.doc_id, None)
        out = _ordered(list(merged.items()), order)
        return out[:limit] if limit is not None else out

    def write(self, writes: Sequence[Write]) -> int:
        """Buffer inside a unit of work, otherwise apply atomically now."""
        if not writes:
            return 0
        for w in writes:
            if w.create_only:
                buffered, data = self._pending(w.collection, w.doc_id)
                exists = data is not None if buffered else self._docs.get(w.collection, w.doc_id)
                if exists:
                    raise StorageConflictError(
                        f"{w.collection} {w.doc_id!r} already exists", hint="use --force to replace"
                    )
        if self._tx is not None:
            self._tx.extend(writes)
            return len(writes)
        self._run("write", lambda: self._docs.write(writes), rows=len(writes))
        return len(writes)

    def create_document(self, collection: str, doc_id: str, data: dict[str, Any]) -> None:
        """Insert-only write; a conformance hook and the fencing primitive (OH4)."""
        self.write([Write(collection, doc_id, data, create_only=True)])

    def count(self, collection: str) -> int:
        return self._run(f"{collection}_count", lambda: self._docs.count(collection))

    # ------------------------------------------------------------- migrations
    def schema_version(self) -> int:
        rows = self.query(SCHEMA_COLLECTION)
        return max((int(data.get("version", 0)) for _, data in rows), default=0)

    def code_schema_version(self) -> int:
        return CURRENT_VERSION

    def pending_migrations(self) -> list[str]:
        current = self.schema_version()
        if current > CURRENT_VERSION:
            raise ConfigurationError(
                f"database {self.location} is at schema version {current}, newer than this "
                f"sobres knows ({CURRENT_VERSION})",
                hint="run: sobres upgrade",
            )
        return [m.name for m in MIGRATIONS if m.version > current]

    def migrate(self) -> list[str]:
        current = self.schema_version()
        if current > CURRENT_VERSION:
            self.pending_migrations()  # raises the exit-3 error
        pending = [m for m in MIGRATIONS if m.version > current]
        if not pending:
            return []
        # Firestore has no schema to alter: a migration is the version record that says the
        # collections of that step are in use, so a newer database refuses an older tool.
        writes = [
            Write(
                SCHEMA_COLLECTION,
                str(m.version),
                {"version": m.version, "name": m.name, "applied_at": _ts(datetime.now(UTC))},
            )
            for m in pending
        ]
        self.write(writes)
        for m in pending:
            self._log.info("storage.migrated", version=m.version, name=m.name)
            if self._options.on_migration is not None:
                self._options.on_migration(m.name)
        return [m.name for m in pending]

    # -------------------------------------------------------------- admin
    def integrity_check(self) -> bool:
        return self._docs.ping()

    def size_bytes(self) -> int:
        return self._docs.size_bytes()

    def info(self) -> StorageInfo:
        counts = {name: self.count(name) for name in (*COLLECTIONS, SCHEMA_COLLECTION)}
        return StorageInfo(
            backend=BACKEND,
            location=self.location,
            schema_version=self.schema_version(),
            size_bytes=self.size_bytes(),
            table_rows=counts,
        )

    def export_to(self, destination: Path) -> None:
        """A logical backup: every collection as JSON, restorable into a fresh namespace."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        snapshot = {
            "backend": BACKEND,
            "location": self.location,
            "exported_at": _ts(datetime.now(UTC)),
            "collections": {
                name: dict(self.query(name)) for name in (SCHEMA_COLLECTION, *COLLECTIONS)
            },
        }
        destination.write_text(json.dumps(snapshot, indent=1, sort_keys=True), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Repositories
# --------------------------------------------------------------------------- #


class _Observations:
    def __init__(self, storage: FirestoreStorage) -> None:
        self._s = storage

    def upsert_observations(self, rows: Sequence[Observation]) -> int:
        if not rows:
            return 0
        writes = [
            Write(
                "observation",
                _doc_id(r.provider, r.dataset, r.symbol, _day(r.date)),
                {
                    "provider": r.provider,
                    "dataset": r.dataset,
                    "symbol": r.symbol,
                    "date": _day(r.date),
                    "value": None if r.value is None or pd.isna(r.value) else float(r.value),
                },
            )
            for r in rows
        ]
        return self._s.write(writes)

    def read_observations(self, query: ObservationQuery) -> pd.DataFrame:
        symbols = list(query.symbols)
        records: list[tuple[str, str, float | None]] = []
        for start in range(0, len(symbols), IN_LIMIT):
            chunk = symbols[start : start + IN_LIMIT]
            rows = self._s.query(
                "observation",
                [
                    ("provider", "==", query.provider),
                    ("dataset", "==", query.dataset),
                    ("symbol", "in", chunk),
                    ("date", ">=", _day(query.start)),
                    ("date", "<=", _day(query.end)),
                ],
                [("date", False)],
            )
            records.extend((d["symbol"], d["date"], d.get("value")) for _, d in rows)
        if not records:
            out = pd.DataFrame(columns=symbols, dtype="float64")
            out.index = pd.DatetimeIndex([], name="date")
            return out
        frame = pd.DataFrame(records, columns=["symbol", "date", "value"])
        frame["date"] = pd.to_datetime(frame["date"])
        wide = frame.pivot(index="date", columns="symbol", values="value")
        wide = wide.reindex(columns=symbols).astype("float64").sort_index()
        wide.index.name = "date"
        wide.columns.name = None
        return wide

    def record_fetch(self, record: FetchRecord) -> None:
        self._s.write(
            [
                Write(
                    "fetch_log",
                    uuid.uuid4().hex,
                    {
                        "provider": record.key.provider,
                        "dataset": record.key.dataset,
                        "symbol": record.key.symbol,
                        "range_start": _day(record.range.start),
                        "range_end": _day(record.range.end),
                        "fetched_at": _ts(record.fetched_at),
                        "ttl_seconds": int(record.ttl_seconds),
                    },
                )
            ]
        )

    def fetched_ranges(self, key: SeriesKey) -> list[FetchRecord]:
        rows = self._s.query(
            "fetch_log",
            [
                ("provider", "==", key.provider),
                ("dataset", "==", key.dataset),
                ("symbol", "==", key.symbol),
            ],
            [("fetched_at", False)],
        )
        out = []
        for _, d in rows:
            fetched = _dt(d["fetched_at"])
            assert fetched is not None
            out.append(
                FetchRecord(
                    key=key,
                    range=DateRange(_as_date(d["range_start"]), _as_date(d["range_end"])),
                    fetched_at=fetched,
                    ttl_seconds=int(d["ttl_seconds"]),
                )
            )
        return out

    def put_series_meta(self, key: SeriesKey, meta: dict[str, Any]) -> None:
        self._s.write(
            [
                Write(
                    "series_meta",
                    _doc_id(key.provider, key.dataset, key.symbol),
                    {
                        "provider": key.provider,
                        "dataset": key.dataset,
                        "symbol": key.symbol,
                        "meta_json": _dumps(meta),
                        "updated_at": _ts(datetime.now(UTC)),
                    },
                )
            ]
        )

    def get_series_meta(self, key: SeriesKey) -> dict[str, Any] | None:
        doc = self._s.get("series_meta", _doc_id(key.provider, key.dataset, key.symbol))
        return None if doc is None else dict(_loads(doc["meta_json"]))

    def clear_observations(self, provider: str | None = None) -> int:
        writes: list[Write] = []
        filters: list[Filter] = [] if provider is None else [("provider", "==", provider)]
        for collection in ("observation", "fetch_log", "series_meta"):
            for doc_id, _ in self._s.query(collection, filters, fields=["provider"]):
                writes.append(Write(collection, doc_id, None))
        return self._s.write(writes)

    def cache_stats(self) -> CacheStats:
        rows = self._s.query("observation", fields=["provider", "dataset", "symbol"])
        series = {(d.get("provider"), d.get("dataset"), d.get("symbol")) for _, d in rows}
        oldest = self._s.query("fetch_log", order=[("fetched_at", False)], limit=1)
        return CacheStats(
            entries=len(rows),
            series=len(series),
            oldest_fetch=_dt(oldest[0][1]["fetched_at"]) if oldest else None,
            size_bytes=self._s.size_bytes(),
        )


class _KeyValue:
    def __init__(self, storage: FirestoreStorage) -> None:
        self._s = storage

    def get(self, key: str) -> Any | None:
        doc = self._s.get("kv", _doc_id(key))
        return None if doc is None else _loads(doc["value_json"])

    def set(self, key: str, value: Any) -> None:
        data = {"key": key, "value_json": _dumps(value), "updated_at": _ts(datetime.now(UTC))}
        _require(data, "key")
        self._s.write([Write("kv", _doc_id(key), data)])

    def delete(self, key: str) -> bool:
        if self._s.get("kv", _doc_id(key)) is None:
            return False
        self._s.write([Write("kv", _doc_id(key), None)])
        return True

    def items(self) -> dict[str, Any]:
        rows = self._s.query("kv", order=[("key", False)])
        return {d["key"]: _loads(d["value_json"]) for _, d in rows}


class _Portfolios:
    def __init__(self, storage: FirestoreStorage) -> None:
        self._s = storage

    def save(self, portfolio: PortfolioRecord, *, force: bool = False) -> PortfolioRecord:
        now = _ts(datetime.now(UTC))
        existing = self._s.get("portfolio", _doc_id(portfolio.name))
        if existing is not None and not force:
            raise StorageConflictError(
                f"UNIQUE constraint: portfolio {portfolio.name!r}", hint="use --force to replace"
            )
        data = {
            "name": portfolio.name,
            "tickers": list(portfolio.tickers),
            "weights": None if portfolio.weights is None else list(portfolio.weights),
            "created_at": existing["created_at"] if existing else now,
            "updated_at": now,
        }
        _require(data, "name")
        self._s.write([Write("portfolio", _doc_id(portfolio.name), data)])
        saved = self.get(portfolio.name)
        assert saved is not None
        return saved

    def get(self, name: str) -> PortfolioRecord | None:
        doc = self._s.get("portfolio", _doc_id(name))
        return None if doc is None else _portfolio(doc)

    def list(self) -> list[PortfolioRecord]:
        return [_portfolio(d) for _, d in self._s.query("portfolio", order=[("name", False)])]

    def delete(self, name: str) -> bool:
        if self._s.get("portfolio", _doc_id(name)) is None:
            return False
        self._s.write([Write("portfolio", _doc_id(name), None)])
        return True


def _portfolio(d: dict[str, Any]) -> PortfolioRecord:
    return PortfolioRecord(
        name=d["name"],
        tickers=tuple(d["tickers"]),
        weights=None if d.get("weights") is None else tuple(float(w) for w in d["weights"]),
        created_at=_dt(d.get("created_at")),
        updated_at=_dt(d.get("updated_at")),
    )


class _Watchlists:
    def __init__(self, storage: FirestoreStorage) -> None:
        self._s = storage

    def add(self, name: str, symbols: Sequence[str]) -> WatchlistRecord:
        doc = self._s.get("watchlist", _doc_id(name))
        current: list[str] = [] if doc is None else list(doc["symbols"])
        for symbol in symbols:
            upper = symbol.upper()
            if upper not in current:
                current.append(upper)
        self._s.write(
            [
                Write(
                    "watchlist",
                    _doc_id(name),
                    {"name": name, "symbols": current, "updated_at": _ts(datetime.now(UTC))},
                )
            ]
        )
        record = self.get(name)
        assert record is not None
        return record

    def remove(self, name: str, symbols: Sequence[str]) -> WatchlistRecord | None:
        doc = self._s.get("watchlist", _doc_id(name))
        if doc is None:
            return None
        drop = {s.upper() for s in symbols}
        kept = [s for s in doc["symbols"] if s not in drop]
        self._s.write(
            [
                Write(
                    "watchlist",
                    _doc_id(name),
                    {"name": name, "symbols": kept, "updated_at": _ts(datetime.now(UTC))},
                )
            ]
        )
        return self.get(name)

    def get(self, name: str) -> WatchlistRecord | None:
        doc = self._s.get("watchlist", _doc_id(name))
        return None if doc is None else _watchlist(doc)

    def list(self) -> list[WatchlistRecord]:
        return [_watchlist(d) for _, d in self._s.query("watchlist", order=[("name", False)])]

    def delete(self, name: str) -> bool:
        if self._s.get("watchlist", _doc_id(name)) is None:
            return False
        self._s.write([Write("watchlist", _doc_id(name), None)])
        return True


def _watchlist(d: dict[str, Any]) -> WatchlistRecord:
    return WatchlistRecord(d["name"], tuple(d["symbols"]), _dt(d.get("updated_at")))


class _Goals:
    def __init__(self, storage: FirestoreStorage) -> None:
        self._s = storage

    def save(self, goal: GoalRecord, *, force: bool = False) -> GoalRecord:
        now = _ts(datetime.now(UTC))
        existing = self._s.get("goal", _doc_id(goal.name))
        if existing is not None and not force:
            raise StorageConflictError(
                f"UNIQUE constraint: goal {goal.name!r}", hint="use --force to replace"
            )
        data = {
            "name": goal.name,
            "kind": goal.kind,
            "params_json": _dumps(goal.params),
            "created_at": existing["created_at"] if existing else now,
            "updated_at": now,
        }
        _require(data, "name", "kind")
        self._s.write([Write("goal", _doc_id(goal.name), data)])
        saved = self.get(goal.name)
        assert saved is not None
        return saved

    def get(self, name: str) -> GoalRecord | None:
        doc = self._s.get("goal", _doc_id(name))
        return None if doc is None else _goal(doc)

    def list(self) -> list[GoalRecord]:
        return [_goal(d) for _, d in self._s.query("goal", order=[("name", False)])]

    def delete(self, name: str) -> bool:
        if self._s.get("goal", _doc_id(name)) is None:
            return False
        self._s.write([Write("goal", _doc_id(name), None)])
        return True


def _goal(d: dict[str, Any]) -> GoalRecord:
    return GoalRecord(
        name=d["name"],
        kind=d["kind"],
        params=dict(_loads(d["params_json"])),
        created_at=_dt(d.get("created_at")),
        updated_at=_dt(d.get("updated_at")),
    )


class _Runs:
    def __init__(self, storage: FirestoreStorage) -> None:
        self._s = storage

    def record(self, run: RunRecord) -> RunRecord:
        data = {
            "id": run.id,
            "command": run.command,
            "summary": run.summary,
            "params_json": _dumps(run.params),
            "result_json": _dumps(run.result),
            "estimators_json": _dumps(run.estimators),
            "window_json": _dumps(run.window),
            "created_at": _ts(run.created_at or datetime.now(UTC)),
        }
        _require(data, "id", "command")
        self._s.write([Write("run", _doc_id(run.id), data, create_only=True)])
        saved = self.get(run.id)
        assert saved is not None
        return saved

    def get(self, run_id: str) -> RunRecord | None:
        doc = self._s.get("run", _doc_id(run_id))
        return None if doc is None else _run_record(doc)

    def list(self, limit: int = 20, command: str | None = None) -> list[RunRecord]:
        filters: list[Filter] = [] if command is None else [("command", "==", command)]
        rows = self._s.query("run", filters, [("created_at", True), ("id", True)], limit=limit)
        return [_run_record(d) for _, d in rows]

    def delete(self, run_id: str) -> bool:
        if self._s.get("run", _doc_id(run_id)) is None:
            return False
        self._s.write([Write("run", _doc_id(run_id), None)])
        return True


def _run_record(d: dict[str, Any]) -> RunRecord:
    return RunRecord(
        id=d["id"],
        command=d["command"],
        params=dict(_loads(d["params_json"])),
        result=dict(_loads(d["result_json"])),
        summary=d["summary"],
        estimators=dict(_loads(d["estimators_json"])),
        window=dict(_loads(d["window_json"])),
        created_at=_dt(d.get("created_at")),
    )


class _Jobs:
    def __init__(self, storage: FirestoreStorage) -> None:
        self._s = storage

    def create(self, job: JobRecord) -> JobRecord:
        now = datetime.now(UTC)
        data = {
            "id": job.id,
            "command": job.command,
            "params_json": _dumps(job.params),
            "state": job.state,
            "progress": float(job.progress),
            "result_json": None if job.result is None else _dumps(job.result),
            "error_json": None if job.error is None else _dumps(job.error),
            "run_id": job.run_id,
            "trace_context_json": None if job.trace_context is None else _dumps(job.trace_context),
            "created_at": _ts(job.created_at or now),
            "updated_at": _ts(now),
            "finished_at": _ts(job.finished_at),
        }
        _require(data, "id", "command", "state")
        self._s.write([Write("job", _doc_id(job.id), data, create_only=True)])
        saved = self.get(job.id)
        assert saved is not None
        return saved

    def update(self, job_id: str, **changes: Any) -> JobRecord:
        allowed = {"state", "progress", "result", "error", "run_id", "trace_context", "finished_at"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"cannot update job fields {sorted(unknown)}")
        now = datetime.now(UTC)
        if changes.get("state") in TERMINAL_JOB_STATES and "finished_at" not in changes:
            changes["finished_at"] = now
        doc = self._s.get("job", _doc_id(job_id))
        if doc is None:
            raise StorageError(f"job {job_id!r} does not exist")
        for key, value in changes.items():
            if key in ("result", "error", "trace_context"):
                doc[f"{key}_json"] = None if value is None else _dumps(value)
            elif key == "finished_at":
                doc[key] = _ts(value)
            elif key == "progress":
                doc[key] = float(value)
            else:
                doc[key] = value
        doc["updated_at"] = _ts(now)
        self._s.write([Write("job", _doc_id(job_id), doc)])
        saved = self.get(job_id)
        assert saved is not None
        return saved

    def get(self, job_id: str) -> JobRecord | None:
        doc = self._s.get("job", _doc_id(job_id))
        return None if doc is None else _job(doc)

    def list(self, limit: int = 20, state: str | None = None) -> list[JobRecord]:
        filters: list[Filter] = [] if state is None else [("state", "==", state)]
        rows = self._s.query("job", filters, [("created_at", True), ("id", True)], limit=limit)
        return [_job(d) for _, d in rows]

    def next_queued(self) -> JobRecord | None:
        rows = self._s.query(
            "job", [("state", "==", "queued")], [("created_at", False), ("id", False)], limit=1
        )
        return _job(rows[0][1]) if rows else None


def _job(d: dict[str, Any]) -> JobRecord:
    return JobRecord(
        id=d["id"],
        command=d["command"],
        params=dict(_loads(d["params_json"])),
        state=d["state"],
        progress=float(d.get("progress", 0.0)),
        result=None if d.get("result_json") is None else dict(_loads(d["result_json"])),
        error=None if d.get("error_json") is None else dict(_loads(d["error_json"])),
        run_id=d.get("run_id"),
        trace_context=(
            None if d.get("trace_context_json") is None else dict(_loads(d["trace_context_json"]))
        ),
        created_at=_dt(d.get("created_at")),
        updated_at=_dt(d.get("updated_at")),
        finished_at=_dt(d.get("finished_at")),
    )


class _Trades:
    def __init__(self, storage: FirestoreStorage) -> None:
        self._s = storage

    # ---------------------------------------------------------------- intents
    def save_intent(self, intent: TradeIntent) -> TradeIntent:
        now = datetime.now(UTC)
        if self.find_intent(intent.plan_hash, intent.broker, intent.account_id, intent.environment):
            raise StorageConflictError(
                f"UNIQUE constraint: plan {intent.plan_hash!r} already confirmed",
                hint="the same plan for the same account was already confirmed",
            )
        data = {
            "id": intent.id,
            "kind": intent.kind,
            "broker": intent.broker,
            "account_id": intent.account_id,
            "environment": intent.environment,
            "plan_hash": intent.plan_hash,
            "plan_json": _dumps(intent.plan),
            "portfolio": intent.portfolio,
            "run_id": intent.run_id,
            "state": intent.state,
            "created_at": _ts(intent.created_at or now),
            "updated_at": _ts(now),
        }
        _require(data, "id", "kind", "broker", "account_id", "environment", "plan_hash")
        self._s.write([Write("trade_intent", _doc_id(intent.id), data, create_only=True)])
        saved = self.get_intent(intent.id)
        assert saved is not None
        return saved

    def get_intent(self, intent_id: str) -> TradeIntent | None:
        doc = self._s.get("trade_intent", _doc_id(intent_id))
        return None if doc is None else _intent(doc)

    def find_intent(
        self, plan_hash: str, broker: str, account_id: str, environment: str
    ) -> TradeIntent | None:
        rows = self._s.query(
            "trade_intent",
            [
                ("plan_hash", "==", plan_hash),
                ("broker", "==", broker),
                ("account_id", "==", account_id),
                ("environment", "==", environment),
            ],
            limit=1,
        )
        return _intent(rows[0][1]) if rows else None

    def update_intent(self, intent_id: str, **changes: Any) -> TradeIntent:
        allowed = {"state", "plan"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"cannot update intent fields {sorted(unknown)}")
        doc = self._s.get("trade_intent", _doc_id(intent_id))
        if doc is None:
            raise StorageError(f"intent {intent_id!r} does not exist")
        if "state" in changes:
            doc["state"] = changes["state"]
        if "plan" in changes:
            doc["plan_json"] = _dumps(changes["plan"])
        doc["updated_at"] = _ts(datetime.now(UTC))
        self._s.write([Write("trade_intent", _doc_id(intent_id), doc)])
        saved = self.get_intent(intent_id)
        assert saved is not None
        return saved

    def list_intents(self, limit: int = 20) -> list[TradeIntent]:
        rows = self._s.query(
            "trade_intent", order=[("created_at", True), ("id", True)], limit=limit
        )
        return [_intent(d) for _, d in rows]

    # ----------------------------------------------------------------- orders
    def save_order(self, order: TradeOrder) -> TradeOrder:
        data = {
            "id": order.id,
            "intent_id": order.intent_id,
            "symbol": order.symbol,
            "side": order.side,
            "quantity": float(order.quantity),
            "status": order.status,
            "broker_order_id": order.broker_order_id,
            "filled_quantity": float(order.filled_quantity),
            "filled_avg_price": (
                None if order.filled_avg_price is None else float(order.filled_avg_price)
            ),
            "submitted_at": _ts(order.submitted_at),
            "updated_at": _ts(datetime.now(UTC)),
            "raw_json": None if order.raw is None else _dumps(order.raw),
        }
        _require(data, "id", "intent_id", "symbol", "side")
        self._s.write([Write("trade_order", _doc_id(order.id), data, create_only=True)])
        saved = self.get_order(order.id)
        assert saved is not None
        return saved

    def update_order(self, order_id: str, **changes: Any) -> TradeOrder:
        allowed = {
            "status",
            "broker_order_id",
            "filled_quantity",
            "filled_avg_price",
            "submitted_at",
            "raw",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"cannot update order fields {sorted(unknown)}")
        doc = self._s.get("trade_order", _doc_id(order_id))
        if doc is None:
            raise StorageError(f"order {order_id!r} does not exist")
        for key, value in changes.items():
            if key == "raw":
                doc["raw_json"] = None if value is None else _dumps(value)
            elif key == "submitted_at":
                doc[key] = _ts(value)
            elif key in ("filled_quantity", "filled_avg_price"):
                doc[key] = None if value is None else float(value)
            else:
                doc[key] = value
        doc["updated_at"] = _ts(datetime.now(UTC))
        self._s.write([Write("trade_order", _doc_id(order_id), doc)])
        saved = self.get_order(order_id)
        assert saved is not None
        return saved

    def get_order(self, order_id: str) -> TradeOrder | None:
        doc = self._s.get("trade_order", _doc_id(order_id))
        return None if doc is None else _order(doc)

    def list_orders(
        self, intent_id: str | None = None, *, open_only: bool = False, limit: int = 100
    ) -> list[TradeOrder]:
        filters: list[Filter] = [] if intent_id is None else [("intent_id", "==", intent_id)]
        # Open-only is filtered here rather than with a not-in: Firestore would then demand
        # the status field lead the ordering, and orders are few.
        rows = self._s.query(
            "trade_order",
            filters,
            [("updated_at", True), ("id", True)],
            limit=None if open_only else limit,
        )
        orders = [_order(d) for _, d in rows]
        if open_only:
            orders = [o for o in orders if o.status not in _TERMINAL_ORDER_STATES][:limit]
        return orders

    # ------------------------------------------------------------------ fills
    def add_fills(self, fills: Sequence[TradeFill]) -> int:
        writes = []
        for f in fills:
            if self._s.get("trade_fill", _doc_id(f.id)) is not None:
                continue
            writes.append(
                Write(
                    "trade_fill",
                    _doc_id(f.id),
                    {
                        "id": f.id,
                        "broker_order_id": f.broker_order_id,
                        "order_id": f.order_id,
                        "symbol": f.symbol,
                        "side": f.side,
                        "quantity": float(f.quantity),
                        "price": float(f.price),
                        "filled_at": _ts(f.filled_at),
                        "source": f.source,
                    },
                )
            )
        return self._s.write(writes)

    def list_fills(self, symbol: str | None = None, limit: int = 1000) -> list[TradeFill]:
        filters: list[Filter] = [] if symbol is None else [("symbol", "==", symbol)]
        rows = self._s.query(
            "trade_fill", filters, [("filled_at", False), ("id", False)], limit=limit
        )
        return [_fill(d) for _, d in rows]


def _intent(d: dict[str, Any]) -> TradeIntent:
    return TradeIntent(
        id=d["id"],
        kind=d["kind"],
        broker=d["broker"],
        account_id=d["account_id"],
        environment=d["environment"],
        plan_hash=d["plan_hash"],
        plan=dict(_loads(d["plan_json"])),
        portfolio=d.get("portfolio"),
        run_id=d.get("run_id"),
        state=d["state"],
        created_at=_dt(d.get("created_at")),
        updated_at=_dt(d.get("updated_at")),
    )


def _order(d: dict[str, Any]) -> TradeOrder:
    return TradeOrder(
        id=d["id"],
        intent_id=d["intent_id"],
        symbol=d["symbol"],
        side=d["side"],
        quantity=float(d["quantity"]),
        status=d["status"],
        broker_order_id=d.get("broker_order_id"),
        filled_quantity=float(d.get("filled_quantity", 0.0)),
        filled_avg_price=(
            None if d.get("filled_avg_price") is None else float(d["filled_avg_price"])
        ),
        submitted_at=_dt(d.get("submitted_at")),
        updated_at=_dt(d.get("updated_at")),
        raw=None if d.get("raw_json") is None else dict(_loads(d["raw_json"])),
    )


def _fill(d: dict[str, Any]) -> TradeFill:
    filled_at = _dt(d["filled_at"])
    assert filled_at is not None
    return TradeFill(
        id=d["id"],
        broker_order_id=d["broker_order_id"],
        symbol=d["symbol"],
        side=d["side"],
        quantity=float(d["quantity"]),
        price=float(d["price"]),
        filled_at=filled_at,
        source=d.get("source", "broker"),
        order_id=d.get("order_id"),
    )


def _factory(url: str, options: OpenOptions) -> FirestoreStorage:
    return FirestoreStorage(url, options)


register_backend(BACKEND, _factory)

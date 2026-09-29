"""Licensed file import and immutable local Parquet artifacts (0018 A2, OD3, OD7).

A licensed end-of-day quote file (CSV) is parsed into ``OptionQuote`` objects,
checked, and written once as a Parquet file under the user data directory. The
artifact key is a SHA-256 of the normalized rows plus the provider, dataset and
entitlement, so:

* importing the same data twice, in any row order, in any file layout, returns
  the artifact that already exists and writes nothing (idempotent, OD3);
* a vendor revision is different content, so it becomes a second artifact and the
  first stays readable byte for byte (OD7); ``diff_artifacts`` names what changed;
* a file edited after the fact fails its recorded checksum on read instead of
  feeding a replay silently.

Parquet needs the ``parquet`` extra (``pip install 'sobres[parquet]'``). It is
imported inside the functions that use it, so a base install still starts, and
``sobres doctor`` does not depend on it.

Quality rules are deliberately narrow: only things that make a row unparseable or
impossible are errors here (a crossed market, a negative price, a naive
timestamp). Whether a contract is usable for the baseline (zero bid, thin size,
adjusted deliverable) is a later, reason-carrying decision (OD4), so those rows
are kept as delivered.
"""

from __future__ import annotations

import csv
import json
import math
import os
import stat
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sobres.config import user_data_dir
from sobres.core.errors import ConfigurationError, ProviderError, UsageError
from sobres.core.options.models import OptionQuote
from sobres.data.options.base import Provenance, content_hash

REQUIRED_COLUMNS: tuple[str, ...] = (
    "contract_id",
    "session",
    "bid",
    "ask",
    "bid_size",
    "ask_size",
    "underlying_price",
    "quoted_at",
)
OPTIONAL_COLUMNS: tuple[str, ...] = ("delta", "iv")
MAX_REPORTED_ISSUES = 20


def artifacts_dir() -> Path:
    """Where options artifacts live: ``<user data dir>/artifacts/options``."""
    return user_data_dir() / "artifacts" / "options"


class ImportQualityError(UsageError):
    """The file is not usable as delivered; every issue found is listed with its line."""

    def __init__(self, source: str, issues: Sequence[str], *, total: int | None = None) -> None:
        shown = list(issues[:MAX_REPORTED_ISSUES])
        count = total if total is not None else len(issues)
        more = f" (first {len(shown)} of {count} shown)" if count > len(shown) else ""
        super().__init__(
            f"{source}: {count} quality problem(s){more}: " + "; ".join(shown),
            hint="fix the file at the lines named and import it again; nothing was written",
        )
        self.source = source
        self.issues = tuple(shown)
        self.total = count


class ArtifactIntegrityError(ProviderError):
    """A stored artifact no longer matches the checksum recorded when it was written."""

    def __init__(self, artifact_id: str, detail: str) -> None:
        super().__init__(
            f"artifact {artifact_id[:12]} failed verification: {detail}",
            provider="local-artifacts",
            hint="restore the file from backup or re-import the licensed source; "
            "it is never repaired in place",
        )
        self.artifact_id = artifact_id


@dataclass(frozen=True)
class ImportRecord:
    """The sidecar kept beside each artifact: identity, licence and checksums (OD3)."""

    artifact_id: str
    provider: str
    dataset: str
    entitlement: str
    rows: int
    first_session: date
    last_session: date
    file_sha256: str
    source_sha256: str
    source_name: str
    imported_at: datetime

    def provenance(self) -> Provenance:
        return Provenance(
            provider=self.provider,
            dataset=self.dataset,
            entitlement=self.entitlement,
            fetched_at=self.imported_at,
            content_hash=self.artifact_id,
        )


@dataclass(frozen=True)
class ImportResult:
    record: ImportRecord
    created: bool
    """False when identical content was already stored; nothing was written."""


@dataclass(frozen=True)
class QuoteDiff:
    added: tuple[tuple[str, date], ...]
    removed: tuple[tuple[str, date], ...]
    changed: tuple[tuple[str, date], ...]

    @property
    def identical(self) -> bool:
        return not (self.added or self.removed or self.changed)


def file_sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _number(raw: str, name: str, line: int, issues: list[str]) -> float | None:
    text = raw.strip()
    if not text:
        issues.append(f"line {line}: {name} is empty")
        return None
    try:
        value = float(text)
    except ValueError:
        issues.append(f"line {line}: {name} {text!r} is not a number")
        return None
    if not math.isfinite(value):
        issues.append(f"line {line}: {name} {text!r} is not finite")
        return None
    return value


def _optional_number(raw: str, name: str, line: int, issues: list[str]) -> float | None:
    if not raw.strip():
        return None  # missing stays missing, never zero (OD6, OD8)
    return _number(raw, name, line, issues)


def _row_quote(
    row: dict[str, str], line: int, source: str, ingested_at: datetime, issues: list[str]
) -> OptionQuote | None:
    before = len(issues)
    contract_id = row["contract_id"].strip()
    if not contract_id:
        issues.append(f"line {line}: contract_id is empty")
    session: date | None = None
    try:
        session = date.fromisoformat(row["session"].strip())
    except ValueError:
        issues.append(f"line {line}: session {row['session']!r} is not a YYYY-MM-DD date")
    quoted_at: datetime | None = None
    try:
        quoted_at = datetime.fromisoformat(row["quoted_at"].strip())
        if quoted_at.tzinfo is None:
            issues.append(f"line {line}: quoted_at {row['quoted_at']!r} has no timezone offset")
            quoted_at = None
    except ValueError:
        issues.append(f"line {line}: quoted_at {row['quoted_at']!r} is not an ISO timestamp")
    bid = _number(row["bid"], "bid", line, issues)
    ask = _number(row["ask"], "ask", line, issues)
    underlying = _number(row["underlying_price"], "underlying_price", line, issues)
    bid_size = _number(row["bid_size"], "bid_size", line, issues)
    ask_size = _number(row["ask_size"], "ask_size", line, issues)
    delta = _optional_number(row.get("delta", ""), "delta", line, issues)
    iv = _optional_number(row.get("iv", ""), "iv", line, issues)
    for name, value in (("bid", bid), ("ask", ask), ("underlying_price", underlying)):
        if value is not None and value < 0:
            issues.append(f"line {line}: {name} {value} is negative")
    for name, value in (("bid_size", bid_size), ("ask_size", ask_size)):
        if value is not None and (value < 0 or value != int(value)):
            issues.append(f"line {line}: {name} {value} is not a non-negative whole number")
    if bid is not None and ask is not None and bid > ask:
        issues.append(f"line {line}: crossed market, bid {bid} is above ask {ask}")
    if iv is not None and iv < 0:
        issues.append(f"line {line}: iv {iv} is negative")
    if len(issues) > before:
        return None
    assert session is not None and quoted_at is not None
    assert bid is not None and ask is not None and underlying is not None
    assert bid_size is not None and ask_size is not None
    return OptionQuote(
        contract_id=contract_id,
        session=session,
        bid=bid,
        ask=ask,
        bid_size=int(bid_size),
        ask_size=int(ask_size),
        underlying_price=underlying,
        quoted_at=quoted_at.astimezone(UTC),
        ingested_at=ingested_at,
        delta=delta,
        iv=iv,
        source=source,
    )


def _identity(quote: OptionQuote) -> tuple[Any, ...]:
    """Every delivered field except the local ingestion time, which is not data."""
    return (
        quote.contract_id,
        quote.session.isoformat(),
        quote.bid,
        quote.ask,
        quote.bid_size,
        quote.ask_size,
        quote.underlying_price,
        quote.quoted_at.astimezone(UTC).isoformat(),
        quote.delta,
        quote.iv,
    )


def read_quote_csv(path: Path, *, source: str, ingested_at: datetime) -> list[OptionQuote]:
    """Parse and check a licensed CSV. Raises ``ImportQualityError`` listing every problem.

    Exact duplicate rows collapse to one. Two rows for the same contract and session
    that disagree are an error: keeping either would be a silent choice.
    """
    if not path.is_file():
        raise UsageError(f"{path}: no such file", hint="pass the path of the licensed CSV")
    name = path.name
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise ImportQualityError(
                name,
                [f"header is missing column(s) {', '.join(missing)}; found {', '.join(header)}"],
            )
        reader.fieldnames = header
        issues: list[str] = []
        by_key: dict[tuple[str, date], tuple[int, OptionQuote]] = {}
        rows = 0
        for row in reader:
            rows += 1
            line = reader.line_num
            if None in row or any(v is None for v in row.values()):
                issues.append(f"line {line}: wrong number of fields for {len(header)} columns")
                continue
            quote = _row_quote(row, line, source, ingested_at, issues)
            if quote is None:
                continue
            key = (quote.contract_id, quote.session)
            seen = by_key.get(key)
            if seen is None:
                by_key[key] = (line, quote)
            elif _identity(seen[1]) != _identity(quote):
                issues.append(
                    f"line {line}: {quote.contract_id} on {quote.session} conflicts with "
                    f"line {seen[0]} (different values for the same contract and session)"
                )
    if rows == 0:
        raise ImportQualityError(name, ["file has a header but no data rows"])
    if issues:
        raise ImportQualityError(name, issues)
    return [q for _, q in by_key.values()]


def artifact_id_for(
    quotes: Iterable[OptionQuote], *, provider: str, dataset: str, entitlement: str
) -> str:
    """SHA-256 over the sorted normalized rows and the licence identity."""
    rows = sorted(_identity(q) for q in quotes)
    return content_hash(provider, dataset, entitlement, rows)


def _require_parquet() -> Any:
    try:
        import pandas  # noqa: F401
        import pyarrow
        import pyarrow.parquet
    except ImportError as exc:
        raise ConfigurationError(
            "Parquet artifacts need pyarrow, which is not installed",
            hint="pip install 'sobres[parquet]'",
        ) from exc
    return pyarrow


def _frame(quotes: Sequence[OptionQuote]) -> Any:
    import pandas as pd

    ordered = sorted(quotes, key=lambda q: (q.contract_id, q.session))
    return pd.DataFrame(
        {
            "contract_id": [q.contract_id for q in ordered],
            "session": [q.session.isoformat() for q in ordered],
            "bid": [q.bid for q in ordered],
            "ask": [q.ask for q in ordered],
            "bid_size": pd.array([q.bid_size for q in ordered], dtype="int64"),
            "ask_size": pd.array([q.ask_size for q in ordered], dtype="int64"),
            "underlying_price": [q.underlying_price for q in ordered],
            "quoted_at": pd.to_datetime([q.quoted_at for q in ordered], utc=True),
            "delta": pd.array([q.delta for q in ordered], dtype="Float64"),
            "iv": pd.array([q.iv for q in ordered], dtype="Float64"),
        }
    )


class LocalArtifactStore:
    """Immutable Parquet artifacts plus a JSON sidecar each, in one local directory."""

    def __init__(self, root: Path | None = None, *, clock: Callable[[], datetime] | None = None):
        self.root = root if root is not None else artifacts_dir()
        self._clock = clock or (lambda: datetime.now(UTC))

    def _data_path(self, artifact_id: str) -> Path:
        return self.root / f"quotes-{artifact_id}.parquet"

    def _record_path(self, artifact_id: str) -> Path:
        return self.root / f"quotes-{artifact_id}.json"

    def import_quotes(
        self,
        path: Path,
        *,
        provider: str,
        dataset: str,
        entitlement: str,
    ) -> ImportResult:
        """Import a licensed CSV. Same content again is a no-op; a revision is a new artifact."""
        for label, value in (
            ("provider", provider),
            ("dataset", dataset),
            ("entitlement", entitlement),
        ):
            if not value.strip():
                raise UsageError(
                    f"{label} is required for an import",
                    hint="name the licence: provider, dataset and the plan or add-on that "
                    "entitles this file",
                )
        now = self._clock()
        quotes = read_quote_csv(path, source=provider, ingested_at=now)
        artifact_id = artifact_id_for(
            quotes, provider=provider, dataset=dataset, entitlement=entitlement
        )
        existing = self.record(artifact_id)
        if existing is not None:
            self.verify(artifact_id)
            return ImportResult(existing, created=False)
        _require_parquet()
        self.root.mkdir(parents=True, exist_ok=True)
        data_path = self._data_path(artifact_id)
        temp = data_path.with_suffix(".parquet.tmp")
        _frame(quotes).to_parquet(temp, engine="pyarrow", index=False)
        os.replace(temp, data_path)
        data_path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        sessions = [q.session for q in quotes]
        record = ImportRecord(
            artifact_id=artifact_id,
            provider=provider,
            dataset=dataset,
            entitlement=entitlement,
            rows=len(quotes),
            first_session=min(sessions),
            last_session=max(sessions),
            file_sha256=file_sha256(data_path),
            source_sha256=file_sha256(path),
            source_name=path.name,
            imported_at=now,
        )
        self._write_record(record)
        return ImportResult(record, created=True)

    def _write_record(self, record: ImportRecord) -> None:
        payload = {
            "artifact_id": record.artifact_id,
            "provider": record.provider,
            "dataset": record.dataset,
            "entitlement": record.entitlement,
            "rows": record.rows,
            "first_session": record.first_session.isoformat(),
            "last_session": record.last_session.isoformat(),
            "file_sha256": record.file_sha256,
            "source_sha256": record.source_sha256,
            "source_name": record.source_name,
            "imported_at": record.imported_at.isoformat(),
        }
        path = self._record_path(record.artifact_id)
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temp, path)
        path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)

    def record(self, artifact_id: str) -> ImportRecord | None:
        path = self._record_path(artifact_id)
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        return ImportRecord(
            artifact_id=raw["artifact_id"],
            provider=raw["provider"],
            dataset=raw["dataset"],
            entitlement=raw["entitlement"],
            rows=int(raw["rows"]),
            first_session=date.fromisoformat(raw["first_session"]),
            last_session=date.fromisoformat(raw["last_session"]),
            file_sha256=raw["file_sha256"],
            source_sha256=raw["source_sha256"],
            source_name=raw["source_name"],
            imported_at=datetime.fromisoformat(raw["imported_at"]),
        )

    def list_records(self) -> list[ImportRecord]:
        if not self.root.is_dir():
            return []
        records = [
            r
            for p in sorted(self.root.glob("quotes-*.json"))
            if (r := self.record(p.stem.removeprefix("quotes-"))) is not None
        ]
        return sorted(records, key=lambda r: (r.imported_at, r.artifact_id))

    def verify(self, artifact_id: str) -> ImportRecord:
        record = self.record(artifact_id)
        if record is None:
            raise UsageError(
                f"no artifact {artifact_id[:12]}",
                hint="list what is stored with the artifact store's list_records()",
            )
        data_path = self._data_path(artifact_id)
        if not data_path.is_file():
            raise ArtifactIntegrityError(artifact_id, "the Parquet file is missing")
        if file_sha256(data_path) != record.file_sha256:
            raise ArtifactIntegrityError(
                artifact_id, "the file's SHA-256 changed since it was written"
            )
        return record

    def read_quotes(self, artifact_id: str) -> list[OptionQuote]:
        """The quotes exactly as imported, after the checksum passes."""
        record = self.verify(artifact_id)
        _require_parquet()
        import pandas as pd

        frame = pd.read_parquet(self._data_path(artifact_id))
        rows: list[Any] = frame.to_dict("records")
        quotes: list[OptionQuote] = []
        for row in rows:
            quotes.append(
                OptionQuote(
                    contract_id=str(row["contract_id"]),
                    session=date.fromisoformat(str(row["session"])),
                    bid=float(row["bid"]),
                    ask=float(row["ask"]),
                    bid_size=int(row["bid_size"]),
                    ask_size=int(row["ask_size"]),
                    underlying_price=float(row["underlying_price"]),
                    quoted_at=row["quoted_at"].to_pydatetime(),
                    ingested_at=record.imported_at,
                    delta=None if pd.isna(row["delta"]) else float(row["delta"]),
                    iv=None if pd.isna(row["iv"]) else float(row["iv"]),
                    source=record.provider,
                )
            )
        return quotes


def diff_artifacts(before: Sequence[OptionQuote], after: Sequence[OptionQuote]) -> QuoteDiff:
    """What a vendor revision changed, by (contract, session) key (OD7)."""
    old = {(q.contract_id, q.session): _identity(q) for q in before}
    new = {(q.contract_id, q.session): _identity(q) for q in after}
    return QuoteDiff(
        added=tuple(sorted(new.keys() - old.keys())),
        removed=tuple(sorted(old.keys() - new.keys())),
        changed=tuple(sorted(k for k in old.keys() & new.keys() if old[k] != new[k])),
    )

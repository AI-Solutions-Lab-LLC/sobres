"""One renderer for every result: ``render(result, fmt, stream)``.

Table output is a Rich table for humans; CSV is the default when stdout is
not a TTY; JSON is a single parseable document at full precision. Everything
that is not the result — logs, progress, the disclaimer in machine formats —
stays off stdout.
"""

from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, TextIO

import pandas as pd
from rich.console import Console
from rich.table import Table

from sobres.results import PRECISION, Result

DISCLAIMER = "For research and education only. Not investment advice."


def default_format(stream: TextIO | None = None) -> str:
    target = stream if stream is not None else sys.stdout
    return "table" if bool(getattr(target, "isatty", lambda: False)()) else "csv"


def _format_cell(value: Any, precision: int) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat() if value == value.normalize() else value.isoformat()
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}" if abs(value) >= 10000 else str(value)
    if isinstance(value, float):
        if precision == 0:
            return f"{value:,.0f}"
        return f"{value:,.{precision}f}"
    return str(value)


def _index_cell(value: Any) -> str:
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat() if value == value.normalize() else value.isoformat()
    return str(value)


def render_table(result: Result, out: TextIO, *, disclaimer: bool = True) -> None:
    console = Console(file=out, force_terminal=False, width=max(80, _width(out)), highlight=False)
    for line in result.header_lines():
        # A header line is a path or a one-line message: never wrap it to the console width.
        console.print(line, markup=False, soft_wrap=True)
    custom = getattr(result, "render_rich", None)
    if custom is not None:
        custom(console)
        if disclaimer and result.report:
            console.print(DISCLAIMER, markup=False, style="dim")
        return
    frame = result.table()
    table = Table(show_header=True, header_style="bold", pad_edge=False)
    if result.index_label is not None:
        table.add_column(result.index_label)
    for column in frame.columns:
        kind = result.kind_of(str(column))
        table.add_column(str(column), justify="right" if kind != "text" else "left")
    for index, row in zip(frame.index, frame.itertuples(index=False), strict=True):
        cells = [
            _format_cell(v, PRECISION.get(result.kind_of(str(c)), 4))
            for c, v in zip(frame.columns, row, strict=True)
        ]
        if result.index_label is not None:
            cells.insert(0, _index_cell(index))
        table.add_row(*cells)
    console.print(table)
    if disclaimer and result.report:
        console.print(DISCLAIMER, markup=False, style="dim")


def _width(out: TextIO) -> int:
    try:
        import shutil

        return shutil.get_terminal_size((120, 24)).columns
    except Exception:  # pragma: no cover - defensive
        return 120


def render_csv(result: Result, out: TextIO) -> None:
    frame = result.table()
    if result.index_label is not None:
        frame = frame.copy()
        frame.index.name = result.index_label
        index = pd.Index([_index_cell(v) for v in frame.index], name=result.index_label)
        frame.index = index
        out.write(frame.to_csv(index=True, lineterminator="\n"))
    else:
        out.write(frame.to_csv(index=False, lineterminator="\n"))


def render_json(result: Result, out: TextIO) -> None:
    out.write(json.dumps(result.payload(), indent=2, default=_json_default, allow_nan=False))
    out.write("\n")


def _json_default(value: Any) -> Any:
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    return str(value)


def render(result: Result, fmt: str | None, out: TextIO | None = None) -> None:
    """Render ``result`` as table, json or csv (default by TTY detection)."""
    stream = out if out is not None else sys.stdout
    chosen = fmt or default_format(stream)
    if chosen == "table":
        render_table(result, stream)
    elif chosen == "csv":
        render_csv(result, stream)
    elif chosen == "json":
        render_json(result, stream)
    else:
        raise ValueError(f"unknown format {chosen!r}")
    stream.flush()


# --------------------------------------------------------------------------- #
# The owner's two-header sheet for ``options scan-report --out`` (0028)
# --------------------------------------------------------------------------- #

BOOK1_GROUP_ROW: tuple[str, ...] = (
    *("",) * 5,
    "ATM ",
    *("",) * 4,
    "Largest ITM ",
    *("",) * 4,
    "Smallest OTM",
    *("",) * 4,
)
"""Row 1 of the owner's ``Book1.csv``, byte for byte, trailing spaces included."""
BOOK1_FIELDS: tuple[str, ...] = (
    "Call Description",
    "Call Price",
    "Call IV",
    "Target IV",
    "Target Call Price",
)
BOOK1_COLUMN_ROW: tuple[str, ...] = (
    "Ticker",
    "Market Cap",
    "Last Closing Price",
    "Earnings Date",
    "Before Open/ After Close",
    *BOOK1_FIELDS * 3,
)
"""Row 2 of ``Book1.csv``: the owner's column names."""
BOOK1_EXCLUDE = "Exclude Reason"
_BOOK1_GROUPS = ("ATM", "Largest ITM", "Smallest OTM")


def _half_up(value: float, places: int) -> str:
    """Round half away from zero on the shortest decimal repr: a 24.125 mid is 24.13."""
    quantum = Decimal(1).scaleb(-places)
    return str(Decimal(repr(float(value))).quantize(quantum, rounding=ROUND_HALF_UP))


def _book1_cell(column: str, value: Any) -> str:
    """Market cap as an integer, prices with 2 decimals, IVs with 4 (half up), the rest as is."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if column == "Market Cap":
        return _half_up(value, 0)
    if column.endswith("IV"):
        return _half_up(value, 4)
    if column.endswith("Price"):
        return _half_up(value, 2)
    return str(value)


def book1_lines(rows: list[dict[str, Any]]) -> list[list[str]]:
    """The sheet as fields: the two header rows, extended by Exclude Reason, then the rows.

    ``rows`` carry the flat, group-prefixed column names (``ATM Call Price``).
    """
    flat = [
        *BOOK1_COLUMN_ROW[:5],
        *(f"{g} {f}" for g in _BOOK1_GROUPS for f in BOOK1_FIELDS),
        BOOK1_EXCLUDE,
    ]
    out = [[*BOOK1_GROUP_ROW, ""], [*BOOK1_COLUMN_ROW, BOOK1_EXCLUDE]]
    out.extend([_book1_cell(c, row.get(c)) for c in flat] for row in rows)
    return out


def write_book1(path: Path, rows: list[dict[str, Any]]) -> None:
    """Write the sheet atomically: UTF-8, LF line endings, a temp file renamed into place.

    The directory is created if missing. A failure before the rename leaves no partial file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerows(book1_lines(rows))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise

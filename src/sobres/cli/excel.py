"""Fill the owner's Excel templates (0029): the only module that imports openpyxl.

An adapter, like the CSV and JSON renderers: it computes nothing. It opens a bundled
template, writes typed values into the data rows below the headers and saves the workbook
atomically with reproducible bytes. Header rows, column widths, merges, the sheet view and
page margins stay the template's.

- A data row past the template's last pre-formatted row takes, column by column, the style
  of the first data row (0029 XL3), so a long report keeps its shading and number formats.
- A written cell with no style of its own takes its column's style. Excel shows an empty
  cell in the column's style, but a cell element without a style index is drawn in the
  workbook default, so writing a value there would otherwise drop the column's fill.
- ``None`` leaves the cell empty: never an empty string (XL4).
- The workbook's ``created`` and ``modified`` properties are the caller's ``stamp``, and
  every zip entry carries the same fixed timestamp, so the same rows and stamp give the
  same bytes (XL6).
"""

from __future__ import annotations

import io
import os
import tempfile
import zipfile
from collections.abc import Mapping, Sequence
from copy import copy
from dataclasses import dataclass
from datetime import UTC, date, datetime
from importlib import resources
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.dimensions import ColumnDimension
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.writer.excel import ExcelWriter

from sobres.core.errors import UsageError

TEMPLATE_PACKAGE = "sobres.templates.excel"
ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)
"""Every archive entry's timestamp: the earliest a zip can carry."""

CellValue = float | int | str | date | None


@dataclass(frozen=True)
class SheetSpec:
    """Where a report's rows go in its template."""

    template: str
    """Resource name under ``sobres/templates/excel/``."""
    first_data_row: int
    formatted_through: int
    """The template's last pre-formatted data row."""
    columns: tuple[str, ...]
    """Field name per column, in order from column A."""
    header_cell: str
    """A header cell the doctor and the skill check, with its expected value."""
    header_value: str


SCANNER_COLUMNS: tuple[str, ...] = (
    "Ticker",
    "Market Cap",
    "Last Closing Price",
    "Earnings Date",
    "Before Open/ After Close",
    *(
        f"{g} {f}"
        for g in ("ATM", "Largest ITM", "Smallest OTM")
        for f in ("Call Description", "Call Price", "Call IV", "Target IV", "Target Call Price")
    ),
    "Exclude Reason",
)
TRACKER_COLUMNS: tuple[str, ...] = (
    "Ticker",
    "Last Closing Price",
    "Earnings Date",
    "Before Open/ After Close",
    "Call Description",
    "Purchase Price",
    "IV at Purchase",
    "Target IV",
    "Current Price",
    "Current IV",
)

OPTIONS_SCANNER = SheetSpec(
    template="options-scanner.xlsx",
    first_data_row=3,
    formatted_through=50,
    columns=SCANNER_COLUMNS,
    header_cell="A2",
    header_value="Ticker",
)
POSITION_TRACKER = SheetSpec(
    template="position-tracker.xlsx",
    first_data_row=2,
    formatted_through=49,
    columns=TRACKER_COLUMNS,
    header_cell="A1",
    header_value="Ticker",
)
SHEETS: tuple[SheetSpec, ...] = (OPTIONS_SCANNER, POSITION_TRACKER)


def workbook_name(run: date, title: str) -> str:
    """``2026-10-08 - Options Scanner.xlsx``: the run date replaces the template's placeholder."""
    return f"{run.isoformat()} - {title}.xlsx"


def utc_stamp(moment: datetime) -> datetime:
    """A timezone-aware moment as the naive UTC openpyxl writes into core properties."""
    return moment.astimezone(UTC).replace(tzinfo=None)


def open_template(spec: SheetSpec) -> Workbook:
    """The bundled template, loaded for writing (not read-only, no macros)."""
    with resources.files(TEMPLATE_PACKAGE).joinpath(spec.template).open("rb") as handle:
        return load_workbook(io.BytesIO(handle.read()), keep_vba=False)


def check_templates() -> list[str]:
    """Problems with the bundled templates; empty when both open and carry their headers."""
    problems: list[str] = []
    for spec in SHEETS:
        try:
            sheet = open_template(spec).active
        except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
            problems.append(f"{spec.template}: {exc}")
            continue
        assert isinstance(sheet, Worksheet)
        found = sheet[spec.header_cell].value
        if found != spec.header_value:
            problems.append(
                f"{spec.template}: {spec.header_cell} is {found!r}, expected {spec.header_value!r}"
            )
    return problems


def _cell(sheet: Worksheet, row: int, col: int) -> Cell:
    found = sheet.cell(row, col)
    assert isinstance(found, Cell), f"{found.coordinate} is inside a merged range"
    return found


def _copy_style(target: Cell, source: Cell | ColumnDimension) -> None:
    """Font, fill, border, alignment, number format and protection, as one style."""
    styled: Any = source  # openpyxl's stubs type the style proxies loosely
    target.font = copy(styled.font)
    target.fill = copy(styled.fill)
    target.border = copy(styled.border)
    target.alignment = copy(styled.alignment)
    target.number_format = styled.number_format
    target.protection = copy(styled.protection)


def _style_from_first_row(sheet: Worksheet, spec: SheetSpec, row: int) -> None:
    for col in range(1, len(spec.columns) + 1):
        source = _cell(sheet, spec.first_data_row, col)
        if source.has_style:
            _copy_style(_cell(sheet, row, col), source)


def _column_style_if_bare(sheet: Worksheet, row: int, col: int) -> None:
    cell = _cell(sheet, row, col)
    if cell.has_style:
        return
    # a column range (``E:J``) is keyed by its first letter, so match on min..max
    dimension = next(
        (
            d
            for d in sheet.column_dimensions.values()
            if d.min is not None and d.max is not None and d.min <= col <= d.max
        ),
        None,
    )
    if dimension is not None and dimension.has_style:
        _copy_style(cell, dimension)


def fill(spec: SheetSpec, rows: Sequence[Mapping[str, Any]]) -> Workbook:
    """The template with ``rows`` written from ``spec.first_data_row``: values only."""
    book = open_template(spec)
    sheet = book.active
    assert isinstance(sheet, Worksheet)
    for offset, values in enumerate(rows):
        r = spec.first_data_row + offset
        if r > spec.formatted_through:
            _style_from_first_row(sheet, spec, r)
        for c, field_name in enumerate(spec.columns, start=1):
            value = values.get(field_name)
            if value is None or value == "":
                continue
            _column_style_if_bare(sheet, r, c)
            _cell(sheet, r, c).value = _typed(value)
    return book


def _typed(value: Any) -> CellValue:
    if isinstance(value, bool):
        raise TypeError("a boolean has no cell type in these templates")
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, int | float):
        return float(value)
    return str(value)


def workbook_bytes(book: Workbook, stamp: datetime) -> bytes:
    """The workbook as reproducible bytes: fixed properties and fixed entry timestamps.

    ``stamp`` is naive UTC (openpyxl writes core properties as UTC). openpyxl's own
    ``save`` overwrites ``modified`` with the wall clock, so the archive is written through
    its ``ExcelWriter`` and then re-zipped with every entry dated ``ZIP_EPOCH``.
    """
    book.properties.created = stamp
    book.properties.modified = stamp
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        ExcelWriter(book, archive).write_data()
    fixed = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(raw.getvalue())) as source,
        zipfile.ZipFile(fixed, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for entry in source.infolist():
            info = zipfile.ZipInfo(entry.filename, date_time=ZIP_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            target.writestr(info, source.read(entry.filename))
    return fixed.getvalue()


def refuse_existing(path: Path, overwrite: bool) -> None:
    """Exit 2 naming the flag when ``path`` exists and ``--overwrite`` was not given."""
    if path.exists() and not overwrite:
        raise UsageError(
            f"{path} already exists",
            hint="pass --overwrite to replace it, or choose another --out directory",
        )


def write_workbook(
    spec: SheetSpec,
    rows: Sequence[Mapping[str, Any]],
    path: Path,
    *,
    stamp: datetime,
    overwrite: bool,
) -> None:
    """Write ``rows`` into ``spec``'s template at ``path``: a temp file renamed into place.

    The directory is created if missing. A failure before the rename leaves no file at
    ``path``; an existing file is replaced only with ``overwrite``.
    """
    refuse_existing(path, overwrite)
    data = workbook_bytes(fill(spec, rows), stamp)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise

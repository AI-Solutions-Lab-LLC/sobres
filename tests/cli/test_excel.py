"""The template writer (0029 XL1 to XL6): the owner's formatting survives every write.

Expected styles come from the owner's original workbooks in the 0029 change folder, never
from a file the writer produced. A cell with no style of its own shows its column's style
in Excel, so styles are compared as Excel draws them ("effective" style below).
"""

from __future__ import annotations

import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from sobres.cli import excel
from sobres.cli.excel import OPTIONS_SCANNER, POSITION_TRACKER, write_workbook
from sobres.core.errors import UsageError

REPO = Path(__file__).resolve().parents[2]
ORIGINALS = REPO / "openspec" / "changes" / "0029-excel-template-exports" / "templates"
BUNDLED = REPO / "src" / "sobres" / "templates" / "excel"
SCANNER_ORIGINAL = ORIGINALS / "YYYY-MM-DD - Options Scanner.xlsx"
TRACKER_ORIGINAL = ORIGINALS / "YYYY-MM-DD - Position Tracker.xlsx"
STAMP = datetime(2026, 10, 8, 20, 0)  # 16:00 New York on 2026-10-08, as UTC
IV_CELLS = {
    "options-scanner.xlsx": ("HIMNRS", 3, 50),
    "position-tracker.xlsx": ("GHJ", 2, 49),
}


def _sheet(path: Path) -> Worksheet:
    sheet = load_workbook(path).active
    assert isinstance(sheet, Worksheet)
    return sheet


def _column_dimension(sheet: Worksheet, col: int) -> Any:
    for d in sheet.column_dimensions.values():
        if d.min is not None and d.max is not None and d.min <= col <= d.max:
            return d
    return None


def _effective(sheet: Worksheet, cell: Cell | Any) -> tuple[Any, ...]:
    """(font, fill, border, alignment, number format, protection) as Excel shows the cell."""
    owner: Any = cell
    if not cell.has_style:
        dim = _column_dimension(sheet, cell.column)
        if dim is not None and dim.has_style:
            owner = dim
    # openpyxl's style proxies compare by identity, so compare their full parameter lists
    return (
        repr(owner.font),
        repr(owner.fill),
        repr(owner.border),
        repr(owner.alignment),
        owner.number_format,
        repr(owner.protection),
    )


def _without_format(style: tuple[Any, ...]) -> tuple[Any, ...]:
    return (*style[:4], style[5])


def _scanner_row(ticker: str = "ALFA", **values: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "Ticker": ticker,
        "Market Cap": 68_400_000_000,
        "Last Closing Price": 101.3,
        "Earnings Date": date(2026, 10, 22),
        "Before Open/ After Close": "BO",
        "ATM Call Description": None,
        "Largest ITM Call Description": f"{ticker} 2026-11-06 100 C",
        "Largest ITM Call Price": 6.2,
        "Largest ITM Call IV": 0.4511,
        "Largest ITM Target IV": 0.4731,
        "Largest ITM Target Call Price": 6.95,
        "Smallest OTM Call Description": f"{ticker} 2026-11-06 105 C",
        "Smallest OTM Call Price": 3.9,
        "Smallest OTM Call IV": 0.4401,
        "Smallest OTM Target IV": 0.4621,
        "Smallest OTM Target Call Price": 4.4,
        "Exclude Reason": None,
    }
    row.update(values)
    return row


# --- XL1 ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("original", "bundled"),
    [(SCANNER_ORIGINAL, "options-scanner.xlsx"), (TRACKER_ORIGINAL, "position-tracker.xlsx")],
)
def test_xl1_bundled_templates_differ_only_in_iv_format(original: Path, bundled: str) -> None:
    """Scenario: XL1 Bundled templates differ from the owner's only in IV format."""
    old, new = _sheet(original), _sheet(BUNDLED / bundled)
    columns, first, last = IV_CELLS[bundled]
    assert (new.max_row, new.max_column) == (old.max_row, old.max_column)
    changed = 0
    for row in range(1, old.max_row + 1):
        for col in range(1, old.max_column + 1):
            a, b = old.cell(row, col), new.cell(row, col)
            assert a.value == b.value, a.coordinate
            want, got = _effective(old, a), _effective(new, b)
            if get_column_letter(col) in columns and first <= row <= last:
                assert got[4] == "0.00%", a.coordinate
                assert _without_format(got) == _without_format(want), a.coordinate
                changed += 1
            else:
                assert got == want, a.coordinate
    assert changed == len(columns) * (last - first + 1)
    for key, dim in old.column_dimensions.items():
        assert new.column_dimensions[key].width == dim.width, key
    assert {k: d.height for k, d in new.row_dimensions.items()} == {
        k: d.height for k, d in old.row_dimensions.items()
    }
    assert set(map(str, new.merged_cells.ranges)) == set(map(str, old.merged_cells.ranges))
    assert new.sheet_view.showGridLines is False and old.sheet_view.showGridLines is False
    assert new.sheet_view.zoomScale == old.sheet_view.zoomScale == 75
    assert new.page_margins.left == old.page_margins.left


def test_xl1_templates_open_from_the_installed_package() -> None:
    """The writer reads the templates as package resources, not from the source tree."""
    assert excel.check_templates() == []
    for spec in (OPTIONS_SCANNER, POSITION_TRACKER):
        assert excel.open_template(spec).active is not None


# --- XL2 and XL3 ---------------------------------------------------------------------------


def test_xl2_written_workbook_looks_like_the_template(tmp_path: Path) -> None:
    """Scenario: XL2 A written workbook looks like the template."""
    path = tmp_path / "2026-10-08 - Options Scanner.xlsx"
    write_workbook(
        OPTIONS_SCANNER,
        [_scanner_row(f"T{i:02d}") for i in range(14)],
        path,
        stamp=STAMP,
        overwrite=False,
    )
    template, written = _sheet(BUNDLED / "options-scanner.xlsx"), _sheet(path)
    for row in range(1, 51):
        for col in range(1, 22):
            a, b = template.cell(row, col), written.cell(row, col)
            assert _effective(written, b) == _effective(template, a), b.coordinate
            if row <= 2:
                assert b.value == a.value, b.coordinate
    assert written["A3"].value == "T00" and written["A16"].value == "T13"
    assert written["A17"].value is None
    assert written.sheet_view.showGridLines is False
    assert written.sheet_view.zoomScale == 75
    assert {"F1:J1", "K1:O1", "P1:T1"} <= set(map(str, written.merged_cells.ranges))


def test_xl3_long_report_stays_formatted(tmp_path: Path) -> None:
    """Scenario: XL3 A long report stays formatted."""
    path = tmp_path / "long.xlsx"
    rows = [_scanner_row(f"T{i:02d}", **{"ATM Call IV": 0.4511}) for i in range(96)]
    write_workbook(OPTIONS_SCANNER, rows, path, stamp=STAMP, overwrite=False)
    template, written = _sheet(BUNDLED / "options-scanner.xlsx"), _sheet(path)
    for row in range(51, 99):
        for col in range(1, 22):
            want = _effective(template, template.cell(3, col))
            assert _effective(written, written.cell(row, col)) == want, (row, col)
    assert written["H51"].value == pytest.approx(0.4511)
    assert written["H51"].number_format == "0.00%"
    assert written["A98"].value == "T95"


def test_xl3_tracker_past_row_49_copies_row_2(tmp_path: Path) -> None:
    path = tmp_path / "tracker.xlsx"
    rows = [{"Ticker": f"T{i:02d}", "IV at Purchase": 0.4511} for i in range(60)]
    write_workbook(POSITION_TRACKER, rows, path, stamp=STAMP, overwrite=False)
    template, written = _sheet(BUNDLED / "position-tracker.xlsx"), _sheet(path)
    for col in range(1, 11):
        want = _effective(template, template.cell(2, col))
        assert _effective(written, written.cell(55, col)) == want, col
    assert written["G55"].number_format == "0.00%"


# --- XL4 and XL5 ---------------------------------------------------------------------------


def test_xl4_typed_values(tmp_path: Path) -> None:
    """Scenario: XL4 Typed values."""
    path = tmp_path / "typed.xlsx"
    write_workbook(OPTIONS_SCANNER, [_scanner_row()], path, stamp=STAMP, overwrite=False)
    sheet = _sheet(path)
    assert sheet["B3"].value == 68_400_000_000
    assert sheet["B3"].data_type == "n"
    assert sheet["B3"].number_format == '#,###.0,,\\ "M"'  # 68,400.0 M
    assert isinstance(sheet["D3"].value, datetime)  # an Excel date, not text
    assert sheet["D3"].value.date() == date(2026, 10, 22)
    assert sheet["D3"].number_format == "mm-dd-yy"
    for letter in "FGHIJ":
        assert sheet[f"{letter}3"].value is None, letter
    assert sheet["E3"].value == "BO" and sheet["E3"].data_type == "s"
    assert all(c.value != "" for row in sheet.iter_rows() for c in row)


def test_xl5_iv_shows_as_percent(tmp_path: Path) -> None:
    """Scenario: XL5 IV shows as a percent."""
    path = tmp_path / "iv.xlsx"
    write_workbook(OPTIONS_SCANNER, [_scanner_row()], path, stamp=STAMP, overwrite=False)
    sheet = _sheet(path)
    assert sheet["M3"].value == pytest.approx(0.4511)  # stored as a decimal
    assert sheet["N3"].value == pytest.approx(0.4731)
    for cell in ("H3", "I3", "M3", "N3", "R3", "S3"):
        assert sheet[cell].number_format == "0.00%", cell
    tracker = tmp_path / "tracker.xlsx"
    write_workbook(
        POSITION_TRACKER,
        [{"Ticker": "ALFA", "IV at Purchase": 0.4511, "Target IV": 0.4731, "Current IV": 0.3981}],
        tracker,
        stamp=STAMP,
        overwrite=False,
    )
    t = _sheet(tracker)
    assert (t["G2"].value, t["H2"].value) == (pytest.approx(0.4511), pytest.approx(0.4731))
    for cell in ("G2", "H2", "J2", "G49", "J49"):
        assert t[cell].number_format == "0.00%", cell


# --- XL6 -----------------------------------------------------------------------------------


def test_xl6_same_inputs_same_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: XL6 Same inputs, same bytes."""
    rows = [_scanner_row(f"T{i}") for i in range(5)]
    first, second = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    write_workbook(OPTIONS_SCANNER, rows, first, stamp=STAMP, overwrite=False)
    write_workbook(OPTIONS_SCANNER, rows, second, stamp=STAMP, overwrite=False)
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as archive:
        assert {i.date_time for i in archive.infolist()} == {(1980, 1, 1, 0, 0, 0)}
    props = load_workbook(first).properties
    assert props.modified == STAMP and props.created == STAMP

    with pytest.raises(UsageError) as refused:
        write_workbook(OPTIONS_SCANNER, rows, first, stamp=STAMP, overwrite=False)
    assert refused.value.exit_code == 2 and "--overwrite" in (refused.value.hint or "")

    target = tmp_path / "out" / "c.xlsx"

    def broken(*_a: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(excel.os, "replace", broken)
    with pytest.raises(OSError):
        write_workbook(OPTIONS_SCANNER, rows, target, stamp=STAMP, overwrite=False)
    assert not target.exists()
    assert list(target.parent.iterdir()) == []

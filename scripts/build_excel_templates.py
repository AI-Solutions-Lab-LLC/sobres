#!/usr/bin/env python3
"""Build ``src/sobres/templates/excel/*.xlsx`` from the owner's workbooks (0029 design 1).

The originals stay unchanged in ``openspec/changes/0029-excel-template-exports/templates/``.
The bundled copies differ in one thing: the IV cells display as ``0.00%`` (owner decision
X6). Writing the edit as code keeps it reviewable, and
``tests/cli/test_excel.py::test_xl1_bundled_templates_differ_only_in_iv_format`` pins it.

    python scripts/build_excel_templates.py
"""

from __future__ import annotations

from copy import copy
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from sobres.cli.excel import workbook_bytes

ROOT = Path(__file__).resolve().parents[1]
ORIGINALS = ROOT / "openspec" / "changes" / "0029-excel-template-exports" / "templates"
OUT = ROOT / "src" / "sobres" / "templates" / "excel"
IV_FORMAT = "0.00%"

# (original file, bundled name, IV columns, first and last pre-formatted data row)
BUILDS = (
    ("YYYY-MM-DD - Options Scanner.xlsx", "options-scanner.xlsx", "HIMNRS", 3, 50),
    ("YYYY-MM-DD - Position Tracker.xlsx", "position-tracker.xlsx", "GHJ", 2, 49),
)


def build(original: str, bundled: str, columns: str, first: int, last: int) -> Path:
    book = load_workbook(ORIGINALS / original)
    sheet = book.active
    assert isinstance(sheet, Worksheet)
    for letter in columns:
        for row in range(first, last + 1):
            cell = sheet[f"{letter}{row}"]
            if not cell.has_style:
                # Scanner M and N carry no cell style and show their column's style;
                # give them that style explicitly, then the percent format.
                cell._style = copy(sheet.column_dimensions[letter]._style)
            cell.number_format = IV_FORMAT
    # The originals' own properties, so the bundled bytes do not depend on the build time.
    stamp = book.properties.modified or datetime(2026, 10, 8)
    path = OUT / bundled
    path.write_bytes(workbook_bytes(book, stamp))
    return path


if __name__ == "__main__":
    for spec in BUILDS:
        print(build(*spec))

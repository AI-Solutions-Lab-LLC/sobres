# Design

Decisions are in [questions.md](questions.md) (X1 to X6). The spec deltas are the contract.

## 1. Templates ship in the package

`src/sobres/templates/excel/options-scanner.xlsx` and `position-tracker.xlsx` are the owner's
files from [templates/](templates/), with one edit: the number format of the IV cells is
`0.00%`.

| Workbook | IV cells changed to `0.00%` |
|---|---|
| Options Scanner | H, I, M, N, R, S in rows 3–50 (Call IV and Target IV of each group). M and N have no cell style in the template and inherit column style 6; the edit gives them an explicit style equal to column style 6 with `0.00%`. |
| Position Tracker | G, H, J in rows 2–49 (IV at Purchase, Target IV, Current IV) |

`scripts/build_excel_templates.py` produces the bundled files from the originals, so the edit
is reviewable as code. A test (XL1) opens both pairs and asserts that every cell's font, fill,
border, alignment and number format, every column width, row height and merge, and the sheet
view are equal, except the listed IV number formats. Hatch includes `src/sobres/templates/**`
in the wheel and the sdist. The base-wheel smoke test opens both from the installed package.

## 2. The writer

`cli/excel.py` is an adapter that does not compute anything:

```python
@dataclass(frozen=True)
class SheetSpec:
    template: str           # package resource name
    first_data_row: int     # 3 for the Scanner, 2 for the Tracker
    formatted_through: int  # 50 for the Scanner, 49 for the Tracker
    columns: tuple[str, ...]  # field name per column, in order from A

def write_workbook(spec: SheetSpec, rows: Sequence[Mapping[str, CellValue]],
                   path: Path, *, stamp: datetime, overwrite: bool) -> None: ...
```

- It loads the template with `openpyxl.load_workbook` (not `read_only`, `keep_vba=False`) and
  writes row `i` of the data into sheet row `first_data_row + i`, column by column. `None`
  leaves the cell empty, keeping the cell's template style.
- For a sheet row past `formatted_through`, every column first gets a copy of the style of
  the same column in `first_data_row` (font, fill, border, alignment, number format,
  protection). The row height follows the template's default.
- Value types are as follows. Numbers are written as `float` and dates as `datetime.date`.
  Text is a `str`, and `BO`/`AC` is text. Nothing is pre-formatted as a string.
- Header rows, column widths, merges, the sheet view (gridlines hidden, 75% zoom) and page
  margins are the template's. The writer never touches them.
- **Reproducible bytes.** The workbook's `created` and `modified` properties are set to
  `stamp`, the run date's 16:00 New York close as UTC. After `save` to a temporary file in the
  target directory, the archive is rewritten with every entry's `date_time` set to
  1980-01-01 00:00:00, in openpyxl's entry order, with `ZIP_DEFLATED`. Then it is renamed into
  place. The same rows and stamp give byte-identical files.
- `--overwrite` and the atomic write keep 0028's semantics: refusal is exit 2 naming the flag.

Placement: openpyxl is imported only in `cli/excel.py`. A new architecture rule (XL9) keeps it
out of `core/` and `data/`, like the database-driver rule.

## 3. Options Scanner

`options scan-report --out DIR` writes `DIR/<R> - Options Scanner.xlsx` and no CSV. Columns:

| Col | Field | Col | Field |
|---|---|---|---|
| A | Ticker | F–J | ATM: Call Description, Call Price, Call IV, Target IV, Target Call Price |
| B | Market Cap, USD (displays in millions) | K–O | Largest ITM: same five |
| C | Last Closing Price | P–T | Smallest OTM: same five |
| D | Earnings Date (date) | U | Exclude Reason |
| E | `BO` or `AC` | | |

The data starts at row 3. Rows follow 0028's projected-return order (SR29), which also fixes
the order of the stdout CSV, the JSON and the table. The values are the ones the JSON carries,
unrounded. The cell's number format does the display rounding, so the workbook holds no less
precision than the JSON. An empty day writes the template with no data rows.

`--format csv|json|table` on stdout is unchanged. The 0028 CSV file writer
(`render.py` `BOOK1_*`) is removed. `Book1.csv` stays in the 0028 change folder as history.

## 4. Position Tracker

**Command.** `options position tracker [--as-of DATE] [--out DIR] [--overwrite] [--refresh]`,
registry key `options.position.tracker`. `R` follows 0028's run-date rule (last closed session
by default, and a non-session `--as-of` is exit 2). Rows are the paper positions open at `R`:
`entry <= R` and not closed on or before `R`. Overdue positions are included, because they are
still open (EO8). The rows are sorted by earnings date, then ticker, then entry session.

| Col | Field | Source |
|---|---|---|
| A | Ticker | position |
| B | Last Closing Price | underlying close at `R` |
| C | Earnings Date | latest event version at `R` for the position's ticker and quarter |
| D | `BO` or `AC` | same event |
| E | Call Description | `<TICKER> <YYYY-MM-DD> <strike> C`, parsed from the contract id |
| F | Purchase Price | recorded entry price per share |
| G | IV at Purchase | saved at record (section 5), else computed at the entry session |
| H | Target IV | saved at record, else computed at the entry session |
| I | Current Price | closing mid of the contract at `R` |
| J | Current IV | 0028 inversion of that mid at `R` |

Data starts at row 2. A field that cannot be filled is an empty cell, and its reason is in
JSON (`notes` per row) and the table. The reasons reuse 0028's vocabulary: `No Quote`,
`IV Unavailable`, `Dividend`, `Insufficient History`, `Provider Error`. The template has no
reason column, and X6 keeps it as designed. With no open positions, the workbook has headers
only, and the exit is 0.

## 5. IV at Purchase and Target IV are saved at record time

`options position record` computes, for the entry session `E` and the recorded contract:

- **IV at Purchase**: 0028's inversion of the recorded entry price, with spot set to the
  underlying close at `E`. Time runs from `E` to expiry in sessions, divided by
  `PERIODS_PER_YEAR["daily"]`. The rate is the 0015 proxy on or before `E`. A dividend before
  expiry gives no value and the reason `Dividend` (0028 SR24).
- **Target IV**: IV at Purchase plus 0028's median ramp for the event, using prior events
  before `E`. Fewer than three gives `Insufficient History`.

These are stored on the position with `iv_source = recorded` and are printed by
`position record` and `position list`. A failure to compute does not block recording. The
position is saved with empty IVs and the reason, so recording never depends on a provider.

Storage: a forward-only migration adds `iv_at_purchase REAL NULL`, `target_iv REAL NULL` and
`iv_note TEXT NULL` to the paper-position table. `PaperPositionRecord` gains the three fields.
The shared repository conformance suite covers them. Positions recorded earlier keep NULLs.
The tracker computes their values at `E` and labels them `computed` in JSON, and never writes
them back.

Rejected: reading IV at Purchase from that day's Options Scanner file. A position can be
entered on a day with no report, or in a contract outside the bracket. Files are outputs, not
a store, and CLAUDE.md forbids a second store.

## 6. Doctor and dependency

`openpyxl>=3.1` joins `[project.dependencies]`. A doctor check, `excel templates`, imports
openpyxl, opens both bundled templates and checks their header cells (`A2 == "Ticker"` in the
Scanner, `A1 == "Ticker"` in the Tracker). Its fix is `pip install --force-reinstall sobres`.
The test that every runtime dependency has a check covers it.

## 7. The skill

The 0028 skill's verification step changes to opening `<R> - Options Scanner.xlsx` with
openpyxl (it is installed with sobres) and checking three things. The header cells must match
the template. The count of non-empty Ticker cells from row 3 must equal the JSON row count.
Stdout must not contain the disclaimer. The skill also runs
`sobres options position tracker --out <dir>` and reports the open positions, and any whose
earnings date is within two sessions. It still never sends, trades or records positions.

## 8. Alternatives rejected

- **XlsxWriter.** It writes new files only and cannot open the owner's template, so the
  formatting would be restated in code and drift from the owner's design.
- **Styling in code with openpyxl, no template file.** It is the same drift, and the owner
  could not change the look without a code change.
- **LibreOffice or Excel automation.** It is an external install, not pip, and not on CI.
- **Keeping the CSV file as well.** X4 replaces it. Scripts use `--format csv` on stdout.

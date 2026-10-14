# excel-exports. delta (0029)

## ADDED Requirements

### Requirement: The owner's templates ship in the package

The package SHALL bundle `templates/excel/options-scanner.xlsx` and `position-tracker.xlsx`.
They SHALL equal the owner's files in the 0029 change folder in every cell style, column
width, row height, merge and sheet view, except that the IV cells SHALL use the number format
`0.00%`.

#### Scenario: XL1 Bundled templates differ from the owner's only in IV format
- **WHEN** each bundled template is compared with its original cell by cell over the used range
- **THEN** font, fill, border, alignment, number format, column widths, row heights, merges, hidden gridlines and the 75% zoom SHALL be equal
- **AND** the only differences SHALL be `0.00%` on Scanner H, I, M, N, R, S rows 3–50 and on Tracker G, H, J rows 2–49
- **AND** both templates SHALL open from an installed wheel

### Requirement: The writer keeps the template's formatting

Writing a workbook SHALL change only the values of data cells. Header rows, styles, column
widths, merges, the sheet view and page margins SHALL be the template's.

#### Scenario: XL2 A written workbook looks like the template
- **WHEN** the Options Scanner is written with 14 rows
- **THEN** every cell of rows 1 to 50 SHALL have the template's style, and rows 1 and 2 SHALL have the template's values
- **AND** gridlines SHALL be hidden, the zoom SHALL be 75%, and `F1:J1`, `K1:O1` and `P1:T1` SHALL be merged

### Requirement: Rows past the template's formatting copy the first data row

A data row below the template's last pre-formatted row SHALL take, column by column, the
style of the template's first data row. Pre-formatted rows that receive no data SHALL keep
the template's style and no value.

#### Scenario: XL3 A long report stays formatted
- **WHEN** the Options Scanner is written with 96 rows
- **THEN** every cell of rows 51 to 98 SHALL have the same style as the cell in its column on row 3
- **AND** H51 SHALL display a Call IV of 0.4511 as `45.11%`

### Requirement: Cells hold typed values

Numbers SHALL be written as numbers, dates as Excel dates and text as text. A blank field
SHALL be an empty cell. Market Cap SHALL be written in dollars, so the template's format shows
millions. Values SHALL be unrounded, and the cell format SHALL do the display rounding.

#### Scenario: XL4 Typed values
- **WHEN** a row with market cap 68,400,000,000, earnings date 2026-10-22 and a blank ATM group is written
- **THEN** B SHALL be the number 68400000000 displaying `68,400.0 M`, D SHALL be a date displaying 10/22/2026, and F to J SHALL be empty
- **AND** no cell SHALL hold an empty string

### Requirement: IV displays as a percentage

Every IV cell in both workbooks SHALL use the number format `0.00%`. IV values SHALL be stored
as decimals.

#### Scenario: XL5 IV shows as a percent
- **WHEN** a Call IV of 0.4511 and a Target IV of 0.4731 are written
- **THEN** the cells SHALL hold 0.4511 and 0.4731 and display `45.11%` and `47.31%`

### Requirement: Workbooks are reproducible and written atomically

The same rows and run date SHALL give byte-identical workbooks. The workbook properties SHALL
carry the run date's close, and the archive's entry timestamps SHALL be fixed. A workbook
SHALL be written to a temporary file and renamed. An existing file SHALL be replaced only with
`--overwrite`.

#### Scenario: XL6 Same inputs, same bytes
- **WHEN** a workbook is written twice from the same rows and run date, a minute apart
- **THEN** the two files SHALL be byte-identical, and the `modified` property SHALL be the run date at 16:00 New York
- **AND** a write that raises mid-way SHALL leave no file at the target path

### Requirement: The doctor checks the templates

A doctor check SHALL import openpyxl, open both bundled templates and check their header
cells. When it fails, its fix SHALL name the reinstall command.

#### Scenario: XL7 Doctor line for the templates
- **WHEN** `sobres doctor` runs on a healthy install
- **THEN** an `excel templates` line SHALL pass
- **AND** with a template resource missing, the line SHALL fail and its fix SHALL say `pip install --force-reinstall sobres`

### Requirement: openpyxl stays in the adapter

openpyxl SHALL be imported only in `sobres.cli.excel`. An architecture test SHALL fail on an
import anywhere else.

#### Scenario: XL8 Import rule
- **WHEN** the architecture tests scan `src/sobres`
- **THEN** an `import openpyxl` outside `sobres/cli/excel.py` SHALL fail the build

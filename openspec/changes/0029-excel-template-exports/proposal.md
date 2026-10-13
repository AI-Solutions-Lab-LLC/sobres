---
change: 0029-excel-template-exports
depends_on: [0018-pre-earnings-options-poc, 0028-daily-earnings-report]
status: implemented
---

# 0029. Formatted Excel exports from the owner's templates: Options Scanner and Position Tracker

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/190 (the spec). Implementation gets its own issue.
Planning: the owner's two templates (2026-10-08), kept unchanged in [templates/](templates/),
and the decisions in [questions.md](questions.md).
Predecessors: [0028](../0028-daily-earnings-report/) (`options scan-report` and its CSV file),
[0018](../0018-pre-earnings-options-poc/) (`options position`, the paper positions).

## Outcome

The daily files are Excel workbooks that look exactly like the owner's templates: column
widths, colors, shading, borders, bold headers, merged group labels, number formats,
hidden gridlines and 75% zoom. The owner attaches them to emails by hand.

```bash
$ sobres options scan-report --out ~/sobres-reports
wrote ~/sobres-reports/2026-10-08 - Options Scanner.xlsx (14 rows, 3 excluded)

$ sobres options position tracker --out ~/sobres-reports
wrote ~/sobres-reports/2026-10-08 - Position Tracker.xlsx (4 open positions)
```

`YYYY-MM-DD` in each template's file name is a placeholder for the run date.

- **Options Scanner**: the `options scan-report` rows, in the 0028 order (ranked by projected
  return), written into the Options Scanner template. It replaces the dated CSV that
  `--out` writes today. `--format table|json|csv` on stdout is unchanged.
- **Position Tracker** (new: `options position tracker`): one row per open paper position.
  The row shows the position's purchase price, its IV at purchase and target IV, saved when
  the position is recorded, and today's price and IV.
- **One change to the templates**: IV columns display as percentages (0.4511 shows as
  `45.11%`). The templates' accounting format showed `0.45`.

## Why

The owner shares the daily scan and the open positions with partners by email. A CSV opens
unformatted, so each day's file has to be dressed by hand before it is sent. The owner
designed the two sheets once. sobres should fill them, so the file that goes out is the file
the command wrote.

## What changes

1. **Bundled templates.** The owner's two workbooks ship in the package under
   `src/sobres/templates/excel/`. They differ from the files in [templates/](templates/) only
   in the IV number format, which a test pins.
2. **A template writer** (`cli/excel.py`, openpyxl). It opens the bundled template, writes
   values into the data rows below the headers, copies the first data row's style onto any
   row beyond the template's pre-formatted rows, and saves atomically. The bytes are
   reproducible.
3. **`options scan-report --out DIR`** writes `DIR/<R> - Options Scanner.xlsx` instead of
   `DIR/<R>-options-scan-report.csv`. `--overwrite`, the atomic write, the empty-day
   behaviour and the row order carry over from 0028.
4. **`options position tracker [--as-of DATE] [--out DIR] [--overwrite]`**: a new registry
   command. Its rows are the open paper positions at `R`, with Current Price and Current IV
   from `R`'s close.
5. **`options position record`** saves IV at Purchase and Target IV with the position. They
   are computed with 0028's pricer and ramp for the entry session. A forward-only migration
   adds the two nullable columns.
6. **openpyxl** becomes a runtime dependency, with a doctor check that loads both bundled
   templates.
7. **The 0028 skill** verifies the `.xlsx`, not the CSV, and also produces the Position
   Tracker.

## Non-goals

- **Sending email.** The owner sends the files by hand for now. A later change can add
  delivery. Nothing here reads mail settings.
- **Editing templates at run time.** There is no `--template` flag and no template setting.
  A formatting change is a new template file in a release, so every user's file looks the
  same and the doctor check stays meaningful.
- **Excel formulas, charts, conditional formatting or macros.** Cells hold values.
- **Excel output for other commands**, or `--format xlsx` on stdout.
- **A broker or live intraday price.** Current Price and Current IV are as of the last close.

## Risks

- **openpyxl round-trip.** openpyxl keeps cell styles, column widths, merges, the sheet view
  and the theme. It drops the `docProps/thumbnail.emf` preview. A test compares the written
  workbook's styles cell by cell with the template's, so a regression fails the build.
- **A new dependency.** openpyxl is pure Python with one dependency (`et-xmlfile`). It is
  added to the base install, because the default `--out` now needs it. `pip-audit` covers it.
- **Positions recorded before 0029** have no saved IV at Purchase or Target IV. The tracker
  computes them for the entry session and labels them `computed` in JSON. It never writes
  them back.

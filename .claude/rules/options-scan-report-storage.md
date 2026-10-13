---
name: options-scan-report-storage
status: active
---

# Daily scan reports are saved in this repo

Every `sobres options scan-report` run made from a checkout of this repo (by hand, by Claude
Code or by the `options-scan-report` skill) saves its output under
`runs/options-scan-report/` and commits it, for now. That folder is the owners' history of
daily reports.

## What gets saved

For each run date `R`:

- `runs/options-scan-report/<R> - Options Scanner.xlsx`: the workbook `--out` writes (0029).
- `runs/options-scan-report/<R> - Options Scanner.json`: the same run's `--format json`
  result.
- `runs/options-scan-report/<R> - Position Tracker.xlsx` and `.json`: the tracker run into
  the same folder after the report.
- A run with non-default flags adds a suffix naming them, for example
  `<R> - Options Scanner - no-cap-ceiling.xlsx` and `.json`.
- Days saved before 0029 keep their `<R>-options-scan-report.csv` and `.json` files.

## How

1. Run with `--out runs/options-scan-report --format json` from the repo root and write the
   JSON beside the workbook (the skill shows the commands).
2. Never replace a committed day's file without `--overwrite` and the owner's ask.
3. Commit the new files on their own: `chore(reports): options scan-report <R>`.
4. Push. Never commit to `main`: on `main`, use the long-lived branch
   `reports/options-scan-report` (create it from `main` the first time), push it, and say so.
   On any other branch, commit and push there.

`.claude/hooks/scan-report-save.sh` reminds Claude Code after any `options scan-report` call
when the output is not in that folder, or when report files there are not committed yet.

## Why

The owners want every daily sheet kept and comparable across days. The CLI itself stays
repo-agnostic (pip users have no checkout), so the storage rule lives here, in the skill and
in the hook, not in the command's defaults.

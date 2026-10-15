---
name: options-scan-report
description: Run, check or summarize the daily pre-earnings options report (`sobres options scan-report`), the Position Tracker, and the 12:00 and 15:00 ET checks of the max in-the-money call (`sobres options check`). The report lists every universe company 11 sessions before its reaction session with the bracketing calls priced at the close and projected to the last close before the print, and is that day's buy list, naming the call to buy at the close when both quote within $0.05 and it projects a profit. Use when asked to run today's scan report, check that the workbooks are complete, summarize its exclusions, or run the noon or 3 pm check. Research only; it never trades, never records positions and never changes settings.
---

# Daily pre-earnings options report

This skill runs `sobres options scan-report`, checks the workbook it wrote, writes the
Position Tracker, and summarizes both. The report is **research only**: not investment
advice, no order, no position, no sizing. Specs: `openspec/changes/0028-daily-earnings-report/`
`openspec/changes/0029-excel-template-exports/` and
`openspec/changes/0031-max-itm-call-strategy/` (the max in-the-money call and its checks). The owner attaches the two workbooks to
email by hand; this skill never sends anything.

## Step 1. Confirm sobres is installed

```bash
sobres --version
```

If the command is missing, stop and say so: the user installs it with `pip install sobres`.

## Step 2. Pre-flight with doctor

```bash
sobres doctor
```

Read every line. Stop on a failing (`fail`) line about options, Massive or yfinance, and
quote that line's own fix to the user word for word. The report needs the Massive key
(options chains and the earnings calendar) and yfinance (closes, market caps, dividends).
A `warn` line is not a stop, but repeat it in the summary.

## Step 3. Run the report

Run from the root of the sobres repo. Reports are saved in this repo, in
`runs/options-scan-report/` (rule: `.claude/rules/options-scan-report-storage.md`); use
another directory only when the user names one. Keep the JSON beside the workbook.

```bash
sobres options scan-report --out runs/options-scan-report --format json > /tmp/scan-report.json
```

Add `--as-of YYYY-MM-DD` only when the user names a run date. Without it the run date is
the most recent NYSE session whose close has passed. Read the run date from the JSON
(`run_date`), never from the clock. The default universe is every NYSE and NASDAQ common
stock (`--index nyse-nasdaq`), so it can take an hour or more; `--index nasdaq100` is faster.

## Step 4. When the day's file already exists

The command refuses to replace `<run date> - Options Scanner.xlsx` and exits 2 naming
`--overwrite`. Tell the user the file exists and stop. Only when the user asked to replace
it, run:

```bash
sobres options scan-report --out runs/options-scan-report --format json --overwrite > /tmp/scan-report.json
```

## Step 5. Verify the workbook

Check, and report any failure:

1. The workbook named in the JSON `file` field exists (read the JSON at
   `/tmp/scan-report.json`). It is `<run date> - Options Scanner.xlsx`.
2. Open the `.xlsx` with openpyxl (installed with sobres) and check the header cells: `A2`
   is `Ticker`, `F1` is `ATM `, `K1` is `Largest ITM `, `P1` is `Smallest OTM` and `U2` is
   `Exclude Reason`.
3. The row count: the non-empty Ticker cells in column A from row 3 equal the number of
   `rows` in the JSON. An empty report has its two header rows only, and `empty` is true.
4. The command's stdout (the JSON) does not contain the disclaimer.

```bash
python3 -c "
import json, openpyxl
doc = json.load(open('/tmp/scan-report.json'))
sheet = openpyxl.load_workbook(doc['file']).active
assert sheet['A2'].value == 'Ticker' and sheet['U2'].value == 'Exclude Reason', 'header cells'
assert (sheet['F1'].value, sheet['K1'].value, sheet['P1'].value) == ('ATM ', 'Largest ITM ', 'Smallest OTM'), 'group headers'
tickers = [v for (v,) in sheet.iter_rows(min_row=3, max_col=1, values_only=True) if v]
assert len(tickers) == len(doc['rows']), 'row count'
assert 'not investment advice' not in json.dumps(doc).lower(), 'disclaimer in stdout'
print('workbook ok:', len(tickers), 'rows')
"
```

## Step 5b. Write the Position Tracker

Into the same directory, after the report:

```bash
sobres options position tracker --out runs/options-scan-report --format json > /tmp/position-tracker.json
```

It writes `<run date> - Position Tracker.xlsx`: one row per open paper position, with the
purchase price, the IV at purchase and target IV saved when the position was recorded, and
the run date's price and IV. Like the report, it refuses to replace an existing day's file
and exits 2 naming `--overwrite`; pass it only when the user asked. Report the open
positions (`rows`), each row's `Notes`, and the positions whose earnings date is within two
sessions of the run date. This step only reads positions: never record, close or change one.

## Step 5a. Save the report in this repo

Move each JSON beside its workbook, then commit and push all four files. Take the date from
the JSON:

```bash
R=$(python3 -c "import json; print(json.load(open('/tmp/scan-report.json'))['run_date'])")
mv /tmp/scan-report.json "runs/options-scan-report/$R - Options Scanner.json"
mv /tmp/position-tracker.json "runs/options-scan-report/$R - Position Tracker.json"
git add runs/options-scan-report/
git commit -m "chore(reports): options scan-report $R"
git push
```

Never commit to `main`. On `main`, first `git switch reports/options-scan-report` (create it
from `main` with `git switch -c` the first time), commit there, push with
`git push -u origin reports/options-scan-report`, and tell the user. A run with non-default
flags gets a suffix naming them (`<R> - Options Scanner - no-cap-ceiling.xlsx` and its
`.json`). The hook
`.claude/hooks/scan-report-save.sh` reminds you if anything is left unsaved.

## Step 6. Summarize

Report, from the JSON:

- the run date (`run_date`) and the target date (`target_date`), and the releases on it;
- the rate: `rate.continuous`, its source `rate.source` and its date `rate.observed`;
- the number of rows (`coverage.rows`) and the excluded rows by reason
  (`coverage.excluded_by_reason`);
- the names on `Dividend` and on `Insufficient History` (rows whose `Exclude Reason` says so);
- events skipped as unconfirmed or session unknown, and universe exclusions, if any;
- from `/tmp/position-tracker.json` (before it is moved): the open positions, and those whose
  earnings date is within two sessions of the run date.

End with: "Research only: not investment advice. The target price holds the spot at the run
date's close and starts from the closing mid."

## Step 7. When the command fails

Map the exit code, and quote the command's own `error:` and `next:` lines rather than
paraphrasing them:

- **2, usage**: a non-session `--as-of`, a future date, or the day's file exists (pass
  `--overwrite` only if the user asks).
- **3, configuration**: the Massive key is missing. The user sets it with `sobres init` or
  `sobres config`; never set, write or print a key yourself.
- **4, provider**: every name failed at the provider. Wait 15 to 60 minutes and retry, or
  narrow the run with `--index` or `--tickers`.
- **5, data or rate**: no risk-free rate or no data; the message names the fix (a FRED key or
  `--risk-free`).

## Step 8. The 12:00 and 15:00 ET checks (0031)

The max in-the-money call is bought at the report's close (JSON `buy`: `candidate`, the entry
price, the take-profit and the stop) and exited at two checks a day. Run them at those times,
never as a substitute for the report:

```bash
sobres options check --at 12:00 --format json > /tmp/check-1200.json
sobres options check --at 15:00 --format json > /tmp/check-1500.json
```

In the report summary (Step 6), list the candidates: each row whose `buy.candidate` is true,
with its entry price, take-profit and stop. At both checks each open paper position under
`max-itm-call` is `hold`, `take_profit`, `stop_loss` or `time_exit`; older positions are
`not_managed`. Report every exit decision, and name each row labelled `stale` (its quote is
more than 15 minutes old, `age_min`). The check decides only: the owner records an entry or an
exit in sobres themselves, and places any trade themselves. A non-session day exits 0 and says
so.

## Daily automation

Run the commands themselves on a local scheduler, on weekdays, in New York time:

- the report after 16:30; the checks at 12:00 and at 15:00;
- macOS: `launchd` (a LaunchAgent with `StartCalendarInterval`) or `cron`;
- Linux: `cron` (`30 16 * * 1-5`, `0 12 * * 1-5` and `0 15 * * 1-5` in the New York time
  zone);
- Windows: Windows Task Scheduler, daily triggers at 12:00, 15:00 and 16:30 Eastern.

A cloud routine is out of scope (0021): it has no access to the local Massive key or the
local database, so the report must run on the machine that holds them.

## Guardrails

- Never place, record or close orders or positions; this skill runs only the commands above.
- Never send email. The owner attaches the workbooks by hand.
- Never edit settings, write or print a key, or delete a report.
- Never pass `--overwrite` unless the user asked for the day's file to be replaced.

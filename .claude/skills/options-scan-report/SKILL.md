---
name: options-scan-report
description: Run, check or summarize the daily pre-earnings options report (`sobres options scan-report`). It writes one CSV per trading day listing every universe company 11 sessions before its reaction session, with the bracketing calls priced today and projected to the last close before the print. Use when asked to run today's scan report, check that the report file is complete, or summarize its exclusions. Research only; it never trades and never changes settings.
---

# Daily pre-earnings options report

This skill runs `sobres options scan-report`, checks the file it wrote, and summarizes it.
The report is **research only**: not investment advice, no order, no position, no sizing.
Spec: `openspec/changes/0028-daily-earnings-report/`.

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
another directory only when the user names one. Keep the JSON beside the CSV.

```bash
sobres options scan-report --out runs/options-scan-report --format json > /tmp/scan-report.json
```

Add `--as-of YYYY-MM-DD` only when the user names a run date. Without it the run date is
the most recent NYSE session whose close has passed. Read the run date from the JSON
(`run_date`), never from the clock. It can take several minutes for `--index nasdaq100`.

## Step 4. When the day's file already exists

The command refuses to replace `<run date>-options-scan-report.csv` and exits 2 naming
`--overwrite`. Tell the user the file exists and stop. Only when the user asked to replace
it, run:

```bash
sobres options scan-report --out runs/options-scan-report --format json --overwrite > /tmp/scan-report.json
```

## Step 5. Verify the file

Check, and report any failure:

1. The file named in the JSON `file` field exists (read the JSON at `/tmp/scan-report.json`).
2. Its first two lines are the two header rows: line 1 starts with `,,,,,ATM ` and line 2
   starts with `Ticker,Market Cap,Last Closing Price` and ends with `Exclude Reason`.
3. The number of data rows (lines after the two headers) equals the number of `rows` in
   the JSON. An empty report has the two header rows only, and `empty` is true.
4. Every data row has 21 fields.

## Step 5a. Save the report in this repo

Move the JSON beside the CSV, then commit and push both. Take the date from the JSON:

```bash
R=$(python3 -c "import json; print(json.load(open('/tmp/scan-report.json'))['run_date'])")
mv /tmp/scan-report.json "runs/options-scan-report/$R-options-scan-report.json"
git add runs/options-scan-report/
git commit -m "chore(reports): options scan-report $R"
git push
```

Never commit to `main`. On `main`, first `git switch reports/options-scan-report` (create it
from `main` with `git switch -c` the first time), commit there, push with
`git push -u origin reports/options-scan-report`, and tell the user. A run with non-default
flags gets a suffix naming them (`-no-cap-ceiling`). The hook
`.claude/hooks/scan-report-save.sh` reminds you if anything is left unsaved.

## Step 6. Summarize

Report, from the JSON:

- the run date (`run_date`) and the target date (`target_date`), and the releases on it;
- the rate: `rate.continuous`, its source `rate.source` and its date `rate.observed`;
- the number of rows (`coverage.rows`) and the excluded rows by reason
  (`coverage.excluded_by_reason`);
- the names on `Dividend` and on `Insufficient History` (rows whose `Exclude Reason` says so);
- events skipped as unconfirmed or session unknown, and universe exclusions, if any.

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

## Daily automation

Run the command itself on a local scheduler after 16:30 New York time, on weekdays:

- macOS: `launchd` (a LaunchAgent with `StartCalendarInterval`) or `cron`;
- Linux: `cron` (`30 16 * * 1-5` in the New York time zone);
- Windows: Windows Task Scheduler, a daily trigger at 16:30 Eastern.

A cloud routine is out of scope (0021): it has no access to the local Massive key or the
local database, so the report must run on the machine that holds them.

## Guardrails

- Never place, record or close orders or positions; this skill runs only the commands above.
- Never edit settings, write or print a key, or delete a report.
- Never pass `--overwrite` unless the user asked for the day's file to be replaced.

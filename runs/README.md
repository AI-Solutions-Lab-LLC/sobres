# Analysis runs

One markdown report per sobres analysis run, kept next to the code that produced it so a
later run can be compared with an earlier one. Research only: nothing here is a trade.

## Naming

`YYYY-MM-DD-<command>-<scope>.md`, dated by the run's data cutoff, for example
`2026-10-05-options-scan-nasdaq-tech.md`. A second run of the same command and scope on the
same day adds `-2`.

## What each report records

- sobres version (`sobres --version`) and how it was installed
- the exact commands and every non-default parameter
- the result tables (universe counts, scan rows with status and reason)
- provider requests spent and wall time
- problems hit during the run, each linked to its issue or PR
- what to do next and when to run again

## Daily scan reports

`options-scan-report/` holds every `sobres options scan-report` sheet run from this repo: the
CSV in the owners' layout and its JSON, one pair per run date
(`<date>-options-scan-report.csv` and `.json`). Commit each run. Rule:
`.claude/rules/options-scan-report-storage.md`.

## Not here

- raw JSON or CSV output of other commands (it is large; regenerate it from the command line)
- API keys, account numbers or real position sizes

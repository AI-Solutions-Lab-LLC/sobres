---
name: backtest
description: Add, run and read back sobres backtests of named trading strategies (`sobres backtest`). Stores a strategy file under a name, replays it over past earnings seasons with deterministic, leakage-guarded fills, searches its parameters (grid, random or Optuna), and writes a statistical markdown report (p5 to p95 outcomes, expected profit, sample size and power, overfitting checks). Use when asked to backtest a strategy, test the current options strategy, find the best parameters, or check how many trades are enough. Research only; it never trades and never changes settings.
---

# Backtesting a named strategy

Spec: `openspec/changes/0030-backtesting-harness/`. Research only: no order, no position.

## Step 1. Pre-flight

```bash
sobres --version
sobres doctor
```

Stop on a failing line about Massive or yfinance and quote its fix. A search with
`--optimizer optuna` needs `pip install "sobres[backtest]"`; doctor lists it as an extra.

## Step 2. Name the strategy before testing it

Every run needs a stored name. The current strategy (the 0028 daily report trade) ships as
`strategies/bracket-call-v1.toml`. A new idea is a copy of that file with a new `name`,
its own `description`, and up to ten parameters, each with `as_is` (the value tested first)
and a search space.

```bash
sobres backtest strategy add strategies/bracket-call-v1.toml
sobres backtest strategy list
sobres backtest strategy show bracket-call-v1
```

An edited file under a stored name is refused; store it with `--new-version`.

## Step 3. Run it

Run from the sobres repo root so the report lands in `runs/backtest/`.

```bash
sobres backtest run bracket-call-v1 --start 2023-10-01 --index sp500 --out runs/backtest --format json > /tmp/backtest.json
```

The first run of a window downloads option quotes (one request per contract and session;
later runs read them from the cache). Expect about 30 requests per event. Use
`--max-events 50` for a quick look before a full run.

A search keeps the as-is set as trial 0 and never sees the held-out seasons:

```bash
sobres backtest run bracket-call-v1 --start 2023-10-01 --optimizer optuna --trials 200 --out runs/backtest
```

## Step 4. Read it back

Open the report path from the JSON (`report_path`). Summarize for the user, in this order:

1. The verdict line and every failing condition, word for word.
2. Baseline: resolved events, mean return on debit with its 95% interval and p-value,
   p25 / p50 / p75 / p95, expected profit per event, worst season.
3. Sample size: events needed for a 5% edge against events resolved. Say plainly when the
   run is underpowered.
4. For a search: the best trial's parameters, then the reality-check p, deflated Sharpe and
   PBO. A best trial that fails them is not an improvement; say so.

```bash
sobres backtest sample-size <run> --delta 0.02 0.05 0.10
sobres backtest trades <run> --trial 0
sobres backtest runs
```

## Step 5. Held-out seasons, once

Only after the user picks a trial:

```bash
sobres backtest holdout <run> --trial <n>
```

It opens once. `--reopen` stamps the run holdout-contaminated; never pass it without the
user asking.

## Step 6. Save the report where the owner reads it

Copy the markdown report to the vault root as
`jj-YYYY-MM-DD-sobres-backtest-<strategy>.md` (personal prefix), and commit the repo copy in
`runs/backtest/` with `chore(reports): backtest <strategy> <date>`.

## Never

- Never place an order or call any `trade` command.
- Never change settings or delete runs.
- Never present a search result as better without the overfitting checks.

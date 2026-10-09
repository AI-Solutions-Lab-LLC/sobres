# 0030 open questions for the owner

Each has a default the spec uses until answered.

| # | Question | Default in this spec |
|---|---|---|
| Q1 | How far back? "Last couple of years" gives 8 seasons; 12 seasons (3 years) gives 10 selection + 2 held out and more trades. | 36 months (`--start` default); D1 uses 2023-10-01. |
| Q2 | Should the daily `options scan` / `scan-report` default index move from `nasdaq100` to `sp500` now that sectors are open? It costs about 4x the requests. | Keep `nasdaq100` for the daily commands; backtests default to `sp500`. |
| Q3 | Is the as-is exit the session before the reaction session (0028 target date) or 0018's T-1 before release? They differ for AC releases. | 0028's: `exit_offset = 1` before the reaction session. |
| Q4 | Count a bracket event as one trade (debit-weighted) or each leg as a trade for the 500 to 1,000 target? | One event = one trade; legs reported separately. |
| Q5 | Which optimizer objective? | `mean_return_lcb` (10th percentile of the bootstrap mean). |
| Q6 | Trade dividend payers with realized P&L only (`dividend_policy=include`)? | As-is `exclude`, `include` is in the search space. |

# Backtest research reports

- [Latest strategy assessment: historical audit and budget-limited sample](2026-10-10-strategy-assessment.md)

Saved human-readable backtest evidence lives here, alongside authoritative SQLite records.
The harness stores completed and stopped retrospective runs here. See each report for its evidence limitations.

- [Report template](../../openspec/changes/0030-backtesting-harness/report-template.md)
- [Storage, sampling and monitoring contract](../../openspec/changes/0030-backtesting-harness/design.md)
- [Optimizer and engine ADR](../../openspec/changes/0030-backtesting-harness/adr-001-optimizer-and-engine.md)

Each run will use `YYYY-MM-DD--strategy-slug--vN--run-id/`, containing a run index,
`report-r001.md` (later revisions remain separate), `sample.md`, `trials.md`, retained
trade Markdown shards under `trades/`, and read-only `queries.sql` for database drill-down.
The renderer will add completed or stopped runs to this index with their strategy, window,
verdict, coverage and report links. Insufficient or unprofitable results belong here too.

A stopped run still saves collected results and the stopping reason. Reports identify
synthetic/retrospective data, unknown historical availability and exposed holdouts explicitly.
Do not commit API keys, credential-bearing URLs, private database files or licensed raw
vendor payloads. These files are research records, not trade recommendations.

<!-- backtest-runs:start -->
- [2026-10-10--bracket-call-v1--v2--2875cc792b60](2026-10-10--bracket-call-v1--v2--2875cc792b60/README.md)
- [2026-10-10--bracket-call-v1--v2--681d56ce9503](2026-10-10--bracket-call-v1--v2--681d56ce9503/README.md)
- [2026-10-10--bracket-call-v1--v2--bc1f6288e588](2026-10-10--bracket-call-v1--v2--bc1f6288e588/README.md)
- [2026-10-15--max-itm-call-v1--v1--9281900931ee](2026-10-15--max-itm-call-v1--v1--9281900931ee/README.md)
<!-- backtest-runs:end -->

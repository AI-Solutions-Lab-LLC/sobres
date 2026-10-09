# Backtest research reports

Saved human-readable backtest evidence lives here, alongside authoritative SQLite records.
The harness is currently **proposed**, so this directory contains no completed strategy runs.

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

# 0030 decisions and sensible defaults

Resolved during PR #193 review at the owner's request. These are implementation defaults,
not claims of measured profitability. Evidence: [research.md](research.md); tooling decision:
[ADR-001](adr-001-optimizer-and-engine.md). An explicit later owner change creates a new
experiment manifest before outcomes are examined.

| ID | Decision | Default and rationale |
|---|---|---|
| Q1 | Evaluation window | Last 12 complete calendar quarters, with up to 18 months of warm-up and last two quarters locked. This is an exploratory pilot; 21 quarters would be needed at the original 150-event/quarter, ICC .01 assumptions. Never silently extend dates or guarantee coverage. |
| Q2 | Daily index | Keep Nasdaq-100 for daily scan/report and S&P 500 for backtests. All sectors admitted. Actual request estimates replace the unsupported fixed 4x cost claim. |
| Q3 | Baseline exit | Precommitted close of reaction session minus one: before-open Oct 22 exits Oct 21; after-close Oct 21 also exits Oct 21. A newly observed stop cannot fill at that same close. |
| Q4 | Statistical unit | One earnings event, combining one contract per bracket leg with entry-fee-inclusive debit weighting. Legs never double the event count. |
| Q5 | Search objective | Keep `mean_return_lcb`, the 10th percentile of a common-draw season-bootstrap event mean, with >=200 events / >=10 complete quarters and no unresolved positions. Report portfolio comparisons too. This is a ranking heuristic, not significance. |
| Q6 | Dividends | Exclude in baseline and default search. Inclusion is an explicit sensitivity with realized quotes and available features only; no unsupported BS target, no claim that the existing provider has dividend-window IV. |
| Q7 | Optimizer | No search by default. Pre-generated 100-attempt random baseline, optional Optuna TPE (20 startup trials, sequential, no pruning). Benchmark before saying TPE is better. Never build TPE ourselves. |
| Q8 | Missing historical inputs | Strict mode fails/excludes honestly. Explicit retrospective mode is research with named biases. Do not treat today's `last_updated` as historical confirmation. |
| Q9 | Fill/cost assumptions | Ask in/bid out, $0.65 per contract-side fixed during ranking. Mid and adverse fills are labelled sensitivity reruns. |
| Q10 | Confidence from two quarters | Descriptive exploratory holdout only. Cluster inference unavailable below ten quarters; ten is a guard, not a statistical guarantee. Selection counts cannot establish holdout power. |
| Q11 | Holdout reuse | Transactional shared exposure records across experiments; renamed/revised runs cannot get a fresh clean label for overlapping outcomes. Explicit reopen marks contamination. |
| Q12 | Requests | Cache-aware dry-run; 1,000-request default hard ceiling including retries/pages/warm-up. Checkpoint on exhaustion; a larger budget must be explicit. |
| Q13 | Reproducibility | Stable analytical payload hash across identical runs; byte-identical Markdown for the same persisted report revision. Runtime IDs and timestamps are separate. |
| Q14 | Engine reuse | Extend existing 0018/0028 primitives first, subject to an eight-hour LEAN/Nautilus compatibility spike. No new execution framework without evidence it removes more code than its adapter adds. |

Still to measure, not unanswered product choices: entitled historical vintages, eligible event
counts, pilot sigma/ICC, optimizer quality on this workload, actual requests/CPU/storage and
external-engine adapter effort. The tasks specify how to measure each without opening holdout.

Additional owner-requested decisions:

| ID | Decision | Default and rationale |
|---|---|---|
| Q15 | Representative sample | Stratified probability sample of historical issuer-events by quarter × GICS × cap band, 150 candidates/quarter, two per nonempty cell when possible, seeded and frozen before quotes; inverse-probability weights and frame/observed coverage in every report. Target population is explicit. |
| Q16 | Markdown destination/template | `runs/backtest/YYYY-MM-DD--strategy--vN--run-id/`, checked-in report-template.md, immutable report revisions, sample/trial/trade appendices, read-only queries.sql and SQLite authoritative records. |
| Q17 | Stop early | Default baseline feasibility/futility monitoring after complete quarter batches; optional sequential evidence for one frozen unseen candidate using design 16's bounded betting process, shared alpha and minimum ten quarters. No repeated-bootstrap-p success rule or optimizer regime pruning. |
| Q18 | Actual as-is ramp gate | `min_ramp_points=none`; a zero threshold was not part of 0028's report eligibility and would exclude valid negative-ramp forecasts. |

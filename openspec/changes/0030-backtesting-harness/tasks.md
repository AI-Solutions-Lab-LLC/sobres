# Implementation tasks — 0030

Planning only: every box remains unchecked. Each numbered task is one coherent <=2-hour
implementation/test commit; if a spike finds more work, split the task before starting it.
Complete locally on one branch, then one PR closing a new implementation issue. No live
trade count, favorable P&L or statistical significance is required to complete the software.
Proof names below are planned tests/evidence, not assertions that those tests exist today.

## Wave A — capability and reuse decisions before expensive implementation

- [ ] A1. Verify planning merge ancestry and predecessor canonical spec targets; create implementation issue. Proof: planning/base manifest and strict validation; retain known archive dependency notes until resolved.
- [ ] A2. Audit historical earnings vintages/entitlements on a bounded sample with isolated storage. Proof: `tests/data/test_backtest_inputs.py::test_bh38_revised_only_events_excluded` and a redacted live capability report or explicit skip.
- [ ] A3. Audit historical frame, delistings, cap/sector versions and warm-up requirements. Proof: `test_bh39_warmup_not_outcomes`, `test_bh40_current_metadata_not_historical`, `test_bh61_historical_membership`.
- [ ] A4. Inventory reusable 0018/0028 functions and prepare two-event/two-leg hand-computed ledger. Proof: ADR reuse map with baseline expected fees/cash/marks.
- [ ] A5. LEAN local adapter spike, injected synthetic data only. Proof: BH67 compatibility artifact with ledger/timing/storage/runtime observations.
- [ ] A6. Pinned stable Nautilus adapter spike on same data. Proof: BH67 artifact includes missing exit/early close/platform support or explicit incompatibility.
- [ ] A7. Compare spike results; update ADR and choose narrow replay adapter. Proof: contract parity and estimated maintenance tradeoff, total A4–A7 <=8 h.
- [ ] A8. Verify/implement #179 quote-cache reuse. Proof: `tests/data/test_massive_quote_cache.py::test_second_run_makes_no_quote_requests` with missingness/version fidelity.

## Wave B — population, sampling and compatibility

- [ ] B1. All-sector core default and explicit filters. Proof: BH1 fixture sector admission and unchanged cap/US gates.
- [ ] B2. Deprecated flags and semantic default tests. Proof: BH2 warnings, explicit-filter precedence, BH3 registry/core behavior; allow valid Information Technology labels.
- [ ] B3. Help/README/scan skill and generated API/client parity. Proof: registry parity suite, unchanged frozen historical manifests.
- [ ] B4. Historical candidate-frame types and canonical stable IDs. Proof: BH61 delisted/changed-sector fixtures.
- [ ] B5. Stratified allocation and seeded draw. Proof: BH59 (100,50,10)->(11,6,3), row-order independence; BH63 budget refusal.
- [ ] B6. Selection probabilities, weights and immutable sample manifest. Proof: BH60 outcome perturbation and no missing-data replacement.
- [ ] B7. Weighted moments/quantiles/effective n. Proof: BH62 weighted 1/6 versus unweighted .20; weighted CDF and variance known answers.
- [ ] B8. Coverage and representation diagnostics by quarter/sector/cap/issuer. Proof: BH63 empty cells and >10-point marginal loss; no false whole-market claim.

## Wave C — storage and experiment integrity

- [ ] C1. Allocate next unused migration; strategy/run/trial/trade tables and constraints. Proof: migration preservation and BH4 repository round trip.
- [ ] C2. Four repository protocols and typed records; include defined SQL columns from template. Proof: shared conformance for nullable metrics/typed params/unique version and attempt keys.
- [ ] C3. Retained input snapshots and revision references. Proof: BH56 cache clear/provider revision preserves replay; retention exception explicitly flagged.
- [ ] C4. Daily cash/positions and report revision/companion records. Proof: persistent risk inputs and BH57 repair from committed state.
- [ ] C5. Holdout reservation and shared exposure matching. Proof: BH53 rename/new hash/overlapping intervals do not reset exposure.
- [ ] C6. Concurrent reservation and crash recovery. Proof: BH54 at most one winner; exposed outcomes never rolled back to clean.
- [ ] C7. WAL-safe backup/restore and cache-clear conformance. Proof: BH5 keeps snapshots, ledgers, reports and exposures with open connections.
- [ ] C8. Reduced trade retention after ranking. Proof: BH66 baseline/winner/holdout retained; all attempt/matrix summaries survive.

## Wave D — baseline and execution

- [ ] D1. TOML/parser/version lifecycle and built-in dispatch. Proof: BH6 limit, BH7 hash, BH31 unknown name, BH32 immutable new version; no code execution.
- [ ] D2. Strict point-in-time view. Proof: BH8 future-read error and BH9 hypothesis perturbations; SR27 later build join excluded.
- [ ] D3. Fixed contract/quote entry checks. Proof: BH10 next-close fill and BH44 atomic bracket/staleness/size/contract reasons.
- [ ] D4. Precommitted versus triggered exits. Proof: BH41 stop first observed Oct 12 fills no earlier than Oct 13; schedule retains Oct 21.
- [ ] D5. Missing exits, revisions and corporate-action breach accounting. Proof: BH42 full-debit-loss bound, no substituted post-release execution.
- [ ] D6. Bracket baseline and fee-inclusive aggregation. Proof: BH11 hand ledger, BH13 BO/AC dates, BH14 debit weighting and BH43 no extra ramp threshold.
- [ ] D7. Frozen BS calibration adapter. Proof: BH45 same-contract target-date mid even when trade exits early; unsupported dividends unavailable.
- [ ] D8. Reuse cash/sizing/daily marks. Proof: idle cash/unaffordable candidates/daily drawdown known answers and no survey-weight cash scaling.
- [ ] D9. Legacy strategy adapter. Proof: BH15 unchanged original command/strategy ledger semantics; document 0030 trigger-delay difference.
- [ ] D10. Equity adapter. Proof: BH16 10 shares 100->110 produces $100 / .10, with no options assumptions.
- [ ] D11. Canonical analysis serialization. Proof: BH12 analytical hashes match across independent IDs/log levels; runtime metadata separated.

## Wave E — statistics, split integrity and optimizers

- [ ] E1. Descriptive distributions and NULL reasons. Proof: BH17 type-7 quantiles, BH18 Wilson reference, BH52 empty/constant/zero denominator.
- [ ] E2. Whole-quarter bootstrap and common draws. Proof: BH19 seeded centered p and BH46 few-quarter guard, retained within-quarter dependence.
- [ ] E3. Power/ICC/unequal clusters and sampling-weight sensitivity. Proof: BH20 1,212/3,018, BH21 ICC fixture and BH47 DE=2.24.
- [ ] E4. Search-domain interval envelope and purge manifests. Proof: BH55 max-horizon crossing and early-close/DST calendar boundaries.
- [ ] E5. Aligned portfolio matrix and reality-check adapter. Proof: BH48 abstention cash versus unresolved bound, no favorable intersection.
- [ ] E6. DSR formula/conventions. Proof: BH22 independent published example, unavailable small/degenerate samples.
- [ ] E7. CSCV/PBO and invalid partition accounting. Proof: BH23 enumerated .5 matrix, stable ties, guard for insufficient valid partitions.
- [ ] E8. Minimal grid/random candidate enumerators and owned ask/tell state. Proof: BH24 baseline first, BH50 budget/duplicates/fixed costs, BH51 grid cardinality.
- [ ] E9. Optuna adapter and pinned-major optional extra/doctor. Proof: BH28 same seed/data/version -> same ordered trials; BH29 absent extra -> actionable exit 3.
- [ ] E10. Objectives/eligibility and adaptive diagnostic labels. Proof: BH49 descriptive adaptive diagnostics and BH25 no holdout input into search/pilot estimates.
- [ ] E11. Conditional variant validation and cost/dividend sensitivities. Proof: invalid `include` + `bs_target`, fixed-cost ranking, no sensitivity changes to winner.
- [ ] E12. Freeze winner and open holdout once. Proof: BH35 reopen stamping, BH53 exposure across runs and all unavailable evidence conditions named (BH27).

## Wave F — monitoring and budgeted collection

- [ ] F1. Cache-aware dry-run request/storage/CPU estimate. Proof: BH30 estimate before bulk requests, snapshot union restricted to sampled events.
- [ ] F2. Quarter-batch loader and shared hard request budget. Proof: BH58 pagination/retries/warm-up counted and no provider calls inside optimization.
- [ ] F3. Progress callback and transactional checkpoint. Proof: quarter/count/request updates on stderr/API, JSON stdout unchanged; deterministic resume without double reads.
- [ ] F4. Default feasibility/futility monitor. Proof: BH68 impossible event target stops remaining requests and writes partial report.
- [ ] F5. Bounded endpoint and betting-process math. Proof: BH69 independent rational known answer, corner nonnegativity, log-space versus exact products.
- [ ] F6. Sequential eligibility, error-family ledger and boundaries. Proof: BH70 prerequisite refusal/success, BH71 no ordinary-p peeking or partial-trial ranking.
- [ ] F7. Monitor recovery and conflict. Proof: BH72 restored maxima/alpha/exposures and no duplicate quarter accounting.

## Wave G — commands, readable records and release

- [ ] G1. Strategy commands and persisted version defaults. Proof: BH31/BH32 CLI usage errors, idempotent file add, retired run refusal.
- [ ] G2. Run/report/runs/trades typed registry commands. Proof: BH33 stored end-to-end fixture, BH34/BH26 saved-revision byte equality.
- [ ] G3. Sample-size and holdout adapters. Proof: BH36 selected pilot only, no silent new pilot fetch, exposure reservation before outcomes.
- [ ] G4. Render report-template.md sections/units/statuses. Proof: BH26 no placeholders; raw/weighted metrics and monitoring history represented.
- [ ] G5. Markdown run bundle/index/sharding and artifact repair. Proof: BH57/BH64 same-day collision safety and BH66 >500-row shards preserve records.
- [ ] G6. SQL drill-down artifact. Proof: BH65 actual migrated-database SELECTs match report run/trial/trade counts; no mutation SQL or secrets.
- [ ] G7. Backtest skill and AGENTS pointer. Proof: BH37 registry commands exist; configured vault copy or local link, no guessed destination.
- [ ] G8. API/UI/generated client parity and sampling/monitor flag validation. Proof: existing registry invariant suite and HTTP no-secret tests.
- [ ] G9. Bounded real baseline pilot and sampling audit. Proof: committed report bundle with coverage/result or explicit data insufficiency; no arbitrary 500-event completion gate.
- [ ] G10. Five-seed equal-budget random/TPE selection benchmark. Proof: all attempts and stability/runtime comparisons recorded, no holdout sampler selection.
- [ ] G11. Optional one-time frozen holdout/legacy comparison. Proof: same sampled frame, honest insufficient-quarter/contamination labels; no required success claim.
- [ ] G12. README/CHANGELOG/minor version and installation verification. Proof: full offline suite >=90%, lint/format/mypy, distribution and base-wheel checks; one implementation PR.

The estimate in research.md includes investigation/verification uncertainty; not every task
must consume two hours. Live vendor access and data acquisition are external dependencies,
not reasons to fake a passing result. No Wave G task is complete in this planning PR.

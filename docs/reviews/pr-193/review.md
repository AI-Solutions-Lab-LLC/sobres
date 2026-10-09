# PR #193 — OpenSpec backtesting review and amendments

Recommendation: **approve the revised planning scope**, with implementation and real-data
feasibility still unproved. The original spec needed changes before implementation.

Repository: AI-Solutions-Lab-LLC/sobres. Original reviewed head:
`a23a5ae002397c4e429536643b39511230343891`. Base and merge base:
`a30bf8aa356909e7fb963a89ff695a51fe671609` (`main`). Seven original changed files, all under
`openspec/changes/0030-backtesting-harness/`; no runtime code changes. No stacked branch,
existing review, comment or unresolved review thread at the review snapshot. Remote head
was rechecked before publication. This report is included in the amendment commit atop that
head; `git log -1 -- docs/reviews/pr-193/review.md` identifies its exact revision.

The user's original working tree was left intact; review/install/checks used an isolated
clone and temporary config/database paths. Changes are limited to the proposal/design/tasks,
spec deltas, decision/evidence/template documents, this report and the backtest output index.

## Prioritized findings in the original head

Line references below are to the **original** reviewed head, not the rewritten design.
Each is addressed by the amended contract; none is claimed fixed in shipped runtime code.

| Priority | Original location | Trigger, impact and correction |
|---|---|---|
| P1 | design.md:69–75 | Current cap/sector/index observations are admitted while the view promises to reject all post-cutoff input. Revised earnings can likewise leave no historically known events. Require a historical capability/frame gate, honest strict exclusions and explicit retrospective mode; BH38–40/61. |
| P1 | design.md:128–132,184–190 | Two test seasons plus many bootstrap draws could satisfy a positive-confidence verdict. Event count does not solve a two-cluster inference problem. Disable unsupported inference, separate holdout power, identify engineering thresholds and adaptive-search limitations; BH46–49. |
| P1 | design.md:184–186,246–250 | A once-per-run flag lets renamed or newly created runs reopen the same outcomes; concurrent/crashed openings are undefined. Freeze/reserve experiments, match overlapping outcomes across runs and persist exposure; BH53–55. |
| P1 | design.md:86–91 | A stop observed at the close can conflict with the 'fill strictly after decision' rule; scheduled exits and trigger decisions were not distinguished. Preserve prior scheduled orders and delay observed triggers; retain missing-exit loss exposure; BH41–45. |
| P1 | design.md:110–111,174–183 | Cost assumptions could be suggested to TPE; the reused sweep drops missing cells and evaluates a fixed candidate set, not adaptive selection. Fix fills/costs, align portfolio calendars, distinguish failures from abstentions, mark adaptive diagnostics descriptive; BH48–51. |
| P2 | design.md:106 | `min_ramp_points=0` silently changes the claimed as-is daily-report baseline, which can contain negative ramps with positive target IV. Use `none` and preserve zero as a separate trial; BH43. |
| P2 | proposal.md:91–92; design.md:220,246 | Independent runs cannot have identical report bytes while embedding new IDs/timestamps. Separate analytical hashes from runtime metadata; make saved-revision regeneration exact and retain real inputs, not just hashes; BH12/26/56–57. |
| P2 | tasks.md:76–83 | Mandatory 500 events and widening until a power target is met confuse data feasibility with software completion. Replace with a measured pilot/coverage gate, declared budgets and honest insufficiency; BH38/58. |
| P2 | design.md:290–293 | A source-string ban rejects valid technology filters and benchmark labels. Use semantic default/CLI/API tests and preserve explicit filter precedence; BH1–3. |

Additional owner-requested scope now specified: representative historical stratified sampling
(BH59–63), durable Markdown template/run bundles and SQL drill-down (BH64–66), a maintained
optimizer/engine ADR and reuse spike (BH67), and sequential monitoring/early stopping with
explicit hypotheses and error budgets (BH68–72). These were missing capabilities, not bugs
in an implemented harness.

## Decisions now concrete

- Optuna is the recommended optional adaptive optimizer; no bespoke Bayesian optimizer.
  The original skopt upstream is archived; a continuation fork exists but its observed
  maintenance is weaker. LEAN and Nautilus are credible options engines and get a bounded
  compatibility spike rather than blanket rejection. Details and dated sources:
  [ADR-001](../../../openspec/changes/0030-backtesting-harness/adr-001-optimizer-and-engine.md).
- Default pilot is 12 complete quarters, with 10 selection/2 exploratory holdout, plus
  separately counted warm-up. No promise that thousands of events or sufficient historical
  vintages exist. At the original assumptions, roughly 3,018 events / 21 quarters are needed.
- Draw 150 candidate events/quarter across quarter/sector/cap strata, using historical
  membership, seeded immutable IDs and inverse inclusion weights. Report missingness and
  frame-versus-observed coverage; never imply a sampled S&P 500 cap-band cohort represents
  every stock. More optimizer attempts do not create new observations.
- Register the baseline, run it, compare 100-attempt random search with optional equal-budget
  TPE, freeze a winner, then open one tracked holdout. Search costs/fees stay fixed.
- Save SQLite records **and** a versioned Markdown bundle under `runs/backtest/`, following
  the [template](../../../openspec/changes/0030-backtesting-harness/report-template.md).
  Each run gets sample/trials/trade appendices and read-only bound SQL queries.
- Default collection can stop for budget/capability/feasibility/futility. Optional early
  success uses a predeclared bounded-quarter e-process for one frozen unseen candidate,
  not repeated bootstrap p-values. State conditional nulls, capped endpoint and limitations;
  partial optimizer trials do not rank as complete results.
- Planning estimate including requested sampling/artifacts/monitoring: 100–158 engineer-hours,
  about 120–190 with contingency. These are judgment estimates; runtime, request cost and
  data access must be measured. [Evidence and calculations](../../../openspec/changes/0030-backtesting-harness/research.md).

## Contract and evidence traceability

All new harness behavior remains **proposed/deferred**. Named planned tests in tasks.md are
acceptance targets, not evidence of implementation.

| Contract/scenarios | Existing or intended implementation | Proof and observed status |
|---|---|---|
| Historical inputs BH8–10,38–40 | Existing `data/options/massive.py`, `events.py`; planned view/loader | **Verified source issue:** `last_updated` maps to availability; actual historical entitlement **untested**. |
| Baseline timing/aggregation BH13–14,41–45 | Existing calendar/scan_report/pricing/ledger; new strategy adapter | **Verified source semantics**, reviewed 0028 definitions; new causal harness **deferred**. |
| Power BH20,47 | Planned `backtest_lab/power.py` | **Verified independently:** 1,212/3,018, unequal-size DE=2.24; runtime implementation **deferred**. |
| Distribution BH17,46,48,52 | numpy/scipy, existing block_indices; new stats/overfit adapters | Type-7 examples **verified numerically**; guards/whole-quarter resampling **deferred**. |
| Optimizer BH24–25,28–29,49–51 | Planned owned adapter/Optuna extra | Maintainer/docs facts **verified**; workload superiority and integration **untested**. |
| Holdout BH35,53–55 | Planned repository exposure records | Contract amended; race/crash/reopen behavior **deferred**. |
| Sampling BH59–63 | Planned historical frame/sampler | Allocation/weight arithmetic **verified independently**; historical coverage **untested**. |
| Saved reports BH12,26,56–57,64–66 | Template and output folder exist; renderer/storage planned | Template/index **verified artifacts**; SQL against future migration **deferred**, not called passing. |
| Engine reuse BH67 | Existing code inventory; LEAN/Nautilus spike planned | Source/docs due diligence **verified**; actual external-engine parity **untested**. |
| Early stopping BH68–72 | Planned monitor/checkpoint adapter | First-step rational value and nonnegative factors **verified independently**; streaming implementation and simulations **deferred**. |
| Universe BH1–3/SR28 | Existing core/options/universe and CLI models | Existing technology default **verified**; all-sector behavior is still a proposed change. |

Inherited dependency: accepted `openspec/specs/` targets for 0018/0028 are absent. The original
and amended strict validation both pass but report two INFO archive blockers for MODIFIED
`earnings-options` / `options-scan-report`. The plan now makes reconciliation a prerequisite;
this review does not pretend canonical archive targets were created. No task boxes are marked
complete. Existing 0018/0028 specs and code are unchanged between the PR base and original head.

## Checks and limits

Platform: macOS, Python 3.12.13, sobres 2.5.0. OpenSpec 1.13.0, pytest 9.1.1,
Ruff 0.16.10, mypy 2.4.0. Dependencies installed fresh in isolated venvs.

| Check | Observed result |
|---|---|
| `openspec validate 0030-backtesting-harness --strict`, telemetry disabled | Pass before/after amendments, same two inherited INFO archive notes |
| Full offline suite with branch coverage floor 90% | **1,942 passed, 2 skipped, 13 deselected; 95.07% coverage** (284 s) |
| Architecture/invariants after spec additions | **408 passed**, expected warning for unimplemented proposed scenarios |
| Ruff lint / format | Pass; 278 source files already formatted |
| mypy | Pass; 124 source files |
| Wheel/sdist build and `twine check --strict` | Pass |
| Fresh base-wheel install, no extras | Import/version, offline init/doctor completed in isolated state; live checks skipped offline |
| `sobres backtest --help` | Expected exit 2: no such command, confirming spec-only scope |
| Independent calculations | Power, unequal clusters, quantiles, weighted mean, grid count, sequential first-step rational value/bounds pass |
| `git diff --check` | Pass |
| Original-head GitHub checks at final pre-push snapshot | All successful |

No Python files were edited. No real-data backtest, paid provider download, subscription
change or engine adoption was performed. Live coverage, Optuna performance, migrated SQL,
new runtime behavior and frontend/container execution are untested here. Existing offline
success does not prove any new scenario. Network-marked tests were deselected; this alone
does not prove that every existing unmarked test prohibits networking. The base-wheel build
does not include a freshly built frontend bundle; UI packaging was unchanged and not the
subject of this documentation amendment.

## Reproduce and inspect safely

Check out the amendment commit in a separate clone; use its SHA from the PR rather than the
original head if reviewing these improvements:

```bash
gh pr checkout 193 --repo AI-Solutions-Lab-LLC/sobres
git rev-parse HEAD
OPENSPEC_TELEMETRY=0 openspec validate 0030-backtesting-harness --strict
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e '.[dev]'
.venv/bin/pytest -m 'not network' --cov --cov-report=term-missing --cov-fail-under=90
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy
```

Expected: strict validation succeeds with the two predecessor-target INFO notes; current
runtime tests pass. Read the linked template and `runs/backtest/README.md`; they describe
future saved output, not a fabricated strategy result. Run `sobres backtest --help` only to
confirm current exit 2. After implementation, Wave G supplies the fixture/live CLI paths;
use a temporary `SOBRES_CONFIG_FILE` and `SOBRES_DB_URL`, dummy credentials for fixtures,
and separately authorized bounded live data for a real pilot. Never interpret the proposed
commands in the proposal as already available.

Publishing authorization: the owner explicitly requested commit, push and a PR comment.
The exact posted comment is saved alongside this review in `comment.md`; no merge or release
is part of this work.

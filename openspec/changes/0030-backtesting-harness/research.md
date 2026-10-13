# Evidence, numerical checks and delivery estimates

Reviewed 2026-10-08 (Los Angeles) for PR #193. Source observations are distinct from proposed
engineering defaults. No real strategy performance or historical entitlement was measured.

## Data feasibility

[Massive historical option quotes](https://www.massive.com/docs/rest/options/trades-quotes/quotes)
document bid/ask, sizes and SIP timestamps, with quote history beginning March 7, 2022 and
plan-specific access. That supports observed quote replay in principle, not a guarantee of
coverage for this account, every strike, or the three-event warm-up. Older trade/bar history
is not equivalent to historical NBBO. Preserve source timestamps and budget tick aggregation.

[Massive earnings documentation](https://www.massive.com/docs/rest/partners/benzinga/earnings)
defines `last_updated` as the record update time. The existing adapter maps that to
`available_at` (`src/sobres/data/options/massive.py`, reviewed head a23a5ae). The local 0028
design section 11 reports revised-only records and a later build-time join for daily reports.
Neither proves a calendar was known before a historical entry. The first implementation
milestone must measure old-vintage coverage; no bigger optimizer fixes missing vintages.

## Sampling rather than collecting every option chain

[Statistics Canada's probability sampling guidance](https://www150.statcan.gc.ca/n1/edu/power-pouvoir/ch13/prob/5214899-eng.htm)
supports stratification to represent population subgroups.
[Its weighting guidance](https://www150.statcan.gc.ca/n1/edu/power-pouvoir/ch6/5214809-eng.htm)
defines design weight as inverse inclusion probability. This motivates, but does not uniquely
determine, our quarter/sector/cap strata and minimum-per-cell allocation. Those are proposed
engineering defaults, selected for this strategy's universe and request budget.

[Census nonsampling-error standards](https://www.census.gov/about/policies/quality/standards/standardd3.html)
explain why response/coverage must be measured separately. Financial data gaps are analogous
to missing responses: drawing a balanced sample does not make delisted/missing-quote names
ignorable. Preserve nonresponse counts and do not replace difficult names or assume weights
correct historical survivorship. Claim representation of the declared available frame only.

Independent allocation check: strata N=(100,50,10), budget 20. Seed two per cell, leaving
14 allocations over remaining sizes (98,48,8). Proportional quotas are
(8.9091,4.3636,.7273); floors plus largest remainders yield extras (9,4,1), final n=(11,6,3).
Weights are (100/11,50/6,10/3). Two observations with returns .10/.30 and weights 2/1 have
weighted mean 1/6 versus unweighted .20. This is a hand-computed fixture, not live evidence.

## Dependence, power and inference

[Cameron and Miller's cluster-inference guide](https://cameron.econ.ucdavis.edu/research/Cameron_Miller_JHR_2015.pdf)
describes the danger of few clusters and correlated observations. Thousands of events in
two quarters do not yield thousands of independent quarter shocks. Our ten-quarter floor
is a declared guard, not a universal safe threshold or a number established by that paper.
Quarter bootstrap sensitivity and issuer concentration remain necessary even above it.

Independent standard-library normal-quantile calculation:

```text
z = Phi^-1(.95) + Phi^-1(.80) = 2.4864748605
n_iid = (z * .70 / .05)^2 = 1211.7812175
```

| ICC assumption | DE at 150 events/quarter | Rounded required events | Quarters at that assumed rate |
|---|---:|---:|---:|
| 0 | 1.000 | 1,212 | 9 |
| .005 | 1.745 | 2,115 | 15 |
| .01 | 2.490 | 3,018 | 21 |
| .02 | 3.980 | 4,823 | 33 |

These assume equal quarter sizes; use `sum(m_g^2)/sum(m_g)` otherwise. They ignore extra
selection multiplicity and are planning approximations. Stratified sampling draws 150
*candidates*, so the achieved resolved rate will usually be lower. Required holdout evidence
is assessed separately. Estimates of sigma/ICC must come from baseline selection data.

[DSR](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf) and
[PBO](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf) address specific selection and
overfitting diagnostics. They do not justify treating a two-quarter test or a TPE-selected
candidate matrix as automatically validated. Our distinction between fixed-candidate
statistics and calibration of an adaptive search follows from what data selects the trials;
full search-within-resampling calibration is not implemented by merely rescoring the winner.

## Sequential monitoring

[Howard et al., time-uniform bounds](https://arxiv.org/abs/1808.03204) and
[Waudby-Smith and Ramdas, bounded-mean betting](https://arxiv.org/abs/2010.09686) provide the
basis for repeated-look-valid procedures under stated assumptions. Design 16 uses a small
explicit mixture of nonnegative betting processes, not repeated ordinary p-value tests.
The factors' conditional expectation proof is written in the design so the implemented
formula and its null can be independently checked. The chosen cap, bets, ten-quarter minimum
and .025/.025 error split are product decisions, not a claim that those papers prescribe them.

Monitoring uses capped quarterly sleeve return, not the event-return endpoint in the power
table. Futility of a capped endpoint cannot establish that uncapped expected profit is below
target. The fixed strategy, filtration, bounded observations and exposure/error ledger are
required; without them display progress and budget feasibility only. Savings depend on a
boundary being reached before the planned horizon, so no fixed speedup is promised.

## Optimizer and engine

[ADR-001](adr-001-optimizer-and-engine.md) records dated maintenance/adoption evidence,
licenses, fit, reuse map and the bounded external-engine spike. Optuna is the recommended
optional implementation, not a proven universal best search. Benchmark against random on
selection data. Original grid arithmetic: 4×10×3×2×3×4×3×11×3×2 = **570,240**. Fixed fill,
fixed dividend exclusion and twelve ramp choices including `none` give **103,680** before
cross-parameter validity checks. A 100-attempt search is intentionally a budgeted sample.

## Request and storage estimates

For 1,500 sampled two-leg events, entry/exit quotes alone are
1,500×2 legs×2 sessions = **6,000 contract/session lookups** before cache reuse. Quote reads
at cutoff, prior ramps, daily marks/stops, contracts, retries and pages add cost. The 150
candidate/quarter default therefore does not fit a 1,000-call budget without caching or
partial collection. Dry-run prints that fact and the user can explicitly set a larger cap.
A narrow pilot is preferable to silently blowing through it.

At 100 attempts and 1,500 two-leg events, the upper simple trade-row estimate is 300,000,
plus per-session portfolio records, snapshots and failed/abstained event accounting. At
an illustrative 1–2 KB per normalized trade row this is 0.3–0.6 GB before indexes/snapshots;
this is a sizing assumption, not a database measurement. Markdown trades are sharded at
500 rows; `--keep-trades best` reduces detail while keeping trial history and diagnostics.
Measure actual bytes/row and quote snapshot storage in the capability pilot.

## Delivery estimate and exit gates

Planning estimate for one engineer familiar with this repository, including tests/review;
not measured throughput. Work items are decomposed into <=2-hour commits in tasks.md and
stay in one implementation PR. Sampling, durable artifacts and sequential monitoring are
included, rather than hidden as follow-up scope.

| Work package | Estimate | Exit proof |
|---|---:|---|
| Capability pilot and historical frame audit | 6–10 h | Honest data/coverage decision and bounded request estimate |
| Existing-code / LEAN / Nautilus reuse spike | 8 h cap | Comparable fixture report and ADR update |
| All-sector compatibility, sampling and weighted reporting primitives | 14–22 h | Historical/stratified known answers, registry defaults |
| Causal replay / baseline / legacy and equity adapters | 14–22 h | Fee/timing/missing-exit/equity known answers |
| Repositories, snapshots, exposure locks, migrations | 14–22 h | Conformance, crash/race/cache-clear/backup tests |
| Statistics, power, diagnostics and search adapters | 18–28 h | Independent math fixtures and deterministic search |
| Monitoring and early-stop checkpoints | 8–14 h | Betting-process known answers, error budget and stop/resume cases |
| CLI/API, Markdown bundle/template/SQL and skill | 12–20 h | End-to-end offline report regeneration and SQL counts |
| Live pilot, benchmark, release verification | 6–12 h | Measured report or truthful insufficiency result |
| **Total before contingency** | **100–158 h** | **About 13–20 eight-hour engineering days** |

Allow roughly 20% contingency (120–190 h total) for data/adapter surprises; acquiring missing
historical vintages may block the real study independently of engineering time. The default
12-quarter pilot cannot be promised to attain the power target. Gate expensive engineering
and downloads on the early capability result. Do not widen until significant or require a
profitable backtest to finish the harness.

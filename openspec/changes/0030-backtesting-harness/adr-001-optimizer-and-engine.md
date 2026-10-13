# ADR-001: reuse Optuna and existing replay primitives; evaluate engines before expanding them

Status: proposed decision for OpenSpec 0030. Date: 2026-10-08 (Los Angeles).
Context: [PR #193](https://github.com/AI-Solutions-Lab-LLC/sobres/pull/193), owner's request
to verify maintenance, adoption and build-versus-reuse. This ADR changes the plan; it does
not claim an engine integration or a live optimizer benchmark has been completed.

## Decision

Use **Optuna TPE** as the optional adaptive optimizer behind a thin owned ask/tell adapter.
Do not build a Bayesian optimizer. Retain a no-search baseline and tiny numpy/itertools
random/grid reference implementations without a heavy base dependency. They enumerate
candidates, not new optimization research. Optuna RandomSampler/GridSampler are also reusable
inside the optional adapter if they satisfy the same frozen-candidate and uniqueness contract.

For simulation, first reuse **sobres' existing 0018/0028 math and ledgers**, not a new general
trading engine. Time-box a LEAN/Nautilus fit spike to eight hours before committing to new
execution machinery. LEAN is the first external candidate because its documented US equity
options handling matches this asset class. Nautilus is the second, particularly if future
requirements need quote-level execution. Adopt an adapter only if the spike demonstrates a
net reduction in maintained code and preserves the contract below. This is a reversible
architecture decision, not a blanket assertion that external engines cannot handle options.

Search, execution and statistical validation are separate responsibilities. An optimizer
can maximize a biased backtest more efficiently; none of these tools supplies missing
historical earnings vintages or makes two test quarters statistically independent evidence.

## Requirements that drive the choice

- Python 3.11–3.13/local CLI integration; optional heavy dependencies and no hosted service.
- Mixed categorical, integer and stepped parameters; causal replay of specific option IDs.
- Ask/bid execution, fees, quotes/availability timestamps, missing exits and portfolio marks.
- Seeded sequential search, explicit budget, immutable attempts and baseline trial zero.
- Owned SQLite repositories and registry-derived CLI/API/UI; no second mandatory datastore.
- Point-in-time earnings decisions, purged quarter splits, shared holdout exposure tracking.
- Recent maintainer activity, documented APIs and visible community use. Stars are only a
  rough adoption signal, not downloads, security evidence or a support guarantee.

## Maintenance and adoption snapshot

Checked against GitHub repository/release APIs on 2026-10-08/09 UTC. Dates below are UTC.
Recheck at implementation; tags, activity and licenses apply to the reviewed revision.

| Project | Evidence observed | License reported / source | Fit and decision |
|---|---|---|---|
| [Optuna](https://github.com/optuna/optuna) | Not archived; pushed Oct 8, 2026; ~14.9k stars; [v5.0.0 Sep 7, 2026](https://github.com/optuna/optuna/releases/tag/v5.0.0) | MIT | Selected adaptive optimizer. Mixed domains, ask/tell, seeded TPE and explicit sampler controls. |
| [Original scikit-optimize](https://github.com/scikit-optimize/scikit-optimize) | Archived Feb 28, 2024; last push Feb 23, 2024; ~2.8k stars | BSD-3-Clause | Do not select the archived upstream for a new dependency. |
| [holgern/scikit-optimize](https://github.com/holgern/scikit-optimize) | Not archived; observed last push Jun 4, 2024; ~24 stars; [0.10.2 Jun 4, 2024](https://github.com/holgern/scikit-optimize/releases/tag/v0.10.2) | BSD-3-Clause | A continuation exists. Evidence checked here is weaker than Optuna's recent maintenance; do not claim every fork is abandoned. |
| [SAMBO](https://github.com/sambo-optimization/sambo) | Not archived; pushed Jul 10, 2025; ~32 stars; latest-release API returned 404 | AGPL-3.0 | Real alternative with ask/tell and use in Backtesting.py, but smaller observed ecosystem; no demonstrated workload advantage. |
| [LEAN](https://github.com/QuantConnect/Lean) | Not archived; pushed Oct 8, 2026; ~21.9k stars; [default-branch commit Oct 6](https://github.com/QuantConnect/Lean/commit/80e7843f645673bcbeaab963049f76f20f6785e1) | Apache-2.0 | Strong external options-engine candidate. Runtime/data adapters and account/data-download paths need a local integration spike. |
| [NautilusTrader](https://github.com/nautechsystems/nautilus_trader) | Not archived; pushed Oct 8, 2026; ~29.7k stars; [v1.231.0 Aug 2](https://github.com/nautechsystems/nautilus_trader/releases/tag/v1.231.0) | LGPL-3.0 | Maintained quote-driven engine; verify pinned stable version, Python wheels and US equity option conventions rather than inferring from latest crypto-options examples. |
| [VectorBT](https://github.com/polakowo/vectorbt) | Not archived; pushed Sep 26, 2026; ~9.3k stars; [v1.1.1 Sep 26](https://github.com/polakowo/vectorbt/releases/tag/v1.1.1) | Current [LICENSE.md](https://github.com/polakowo/vectorbt/blob/master/LICENSE.md) contains Apache-2.0; API classifier was NOASSERTION | Useful for array-based research; temporal earnings-version and contract-lifecycle adapters would still be ours. Not selected as the canonical engine. |
| [Backtesting.py](https://github.com/kernc/backtesting.py) | Not archived; pushed Aug 5, 2026; ~9.0k stars; tags include 0.6.6; latest-release API returned 404 | AGPL-3.0 | Accessible bar-based API and built-in optimization; does not remove the required multi-contract/event-availability layer. Not selected. |

A 404 latest-release response is not evidence that a project has no releases or is
unmaintained. Repository `pushed_at` is not the same as a reviewed code change. License
identification here is a dependency-selection fact; exact distribution obligations need
checking against the version actually adopted, not a claim that copyleft tools are unusable.

## Why Optuna rather than skopt, SAMBO, or a custom search

The [TPE API](https://optuna.readthedocs.io/en/stable/reference/samplers/generated/optuna.samplers.TPESampler.html)
supports the proposed parameter types and startup controls. Explicitly set 20 startup trials,
`multivariate=False`, `group=False`, seed, single worker and no pruning; current defaults
can change between major versions. Prefer a tested `optuna>=5,<6` extra for the observed
current major, subject to supported-Python conformance in task C1. Record the exact resolved
version. Do not leave the original unbounded `optuna>=4.0` range as a determinism promise.

[Optuna's FAQ](https://optuna.readthedocs.io/en/stable/faq.html#how-can-i-obtain-reproducible-optimization-results)
explains that both the sampler and objective must be deterministic, and parallel execution
complicates reproduction. Fixed bootstrap draws and an immutable input snapshot therefore
belong in our evaluator. The adapter wraps owned trial state; no Optuna RDB schema or library
objects enter repository ports.

[Random-search research](https://www.jmlr.org/papers/v13/bergstra12a.html) establishes random
search as a strong reference in the studied ML settings. It is a reason to benchmark, not
proof that either random or TPE wins on earnings returns. Use the declared five-seed,
equal-attempt-budget selection-only benchmark; compare stability and duplicate rates as well
as best score. No pruning based on early quarters, and no choosing a sampler by test results.

[skopt](https://github.com/scikit-optimize/scikit-optimize) has a real ask/tell interface;
its exclusion is maintenance risk, not lack of capability. [SAMBO](https://sambo-optimization.github.io/)
also has ask/tell, constraints and mixed dimensions, and
[Backtesting.py uses SAMBO](https://kernc.github.io/backtesting.py/doc/backtesting/backtesting.html)
for model-based optimization. Those are credible alternatives, but a second adaptive
optimizer adds integration surface without measured benefit now. Avoid an unsupported
claim that Hyperopt has no way to perform externally orchestrated search.

## Why an existing engine is not automatically less code here

[LEAN supports equity options history](https://www.quantconnect.com/docs/v2/writing-algorithms/historical-data/asset-classes/equity-options)
and [local backtests](https://www.quantconnect.com/docs/v2/lean-cli/backtesting/deployment).
It is not disqualified by sobres being local-first. We would still need to translate the
Massive contract/quote and earnings-vintage snapshots, make fills conform, capture missing
outcomes, and normalize its ledgers into our owned repositories. Compare that cost with
extending working 0018 accounting before choosing it.

[Nautilus documents option-chain replay](https://nautilustrader.io/docs/latest/concepts/options/)
from supplied instruments/quotes/Greeks and quote-driven fills. That is relevant existing
code. Its example catalog and latest options features do not prove availability in the
chosen stable wheel or coverage of all US American-option adjustments. An in-memory adapter
must preserve the one-database contract; a mandatory second authoritative catalog is a cost.

[VectorBT](https://vectorbt.dev/) excels at array-oriented portfolio simulation; custom order
callbacks may support our use case, so do not assert it cannot handle contract IDs. Its fit
has not been demonstrated for causal earnings revisions and retained option failures.
[Backtesting.py](https://kernc.github.io/backtesting.py/doc/backtesting/backtesting.html)
accepts OHLC data with strategy callbacks and transaction costs; using it would still require
modeling the multi-leg option universe and our split/availability rules. Neither removes
those project-specific requirements by merely running an optimization method.

## Concrete reuse map

| Responsibility | Reuse first | New code that remains justified |
|---|---|---|
| Calendar, reaction/report dates | `core/options/calendar.py` | Search-domain interval envelopes and split manifests |
| Expiry/held contract identity | `core/options/strategy.py::select_expiry`, `held_quote` | Bracket position adapter and next-close order scheduling |
| Bracket, dividend checks, BS/IV | `core/options/scan_report.py`, `pricing.py` | Frozen forecast storage and same-contract calibration |
| Fees, debit, cash/marks, allocation | `core/options/backtest.py`, `sizing.py` | Multi-leg event aggregation and common daily equity export |
| Input versions and provider/cache | `data/options/events.py`, `massive.py`, existing storage | Capability gate, retained experiment snapshots, budget integration |
| Block resampling | `core/options/evaluation.py::block_indices` | Apply indices to whole seasons; new unequal-cluster power/diagnostic semantics |
| Quantiles, distribution functions | Existing numpy/scipy | Domain-defined metric aggregation and NULL reasons, no custom numerical library |
| Adaptive search | Optuna ask/tell + TPE | Thin state/parameter conversion and persistence adapter |
| Reporting and interfaces | Registry, typed results, storage conformance, Markdown rendering | New command contracts, manifest/report revisions and exposure ledger |

## Eight-hour engine-fit spike and decision rule

Four ~two-hour tasks, tracked in tasks.md, before Wave B execution changes:

1. Inventory existing reusable functions and a synthetic two-event/two-leg reference ledger.
2. Exercise local LEAN on those injected quotes with fixed contract IDs, fees and next-close
   timing; record installation/runtime/adapter work, no paid data download.
3. Check a pinned Nautilus stable build on the same fixture, including one missing exit and
   an early-close session. Record unsupported features honestly.
4. Compare hand-computed event P&L, daily equity, missingness, reproducibility, Python/platform
   support and code surface. Publish results and update this ADR before implementation.

Choose an external adapter only if it passes those cases, needs no second authoritative
store/service, and its estimated adapter-plus-maintenance work is lower than extending the
existing core. If either cannot be established inside the time box, retain the current core
with a narrow strategy adapter; do not spend weeks migrating as a prerequisite to a pilot.
This review performed source/documentation due diligence, not that implementation spike.

## Consequences and revisit triggers

We inherit Optuna maintenance rather than owning a search algorithm. Existing accounting
avoids unnecessary engine churn. We still own causal data semantics and honest inference;
no library removes that responsibility. Revisit the engine if assignment/exercise, complex
spreads, intraday fills or live routing enter scope, or if the spike finds a smaller adapter.
Revisit the optimizer if equal-budget evidence shows a simpler maintained alternative wins
or the chosen project's release/security/support situation changes.

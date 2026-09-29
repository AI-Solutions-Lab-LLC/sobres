# Implementation plan and proof map

**Status (28 September 2026).** Implemented, except B6 (the actual historical
evidence run, blocked by H3, the two Massive data subscriptions) and H3 itself,
which is the owner's purchase. Everything else is checked with its proof in the
repository; the local end-to-end journey (scan, recommendation, paper position)
is `tests/cli/test_options.py::test_journey_scan_to_recommendation_to_paper_position`.
No real-data performance figure exists until B6 runs.

**Planning contract.** Every implementation task stays unchecked until its proof passes. Each task is one
coherent commit of about one to two hours and names the test that proves it;
if an adapter or a research run exceeds that, split by contract or scenario
before implementing rather than claiming a platform fits in two hours. Data
procurement, long backfills, vendor registration and paper observation have
separate elapsed time. Each subsection is one proposed implementation PR of
one to three related tasks.

Before any implementation: verify this planning PR is merged and an ancestor of
the implementation branch; confirm the resolutions in
[contradictions.md](contradictions.md) with both owners; keep new scenarios
`proposed` until their assertions and observed behavior pass. Test paths below
are planned locations, not tests that exist today. Every `#### Scenario:` title
in `specs/` must appear verbatim in a test docstring or name, which
`tests/architecture/test_scenarios.py` enforces once the change is implemented.

## Human-gated tasks (owner)

Offline fixtures and contract design proceed without these; live acceptance and
any real backtest do not.

- [x] **H1 — options data (Q13, C2).** Decided 28 September 2026: Massive
  Options Advanced, $199/month, the only Massive tier with quotes and 5+ years
  of history (https://massive.com/pricing?product=options).
- [x] **H1a — Alpaca OPRA.** Dropped 28 September 2026; Alpaca stays the 0016
  paper equity broker only.
- [x] **H1b — earnings calendar.** Decided 28 September 2026: Massive Benzinga
  Earnings add-on, $99/month (https://massive.com/partners/benzinga).
- [ ] **H3 — local data budget:** the two Massive subscriptions above, about
  $298/month. Owner: subscribe before running A2 live acceptance and B6.
- [x] **H4 — sleeve, per-name cap, training window, diversifier sector, score
  threshold.** Decided 28 September 2026 as CLI parameters with documented
  defaults ([design.md](design.md#62-parameters-and-defaults)); Q14–Q18 resolved.

## Wave A — data feasibility before platform spend

### A1 Contracts, calendar and universe models

- [x] Owned models: `EarningsEventVersion`, `OptionContract`, `OptionQuote`,
      `IvObservation`, `UniverseMember` (cap, sector, as-of flags), `FeatureSnapshot`,
      `StrategyVersion`, `ScoreVersion`, `SweepManifest`, `RecommendationRevision`,
      `PaperPosition`; synthetic fixtures clearly labelled.
      → `tests/data/test_options_contracts.py` (OD1, OD2, OD4)
- [x] Session arithmetic: T offsets before the release's New York date, BMO/AMC,
      holidays, early closes, DST, revised dates.
      → `tests/core/test_options_calendar.py` (EO2; EO3 needs the recommendation ledger, C1/C3)
- [x] Universe resolution with point-in-time market cap and sector flags.
      → `tests/data/test_options_universe.py` (EO13, OD13)

### A2 Ports, adapters and conformance (live acceptance blocked by H3)

- [x] `OptionsDataSource` and `EarningsCalendarSource` ports with capability
      declarations including `eod_quotes: native|aggregated`; recorded-fixture
      conformance suite over every adapter.
      → `tests/data/options_conformance.py`, `tests/data/test_options_providers.py` (OD3, OD9, OD12)
- [x] Massive options adapter: contract reference, close NBBO from quotes (Flat
      Files for bulk backfill, REST for the daily scan) under a request budget,
      Greeks/IV and open interest, rate-limit and error translation (401/403 →
      config, 429 → bounded retry, 5xx → provider).
      → `tests/data/test_options_providers.py::TestMassive`
- [x] Massive Benzinga earnings adapter: `/benzinga/v1/earnings` with
      `date_status`, `last_updated` and every revision retained; 403 without the
      add-on reported as a missing entitlement.
      → `tests/data/test_options_providers.py::TestMassiveBenzinga` (OD2, OD10)
- [x] Licensed file import with idempotent hashes and actionable quality errors;
      immutable local Parquet artifacts for backfills under the user data directory.
      → `tests/data/test_options_import.py` (OD3, OD7)
- [x] Settings `SOBRES_OPTIONS_PROVIDER` (default `massive`),
      `SOBRES_EARNINGS_PROVIDER` (default `massive-benzinga`),
      `SOBRES_OPTIONS_STUDY_START`, `SOBRES_OPTIONS_REQUEST_BUDGET` with doctor
      checks and redaction. `SOBRES_MASSIVE_API_KEY` is done (0020, 1.3.0).
      → `tests/cli/test_doctor.py::test_every_setting_and_provider_has_a_check`, `tests/data/test_provider_credentials.py` (OD10, OD11)
- [x] Validate a recorded sample of confirmed events against investor-relations
      releases and EDGAR Item 2.02; bounded historical and upcoming probes.
      → `tests/network/test_options_services.py` (marked `network`)

### A3 Events, revisions and manifests

- [x] Confirmed event versions, calendar ingestion, as-of joins, immutable data
      manifests with checksums and revision cutoffs.
      → `tests/data/test_earnings_versions.py` (OD2, OD7)

## Wave B — math and reproducible evidence

### B1 Features

- [x] Constant-maturity 30-day ATM IV by total-variance interpolation; IV rank
      and percentile with unavailability rules; American-aware solver protocol
      with failure modes.
      → `tests/core/test_options_features.py` (EO5, OD8); hand-computed fixtures
- [x] Ramp history over the last three in-window events under a given contract
      rule; `insufficient_history`.
      → `tests/core/test_options_features.py::test_ramp_history` (EO15)
- [x] Trend, ATR, 52-week distance, VIX and HV overlay features; unavailable is
      never zero.
      → `tests/core/test_options_features.py::test_overlays` (OD6)

### B2 Strategy, contract selection and gates

- [x] Contract selection by expiry rule (`after_14d`, `first_after`) and nearest
      0.50 delta with the ATM fallback flag.
      → `tests/core/test_options_strategy.py` (EO12)
- [x] Gates: universe band and sector, absolute spread with the threshold set,
      ramp-history availability, macro veto; reason codes and counts.
      → `tests/core/test_options_strategy.py` (EO1, EO4, EO13, EO14, OD4, OD5)
- [x] Stops, targets and `iv_no_expansion`, close-evaluated with overshoot.
      → `tests/core/test_options_strategy.py::test_stops` (OB10)
- [x] Lookahead proof: perturb every observation at or after the entry session
      and assert identical decisions.
      → `tests/core/test_options_strategy.py::test_no_lookahead`

### B3 Ledgers

- [x] Equal-unit event ledger with ask entry, bid exit, commissions, midpoint
      and half-spread stress; the $137.40 / $127.40 known answer.
      → `tests/core/test_options_backtest.py` (OB1)
- [x] Greeks attribution with the OB9 known answer and the vega-share summary.
      → `tests/core/test_options_backtest.py::test_attribution` (OB9)
- [x] Portfolio layer: explicit sleeve, per-name cap default 5% refusing above
      10%, whole contracts, deterministic order, unaffordable count, drawdown on
      bids; unresolved exits and breaches with adverse bounds.
      → `tests/core/test_options_backtest.py` (EO6, EO7, OB2, OB3)
- [x] Optional Kelly sizing mode: replayed prior-event returns, Laplace-smoothed
      probability, reduce-only budget inside the cap, `kelly_unavailable`,
      reported inputs.
      → `tests/core/test_options_sizing.py` (EO17–EO20); hand-computed fixture

### B4 Sweep, evaluation and score

- [x] Purged chronological season splits, embargo, trial manifests, seeded
      block bootstrap.
      → `tests/core/test_options_evaluation.py` (OB4, OB7)
- [x] Pre-registered grid runner with every cell reported and the bootstrap
      maximum-statistic p-value; `--exploration` labelling.
      → `tests/core/test_options_evaluation.py::test_sweep` (OB11)
- [x] Regime-window handling and `training: pre-regime`.
      → `tests/core/test_options_evaluation.py::test_regime` (OB12)
- [x] Score version 1: components, normalization, equal weights, calibration
      table; ridge weight challenger inside training folds only.
      → `tests/core/test_options_score.py` (EO9, EO11, OB5, OB8)
- [x] Reports with sample sizes, segments, universe counts, inconclusive
      labelling.
      → `tests/core/test_options_report.py` (OB6, OB7)

### B5 Sector report and deferred straddle

- [x] `hedge-sector` report on `core.risk.beta` with the negative-beta naming rule.
      → `tests/core/test_options_sector.py` (EO16)
- [x] Straddle variant on the same events for the vega-only comparison
      (design 5.4; $194.80 / $114.80 known answer).
      → `tests/core/test_options_backtest.py::test_straddle_variant`

### B6 Actual historical evidence (blocked by H3)

- [ ] Acquire the approved bounded history, run the default sweep with the regime
      window held out, save manifests and the data-quality report.
- [ ] Publish the full report and calibration table, including an inconclusive
      outcome; no fabricated metrics.
      Proof: re-run command + data hashes + event and portfolio CSV + report.

## Wave C — usable local research workflow

### C1 Operational repositories

- [x] SQLite migrations and repositories for strategy and score versions,
      thresholds, recommendations, paper positions; job repositories with leases;
      WAL-safe export; `cache clear` never touches them.
      → `tests/data/test_options_storage.py` and `tests/data/storage_conformance.py` (EO7, EO8, OP3–OP5)

### C2 Registry, CLI and research UI

- [x] Declare the `options` command family with typed parameters and results,
      model validators (`--per-name-cap` ≤ 0.10, `--sleeve` ≤ 0.25, entry inside
      T-15…T-5, exit before entry, grid names), `long_running` where needed,
      examples for usage errors.
      → `tests/cli/test_options.py`, `tests/invariants/test_every_command.py`, `tests/api/test_parity.py` (OP1, EO7)
- [x] `options universe|calendar|iv|ramp|hedge-sector|scan|backtest|sweep|score`
      handlers: fetch → core → persist; byte-identical stdout across log levels.
      → `tests/cli/test_options.py` (EO10, OP1)
- [x] `options recommendations|models|promote|threshold|position`;
      `promote`/`threshold` terminal-only.
      → `tests/cli/test_options.py::test_owner_actions` (EO10, OP2, OP3)
- [x] Optional local UI views (`sobres serve`): candidates with score
      components and evidence, models, recommendations history, paper positions;
      stale, revised, overdue and empty states; the research label everywhere.
      → `tests/ui/test_frontend_source.py`, browser assertions (OP1, OP4, EO8)
- [x] Parameters with documented defaults (design 6.2), each `Field`
      description stating its default and reason (EO21):
      - `--sleeve` 0.05 of `--account-equity` 100000, or `--sleeve-usd`; refused
        above 0.25 without `--allow-large-sleeve` (EO22)
        → `tests/cli/test_options_parameters.py::test_sleeve`
      - `--per-name-cap` 0.05, refused above 0.10 (EO7)
        → `tests/cli/test_options_parameters.py::test_per_name_cap`
      - `--training current-regime|pre-regime` and `--regime-start` 2025-01-20 (OB12, OB13)
        → `tests/cli/test_options_parameters.py::test_training_window`
      - `--diversifier-sector` none (EO16, EO23)
        → `tests/cli/test_options_parameters.py::test_diversifier_sector`
      - `--threshold` 0.60, labelled uncalibrated until a calibration table exists (EO10)
        → `tests/cli/test_options_parameters.py::test_threshold`
      - `--sizing fixed-cap` and `--kelly-fraction` 0.25 (EO17–EO19)
        → `tests/cli/test_options_parameters.py::test_sizing`
      - help text for every parameter above (EO21)
        → `tests/cli/test_options_parameters.py::test_help_states_defaults`
- [x] CLI/local-UI parity for every options command the local UI renders.
      → `tests/api/test_parity.py::test_options_views_map_to_commands` (OP7)
- [x] Home page capabilities section and `docs/INSTALLATION.md` describe the shipped
      CLI-first workflow, the optional local UI and the Massive plans; options left the
      roadmap. → `tests/ui/test_site_source.py`, `tests/architecture/test_docs_links.py` (OP8)

### C3 Publication

- [x] Artifact-first local publication (Parquet/JSON artifacts under the user
      data directory, pointer in SQLite), promotion and threshold audit, retained
      revision history, crash between artifact write and pointer commit,
      redaction at every log level.
      → `tests/data/test_options_publication.py` (OP3–OP6); local journey (scan → recommendation
      → paper position) in `tests/cli/test_options.py::test_journey_scan_to_recommendation_to_paper_position`

## Required implementation gates

- Offline known-answer, conformance and property tests reference their scenario
  titles verbatim and assert outputs, errors and state transitions; a math test
  never asserts against a value the function itself produced.
- CI as reviewed: non-network suite with 90% branch coverage, Ruff lint and
  format, `mypy --strict`, architecture, parity and secret checks, wheel and
  sdist build, frontend drift, container quickstart, workflow lint and
  dependency audit where affected. No unrelated reformatting.
- New data extras must not break the base wheel's keyless `init` and `doctor`
  or the existing local and Compose paths.
- Live provider evidence requires the H3 subscriptions and bounded request
  budgets; fixtures prove code behavior only.
- The change is implemented when every required scenario and a
  local end-to-end journey (scan → recommendation → paper position) are
  demonstrated (done, offline, against fixtures; B6 real-history evidence is separate); the straddle variant, 25-delta calls and
  the crush strategy remain out of the implemented scope.

# Implementation plan and proof map

**Planning only. All implementation tasks remain unchecked.** Each task is one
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

Defined in [hosting.md](hosting.md#human-gated-prerequisites) with exact names
in [credentials-and-integration.md](credentials-and-integration.md). Purchases
and account decisions are owner actions. Offline fixtures and contract design
proceed without them; live acceptance and any real backtest do not.

- [ ] **H0 — credential and identity bootstrap** in the project named by `SOBRES_GCP_PROJECT`:
  inventory, Secret Manager containers and IAM, Google sign-in allowlist,
  rotation runbook; repair the FRED key format. Gates D3–D4 acceptance.
- [ ] **H1 — options and earnings data (Q13, C2).** Decide the vendor(s) on a
  call: the shape needed is close bid/ask per contract per session. Enable and
  verify the entitlement; confirm history depth back to at least March 2022 for
  pre-regime training, contract identity, corporate actions, earnings
  date/time, confirmation status and revisions. Record the capability matrix
  before A2 live acceptance. Neither owner holds a usable entitlement today.
- [ ] **H1a — Alpaca OPRA decision** (optional; unchanged from the draft).
- [ ] **H1b — earnings calendar decision** (Massive Benzinga baseline returns 403;
  EODHD an unselected candidate; no Alpaca calendar exists).
- [ ] **H2** — GCP project and billing recorded in `SOBRES_GCP_PROJECT` and
  `SOBRES_GCP_REGION`, `gcloud` and Terraform at pinned versions, bootstrap state
  bucket, secrets added through `sobres secrets set`. Unblocks D4.
- [ ] **H3** — approved hosting, data and one-time history budgets and alert
  recipients. Unblocks B6 and D4.
- [ ] **H4 — owner decisions after reading contradictions.md:** the sleeve and
  per-name cap for the paper run (Q14), whether pre-regime training is allowed
  (Q17), the diversifier sector once the beta report exists (Q15), and later
  the score threshold (Q16). Recorded in `questions.md` with dates.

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

### A2 Ports, adapters and conformance (live acceptance blocked by H1)

- [ ] `OptionsDataSource` and `EarningsCalendarSource` ports with capability
      declarations including `eod_quotes: native|aggregated`; recorded-fixture
      conformance suite over every adapter.
      → `tests/data/options_conformance.py`, `tests/data/test_options_providers.py` (OD3, OD9, OD12)
- [ ] Massive adapter: contract reference, tick-quote aggregation to close NBBO
      under a request budget, earnings feed with revisions, rate-limit and error
      translation (401/403 → config, 429 → bounded retry, 5xx → provider).
      → `tests/data/test_options_providers.py::TestMassive`
- [ ] ThetaData adapter: EOD report with close bid/ask, IV and Greeks endpoints,
      terminal-process health as a doctor check, same conformance suite.
      → `tests/data/test_options_providers.py::TestThetaData`, `tests/cli/test_doctor.py::test_thetadata_terminal_check`
- [ ] Licensed file import with idempotent hashes and actionable quality errors;
      immutable Parquet artifacts for backfills.
      → `tests/data/test_options_import.py` (OD3, OD7)
- [ ] Settings (`SOBRES_OPTIONS_PROVIDER`, `SOBRES_MASSIVE_API_KEY`,
      `SOBRES_THETADATA_USERNAME/PASSWORD`, `SOBRES_EARNINGS_PROVIDER`,
      `SOBRES_OPTIONS_STUDY_START`, `SOBRES_OPTIONS_REQUEST_BUDGET`) with doctor
      checks and redaction.
      → `tests/cli/test_doctor.py::test_every_setting_and_provider_has_a_check`, `tests/data/test_provider_credentials.py` (OD10, OD11)
- [ ] Validate a recorded sample of confirmed events against investor-relations
      releases and EDGAR Item 2.02; bounded historical and upcoming probes.
      → `tests/network/test_options_services.py` (marked `network`)

### A2b Protected CI service verification

- [ ] Scoped GitHub-to-GCP WIF and canonical secret names for a manual or
      scheduled integration job; fix the FRED naming mismatch; never run fork code
      with credentials.
      → workflow lint, `tests/data/test_provider_credentials.py` (OD11, OH13)

### A3 Events, revisions and manifests

- [ ] Confirmed event versions, calendar ingestion, as-of joins, immutable data
      manifests with checksums and revision cutoffs.
      → `tests/data/test_earnings_versions.py` (OD2, OD7)

## Wave B — math and reproducible evidence

### B1 Features

- [ ] Constant-maturity 30-day ATM IV by total-variance interpolation; IV rank
      and percentile with unavailability rules; American-aware solver protocol
      with failure modes.
      → `tests/core/test_options_features.py` (EO5, OD8); hand-computed fixtures
- [ ] Ramp history over the last three in-window events under a given contract
      rule; `insufficient_history`.
      → `tests/core/test_options_features.py::test_ramp_history` (EO15)
- [ ] Trend, ATR, 52-week distance, VIX and HV overlay features; unavailable is
      never zero.
      → `tests/core/test_options_features.py::test_overlays` (OD6)

### B2 Strategy, contract selection and gates

- [ ] Contract selection by expiry rule (`after_14d`, `first_after`) and nearest
      0.50 delta with the ATM fallback flag.
      → `tests/core/test_options_strategy.py` (EO12)
- [ ] Gates: universe band and sector, absolute spread with the threshold set,
      ramp-history availability, macro veto; reason codes and counts.
      → `tests/core/test_options_strategy.py` (EO1, EO4, EO13, EO14, OD4, OD5)
- [ ] Stops, targets and `iv_no_expansion`, close-evaluated with overshoot.
      → `tests/core/test_options_strategy.py::test_stops` (OB10)
- [ ] Lookahead proof: perturb every observation at or after the entry session
      and assert identical decisions.
      → `tests/core/test_options_strategy.py::test_no_lookahead`

### B3 Ledgers

- [ ] Equal-unit event ledger with ask entry, bid exit, commissions, midpoint
      and half-spread stress; the $137.40 / $127.40 known answer.
      → `tests/core/test_options_backtest.py` (OB1)
- [ ] Greeks attribution with the OB9 known answer and the vega-share summary.
      → `tests/core/test_options_backtest.py::test_attribution` (OB9)
- [ ] Portfolio layer: explicit sleeve, per-name cap default 5% refusing above
      10%, whole contracts, deterministic order, unaffordable count, drawdown on
      bids; unresolved exits and breaches with adverse bounds.
      → `tests/core/test_options_backtest.py` (EO6, EO7, OB2, OB3)
- [ ] Optional Kelly sizing mode: replayed prior-event returns, Laplace-smoothed
      probability, reduce-only budget inside the cap, `kelly_unavailable`,
      reported inputs.
      → `tests/core/test_options_sizing.py` (EO17–EO20); hand-computed fixture

### B4 Sweep, evaluation and score

- [ ] Purged chronological season splits, embargo, trial manifests, seeded
      block bootstrap.
      → `tests/core/test_options_evaluation.py` (OB4, OB7)
- [ ] Pre-registered grid runner with every cell reported and the bootstrap
      maximum-statistic p-value; `--exploration` labelling.
      → `tests/core/test_options_evaluation.py::test_sweep` (OB11)
- [ ] Regime-window handling and `training: pre-regime`.
      → `tests/core/test_options_evaluation.py::test_regime` (OB12)
- [ ] Score version 1: components, normalization, equal weights, calibration
      table; ridge weight challenger inside training folds only.
      → `tests/core/test_options_score.py` (EO9, EO11, OB5, OB8)
- [ ] Reports with sample sizes, segments, universe counts, inconclusive
      labelling.
      → `tests/core/test_options_report.py` (OB6, OB7)

### B5 Sector report and deferred straddle

- [ ] `hedge-sector` report on `core.risk.beta` with the negative-beta naming rule.
      → `tests/core/test_options_sector.py` (EO16)
- [ ] Straddle variant on the same events for the vega-only comparison
      (design 5.4; $194.80 / $114.80 known answer).
      → `tests/core/test_options_backtest.py::test_straddle_variant`

### B6 Actual historical evidence (blocked by H1, H3, H4)

- [ ] Acquire the approved bounded history, run the default sweep with the regime
      window held out, save manifests and the data-quality report.
- [ ] Publish the full report and calibration table, including an inconclusive
      outcome; no fabricated metrics.
      Proof: re-run command + data hashes + event and portfolio CSV + report.

## Wave C — usable local research workflow

### C1 Operational repositories

- [ ] SQLite migrations and repositories for strategy and score versions,
      thresholds, recommendations, paper positions; job repositories with leases;
      WAL-safe export; `cache clear` never touches them.
      → `tests/data/test_options_storage.py` and `tests/data/storage_conformance.py` (EO7, EO8, OP3–OP5)

### C2 Registry, CLI and research UI

- [ ] Declare the `options` command family with typed parameters and results,
      model validators (`--per-name-cap` ≤ 0.10, entry inside T-15…T-5, exit
      before entry, sleeve positive, grid names), `long_running` where needed,
      examples for usage errors.
      → `tests/cli/test_options.py`, `tests/invariants/test_every_command.py`, `tests/api/test_parity.py` (OP1, EO7)
- [ ] `options universe|calendar|iv|ramp|hedge-sector|scan|backtest|sweep|score`
      handlers: fetch → core → persist; byte-identical stdout across log levels.
      → `tests/cli/test_options.py` (EO10, OP1)
- [ ] `options recommendations|models|promote|threshold|position`;
      `promote`/`threshold` terminal-only.
      → `tests/cli/test_options.py::test_owner_actions` (EO10, OP2, OP3)
- [ ] SPA views: candidates with score components and evidence, models,
      recommendations history, paper positions; stale, revised, overdue and empty
      states; the research label everywhere.
      → `tests/ui/test_frontend_source.py`, browser assertions (OP1, OP4, EO8)
- [ ] CLI/website parity for every options command in the hosted profile.
      → `tests/api/test_parity.py::test_hosted_views_map_to_commands` (OP7)
- [ ] Home page roadmap entry now; capabilities section and `docs/INSTALLATION.md`
      updated when the commands ship. → `tests/ui/test_site_source.py` (OP8)

### C3 Publication

- [ ] Artifact-first publication, promotion and threshold audit, retained
      revision history, crash between upload and pointer commit, redaction at
      every log level.
      → `tests/data/test_options_publication.py` (OP3–OP6)

## Wave D — cloud profile and deployment

### D1 Scoped Firestore storage

- [ ] New operational ports in Firestore with schema versioning and error
      translation; shared conformance against the emulator and a bounded real
      namespace. → (OH1, OH2, EO7, OP5)
      Done so far: the Firestore adapter behind the existing storage port
      (`adapters/firestore.py`) passes the shared conformance suite through its
      in-memory driver, with schema versioning and error translation; Terraform
      wires the service to the database, indexes, PITR and daily backups. Open:
      the emulator and bounded real-namespace runs (need H2), and the options
      ports EO7/OP5 which do not exist yet.

### D2 Artifacts and cloud jobs

- [ ] GCS immutable artifact adapter with checksums and retention; durable Cloud
      Run Job dispatch, fencing, cancellation, quotas.
      → `tests/data/test_cloud_artifacts.py`, `tests/api/test_cloud_jobs.py` (OH3–OH5, OP5)

### D3 Identity and hosted profile

- [ ] Allowlisted Google identity and roles, secure session and CSRF boundary;
      restricted registry/UI/startup profile without default SQLite or the
      thread worker. → `tests/api/test_hosted_options.py` (OP2, OP6, OH1, OH6)
      Done so far (ADR 0001 accepted 26 September 2026): managed sign-in through
      Firebase Authentication — `auth_backend`, `auth_allowlist` (verified email
      → owner/viewer), `firebase_web_key`, `session_signing_key` (Secret Manager,
      bound to the web identity only); `POST /auth/session` verifies the ID
      token behind an `IdentityVerifier` port (`cloud/identity.py`) and issues
      the signed HttpOnly session cookie with its CSRF token; owner-only
      settings changes and job cancellation; no deployment-token path in
      firebase mode; the SPA's sign-in page (Google, email link) loads the SDK
      on demand; Terraform enables the Identity Toolkit API and public transport
      access. → `tests/api/test_hosted_identity.py` (OH6, OH18–OH20). Open: the
      restricted registry/startup profile without the thread worker (with D2),
      Auth Emulator tests and the staging sign-in check, the role checks on
      promotion and paper changes once those commands exist (OP2).

### D4 Deployment and recovery (blocked by H2, H3)

- [x] Terraform root and bootstrap modules; `deploy cloud-run check|plan|apply|destroy`
      with fake `terraform`/`gcloud` binaries in tests; doctor checks for `gcloud`,
      Terraform version, state bucket and named secrets.
      → `tests/cli/test_deploy_cloud_run.py` (OH10–OH12). The module ships inside
      the package (`src/sobres/cloud/terraform/`) so an installed CLI can deploy;
      data resources are protected by provider-level deletion protection driven by
      the `protect_data` variable rather than a literal `prevent_destroy`, which is
      what lets `--include-data` work without editing the module. The provider lock
      file is not committed yet (needs registry access to generate).
- [x] `SOBRES_GCP_PROJECT`, `SOBRES_GCP_REGION`, `SOBRES_SECRETS_BACKEND`,
      `SOBRES_CLOUD_ENV` settings with doctor checks; `sobres doctor --cloud`
      listing secrets by name with fixes; `sobres secrets set|list` (no-echo prompt,
      memory-only forward to `gcloud secrets versions add --data-file=-`, argument
      form refused); local config file must hold no secret in `gcp` mode.
      → `tests/cli/test_secrets.py` with a fake `gcloud` binary (OH14, OH15, OH16).
      Runtime resolution of secrets from Secret Manager for the local CLI in `gcp`
      mode is not part of this slice; it lands with the hosted profile (D3).
- [ ] `deploy cloud-run test --env` and `open --remote`: health, operator identity
      token sign-in, rejected identity, bounded read journey; no mutations.
      → `tests/cli/test_deploy_cloud_run.py::test_remote_test_journey` (OH17)
- [ ] Backup and isolated restore runbook; the full hosted acceptance journey and
      destroy of the smoke environment with recorded evidence. → (OH7–OH9, OH13)

## Required implementation gates

- Offline known-answer, conformance and property tests reference their scenario
  titles verbatim and assert outputs, errors and state transitions; a math test
  never asserts against a value the function itself produced.
- CI as reviewed: non-network suite with 90% branch coverage, Ruff lint and
  format, `mypy --strict`, architecture, parity and secret checks, wheel and
  sdist build, frontend drift, container quickstart, workflow lint and
  dependency audit where affected. No unrelated reformatting.
- New cloud and data extras must not break the base wheel's keyless `init` and
  `doctor` or the existing local and Compose paths.
- Live provider and cloud evidence requires configured access and bounded,
  owner-approved spend; fixtures prove code behavior only.
- Terraform plan, apply and destroy run only from a human's terminal through the
  CLI; CI validates the module without credentials and never applies.
- The change is not marked implemented until every required scenario and the
  deployment journey are demonstrated; the straddle variant, 25-delta calls and
  the crush strategy remain out of the implemented scope.

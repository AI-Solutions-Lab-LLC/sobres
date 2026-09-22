# Implementation plan and proof map

**Planning only. All implementation tasks remain unchecked.** Each task below is
one intended coherent commit of approximately 1–2 hours; if an adapter or research
run exceeds that, split by contract/scenario before implementation rather than
claiming a whole platform fits in two hours. Data procurement, long backfills,
vendor registration and empirical paper observation have separate elapsed time.
Each row is one proposed implementation PR containing 1–3 related tasks.

Before any implementation: verify this planning PR is merged and an ancestor of
the implementation branch; resolve applicable Q decisions; keep new scenarios
`proposed` until their assertions and observed behavior pass. Scenario references
below are future proof locations, not tests that exist today.

## Human-gated tasks (owner)

Defined in [hosting.md](hosting.md#human-gated-prerequisites), with exact secret
names, access findings and setup steps in
[credentials-and-integration.md](credentials-and-integration.md). Purchases and
account decisions are owner actions; authorized read-only audits may be assisted.
Keep dependent live/deployment acceptance open until evidence is recorded;
offline fixtures and contract design can proceed independently.

- [ ] **H0 — credential and identity bootstrap** — Inventory the credentials for
  the deployed app, reuse existing or create missing Secret Manager containers in GCP project
  `aisl-509200`, configure the Google OAuth/OIDC sign-in and allowlisted users,
  and record the rotation/revocation runbook. The initial inventory covers
  FRED, Massive, a generated hosted session/CSRF signing key, and Alpaca paper
  credentials if broker features are enabled; it must distinguish required
  credentials from optional integrations.
  Repair the FRED key format; distinguish operator access, runtime IAM and vendor
  dataset entitlement. No downloaded service-account key or secret value enters
  source, Terraform state/variables, CLI arguments or logs/artifacts. Protected
  CI may inject credentials in memory. Gates D3–D4 acceptance; setup can run in parallel.
- [ ] **H1** — Use Massive documentation for contract design; enable and verify
  the required options entitlement before live acceptance. Obtain Benzinga
  Earnings access if H1b retains that baseline. Confirm samples carry historical
  bid/ask, timestamps, contract identity, corporate-action handling, earnings
  date/time, confirmation status and update timestamps (Q12). Record capabilities
  before adapter design and entitlement evidence before A2 live acceptance.
- [ ] **H1a — Alpaca options subscription decision** — If adding Alpaca OPRA
  data, review Algo Trader Plus (listed $99/month), account/exchange agreements,
  product usage rights and history limitations before subscribing. Reuse the
  existing pair, explicitly request OPRA through `alpaca-py` and retest: current
  OPRA probe is 403 while indicative is 200. Do not substitute indicative prices
  for executable quotes. Massive remains selected; this is not a required second
  subscription or authorization for orders. See the linked setup steps.
- [ ] **H1b — earnings calendar decision** — Resolve the owner's request for a
  cheaper calendar before purchase: Massive Benzinga remains the documented
  baseline but currently returns 403; evaluate EODHD as an unselected alternative.
  Verify historical and upcoming dates, event times, confirmed/projected state,
  revisions and usage rights, then update Q12 and the adapter contract if changing
  provider. Alpaca has no verified earnings-calendar endpoint in the reviewed
  documentation; an Alpaca data subscription does not satisfy this gate.
- [ ] **H2** — GCP project `aisl-509200` and billing, authenticated `gcloud` CLI and Terraform at pinned versions, bootstrap state bucket, secrets created and their values added through `gcloud secrets`. Unblocks D4.
- [ ] **H3** — Approved hosting, data and one-time history budgets and alert recipients. Unblocks B6 and D4.

## Wave A — data feasibility before platform spend

### A1 Contract and entitlement

- [ ] Record Q1–Q6 decisions, frozen thresholds and full entitlement/cost/rights matrix.
- [ ] Implement owned event/quote/manifest models and synthetic fixtures clearly labelled.

Proof: `tests/data/test_options_contracts.py`: OD1, OD2, OD4; real sample field/rights report; no purchase without owner-selected budget

### A2 Imported and provider observations (live acceptance blocked by H1/H1b)

- [ ] Implement licensed file import with idempotent hashes and actionable quality errors.
- [ ] Design the owned options/earnings ports and capability declarations
      against Massive's documented options and Benzinga Earnings payloads, and
      build the recorded-fixture conformance suite for the initial adapter.
- [ ] Implement the bounded Massive options and earnings adapters and
      rate-limit/retry behavior.
- [ ] Validate a recorded sample of confirmed Massive earnings events against
      company investor-relations releases and SEC EDGAR Item 2.02 records when
      available; preserve projected/confirmed status, event time, retrieval
      time and every calendar revision.
- [ ] Run bounded historical and near-future probes: verify the entitled
      history depth, pagination, projected/confirmed filters and whether
      historical revisions are available as vintages. Do not claim
      point-in-time backtest validity if only final event dates are available.
- [ ] Add provider settings/doctor and recorded payload fixtures.

Proof: `tests/data/test_options_providers.py`: OD3, OD6, OD9; shared fake/recorded-provider contract over every adapter; bounded live sample separately recorded

### A2a Credential wiring and local verification

- [ ] Declare proposed provider settings and exact Secret Manager bindings from
      the inventory; add metadata-only doctor diagnostics and dummy-sentinel
      redaction tests for missing/invalid credentials versus denied datasets.
- [ ] Add isolated opt-in local network probes through settings and owned adapters,
      followed by a read-only application command; bounded requests, historical
      and upcoming earnings, explicit feed, no orders, and honest failure/skip
      results. Keep the default suite offline with network access blocked.

Proof: OD10–OD11; `tests/data/test_provider_credentials.py`,
`tests/network/test_options_services.py`; exact limits and service checks in
[credentials-and-integration.md](credentials-and-integration.md)

### A2b Protected CI service verification

- [ ] Wire scoped GitHub-to-GCP WIF and canonical secret names for a trusted
      manual/scheduled integration job; correct the existing FRED naming mismatch
      and missing Alpaca/Massive injection. Preserve publishing authentication.
- [ ] Run the same bounded service suite with required-service failures enforced,
      optional skips explained and redacted evidence. Prove untrusted PR code
      cannot obtain credentials and all-skipped results cannot pass readiness.

Proof: OD11, OH13; workflow lint, fake credential/redaction tests and one reviewed
manual CI run; metadata listings alone do not verify GitHub secret values

### A3 Events, sessions and revisions

- [ ] Implement confirmed event versions and calendar ingestion.
- [ ] Implement as-of joins and immutable data manifests.

Proof: `tests/data/test_earnings_versions.py`: OD2, OD7; `tests/core/test_options_calendar.py`: EO2, EO3; BMO/AMC/holiday/early-close/DST and revised-date fixtures


## Wave B — math and reproducible evidence

### B1 Features and IV

- [ ] Implement consistent-maturity IV/IVR/IVP and historical-ramp math.
- [ ] Wrap a documented vendor/solver convention behind a pure pricing protocol and validate failure modes.

Proof: `tests/core/test_options_features.py`: EO5, OD8; hand-computed rank/percentile/interpolated total variance; independently verified American-option fixtures

### B2 Strategy and sizing

- [ ] Implement frozen pair selection, entry/exit and macro gates.
- [ ] Implement reserve/cohort/cash/sector sizing with deterministic ordering.
- [ ] Implement the fractional Kelly estimator over replayed prior-quarter IV-ramp returns, its unavailable cases, and its reduce-only application to the cap stack.

Proof: `tests/core/test_options_strategy.py`: EO1, EO4, OD5; `test_options_sizing.py`: EO6, EO7, EO9-EO12; hand-computed Kelly fixture (p=4/6, b from +0.40/+0.25/+0.15 against -0.60); perturb future data and assert unchanged prior decisions

### B3 Ledger and execution

- [ ] Implement observed ask/bid and midpoint/stress event ledger with fees.
- [ ] Implement chronological portfolio ledger, unresolved exits and adverse bounds.

Proof: `tests/core/test_options_backtest.py`: OB1–OB3, OD4, OD5; exact $194.80/$114.80 cases, overlapping cap/loss cases, halt/missing-exit accounting

### B4 Evaluation and reports

- [ ] Implement purged chronological partitions, trial manifests and seeded block bootstrap.
- [ ] Implement baseline/sensitivity/segment reports and frozen promotion gates.

Proof: `tests/core/test_options_evaluation.py`: OB4, OB6–OB8; deterministic split/interval known cases; no training/test overlap; report includes failures

### B5 Overlay and challenger experiments

- [ ] Implement predeclared VIX/technical overlay features and ablation runner.
- [ ] Implement bounded ridge challenger with inner-only penalty selection and uncertainty.
- [ ] Add optional licensed news/social feature experiment or record unavailable scope.

Proof: `tests/core/test_options_models.py`: OB4, OB5, OB8, OD6; same-event comparisons and redundant-cut detection; unavailable inputs cannot become zeros

### B6 Actual historical evidence

- [ ] Acquire approved bounded history, run frozen baseline and all declared variants, save manifests and data-quality report.
- [ ] Publish full held-out report and promotion decision, including inconclusive/rejected outcome if gates fail.

Proof: Re-run command + data hashes + event/portfolio CSV + report; OD7, OB1–OB8. Acquisition/run time is external to the 1–2h orchestration commits; no fabricated metrics


## Wave C — usable local research workflow

### C1 New operational repositories

- [ ] Define domain transactions and implement SQLite migrations/repositories for models, recommendations and paper allocations.
- [ ] Add job repositories with leases/fencing and WAL-safe export coverage.

Proof: `tests/data/test_options_storage.py` and shared conformance: EO7–EO8, OP3–OP5; transactions, stale leases, rollback, cache-clear preservation and committed-WAL backup

### C2 Registry and research UI

- [ ] Declare typed options commands/results, settings/checks and profile exposure metadata.
- [ ] Add SPA candidate/evidence/model/paper-position views and registry parity assertions.
- [ ] Add stale/revised/overdue/empty-result states and typed user actions.

Proof: `tests/cli/test_options.py`, `tests/api/test_options.py`, browser assertions: OP1–OP4, EO8; all formats/log levels and cross-field validators; actual rendered journey

### C3 Publication

- [ ] Implement artifact-first publication, promotion audit and retained revision history.

Proof: `tests/data/test_options_publication.py`: OP3–OP6; crash between upload and pointer commit, orphan cleanup, rollback audit, redaction at every log level


## Wave D — cloud profile and deployment

### D1 Scoped Firestore storage

- [ ] Implement new operational ports in Firestore with schema/version/error translation.
- [ ] Run the shared conformance suite against emulator and a bounded real-project namespace.

Proof: OH1, OH2, EO7, OP5; adapter work split further per domain if necessary; never claim generic `Storage` support

### D2 Artifacts and cloud jobs

- [ ] Add GCS immutable artifact adapter and checksums/retention.
- [ ] Add durable Cloud Run Job dispatch/reconciliation, fencing, cancellation and quota controls.

Proof: `tests/data/test_cloud_artifacts.py`, `tests/api/test_cloud_jobs.py`: OH3–OH5, OP5; dispatch-crash and stale-worker races

### D3 Identity and hosted profile

- [ ] Implement allowlisted Google identity/roles and secure session/CSRF boundary.
- [ ] Construct restricted registry/UI/startup profile without default SQLite or thread-worker initialization.
- [ ] If existing 0016 paper-broker integration is enabled, verify its account-only
      smoke check with the official `alpaca-py` SDK and paper credentials. This
      task adds no options execution; any approved Alpaca data adapter belongs
      behind the options data port and uses the separate market-data host.

Proof: `tests/api/test_hosted_options.py`: OP2, OP6, OH1, OH6; browser access and guessed-route probes; no auto-generated token disclosure

### D4 Deployment and recovery (blocked by H2, H3)

- [ ] Add the Terraform root and bootstrap modules (pinned versions, GCS remote state, least-privilege service accounts, protected data resources, labels, digest-pinned images) with `terraform fmt -check` and `validate` in CI.
- [ ] Add registry-declared `deploy cloud-run check|plan|apply|destroy` wrapping the `terraform` and `gcloud` binaries, plus doctor checks for `gcloud` authentication, Terraform version, state bucket and named secrets.
- [ ] Add fenced logical backup and isolated restore runbook.
- [ ] Run the complete hosted acceptance journey, including destroy of the smoke environment, and record URL, image digest, Terraform outputs and measured cost evidence.

Proof: `tests/cli/test_deploy_cloud_run.py` with fake `terraform`/`gcloud` binaries: OH10–OH12; OH7–OH9 and all `hosting.md` runbook steps; abrupt termination, revision rollback, restore, no live trading; external account setup billed separately from commit work


## Required implementation gates

- Offline known-answer/conformance/property tests must reference their actual
  scenario titles and assert outputs, errors and state transitions.
- Follow reviewed CI: non-network suite with 90% branch coverage, Ruff lint/format,
  mypy, architecture/parity/secret checks, wheel/sdist build and strict Twine check;
  frontend build/client drift, container quickstart, workflow lint and dependency
  audit where affected. Run Black 100 and isort Black-profile 100 on every Python
  edit as required by AGENTS.md. No unrelated reformatting.
- New cloud/data extras must not break base-wheel keyless init/doctor or
  existing local/Compose paths. Test base wheel in a fresh environment.
- Live provider and Google cloud evidence requires actual configured access
  and bounded owner-approved spend. Fixtures prove code behavior only.
- Terraform plan, apply and destroy run only from a human's terminal through the
  CLI; CI validates the module without credentials and never applies. Secret
  values enter Google Cloud only through the owner's `gcloud` session (H2).
- Do not mark the change implemented until every required POC scenario and
  deployment journey is demonstrated. Optional/deferred structures or unavailable
  social experiments remain explicitly out of promoted scope.

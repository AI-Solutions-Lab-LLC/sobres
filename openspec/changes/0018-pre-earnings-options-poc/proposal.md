---
change: 0018-pre-earnings-options-poc
milestone: next options research POC
depends_on: [0001-foundation-data-and-cli, 0003-local-persistence, 0004-web-ui, 0005-docker-distribution]
status: proposed
---

# 0018 — Pre-earnings IV-ramp long calls: point-in-time backtest, daily scan, paper recommendations, hosted site

## Outcome

Sharon and JJ can open a deployed Sobres website, see the day's pre-earnings
long-call candidates with a transparent score and the historical evidence
behind each component, mark their own paper entries and exits, and see when a
strategy version, a score version or a recommendation changes. Every number on
the page comes from a reproducible, cost-aware, point-in-time backtest whose
entry day, exit day, stop, target and expiry rule were swept over a
pre-registered grid, so the owners choose the rules from data rather than from
the guide. An honest result may be **no candidate worth taking**, and nothing is
labelled actionable until both owners record a score threshold.

This PR is the planning contract, not an implementation or a completed
backtest. No cloud resources, paid subscriptions or trades are created by it.
Implementation acceptance remains unchecked in [tasks.md](tasks.md).

## Why

The supplied guide describes buying options before earnings and selling before
the announcement. Sharon's decisions of 20 September 2026
([questions.md](questions.md)) narrow it: **long calls only** (the "IV ramp"
trade), mid-to-large-cap technology plus one data-chosen diversifier sector, a
5-cent spread as the liquidity test, ATM 50-delta calls expiring two weeks after
the report, timing and stops decided by the data, sizing decided by conversation
inside a 5–10% per-name cap, and a scoring system before any pass/fail rule.
Existing Sobres equity backtests cannot prove any of this: they lack historical
contract quotes, event-time provenance and bid/ask execution.

The owner additionally requested a hosted website, visible model and
recommendation changes, and very cheap Google Cloud hosting without Cloud SQL.

## What changes

- **Data contracts** for point-in-time earnings events, option contracts, close
  bid/ask quotes, IV series, Greeks, market cap and sector, behind owned ports
  with capability declarations; Massive is the first adapter the port is
  designed against and ThetaData the second the conformance suite must accept.
  Historical backfills become immutable Parquet artifacts under a request budget.
- **A frozen long-call baseline** (`iv-ramp-long-call-v1`), a pre-registered
  parameter sweep, Greeks attribution of every event's P&L, an equal-unit event
  ledger and a sleeve-explicit portfolio layer with a per-name cap.
- **An optional Kelly sizing mode**, off by default, whose win probability and
  payoff odds are replayed from the name's last three to four prior events, and
  which can only reduce a position below the per-name cap. Paper only.
- **A versioned score** with recorded components, directions and weights, a
  held-out calibration table, and an owner-recorded threshold as the only route
  to an "actionable" label. The earlier pass/fail promotion gates are retained
  as a candidate rule for the owners to adopt after paper trading.
- **Registry-generated `options` commands** — `universe`, `calendar`, `iv`,
  `ramp`, `hedge-sector`, `scan`, `backtest`, `sweep`, `score`,
  `recommendations`, `models`, `promote`, `threshold`, `position` — with the API
  routes and UI forms the registry derives, plus research, recommendation,
  model-history and paper-position views in the existing SPA.
- **Settings and doctor checks** for each provider, the ThetaData terminal as a
  runtime dependency, the study-window start, and per-run request budgets.
- **A restricted hosted-options profile**: Cloud Run service and Jobs,
  Firestore for small operational records, Cloud Storage for immutable
  artifacts; Terraform-managed from the terminal-only CLI
  (`deploy cloud-run check|plan|apply|destroy`), secrets by name only, human-gated
  owner tasks for keys, project, budgets and identity.
- **A written review of every place a decision fights the math, the data or the
  budget** — [contradictions.md](contradictions.md) — with the resolution each
  spec assumes, for the owners to confirm or overturn.

## Existing foundations and contract changes

Inspected merged base: `60f123a6f79ab2a2b803525c91ed93eaa3c47a3c` on `main`.
The React SPA, FastAPI registry routes, Dockerfile and Compose deployment exist.
SQLite is the operational backend; `api/jobs.py` uses an in-process worker;
`api/auth.py` uses a shared deployment token. They are not yet the hosted design
specified here. The GitHub Pages site is a landing page, not the research app.

Reuse: 0002's conventions, `core/conventions.py` annualization and reporting
ideas, not its equity execution simulator; `core.risk.beta` for the sector
report; the yfinance fundamentals adapter for current market cap and sector,
flagged as current-only; 0009's forecasts are not evidence for an options
strategy; 0016's broker execution is whole-share equity scope and this change
adds no options orders. There are no archived accepted capability specs beyond
the placeholder; the implemented change specs and the base code establish the
current contract.

This deliberately extends 0004/0005 with a restricted cloud profile and identity
boundary, and the single-file **local** persistence convention with explicit
artifact and operational ports for that profile; it does not advertise Firestore
as a drop-in replacement for all Sobres repositories. See [design.md](design.md).
Release-engineering changes and open PR #53 are independent. Planning PR
[#70](https://github.com/AI-Solutions-Lab-LLC/sobres/pull/70) carried the
18–19 September draft; this revision supersedes its strategy, sizing and
validation sections. No private template or context material is needed.

## Scope and non-goals

Required POC: standard USD U.S. equity long calls, confirmed earnings, the
technology universe with an optional recorded diversifier sector, daily
research, a realistic historical evaluation with a pre-registered sweep, a
versioned score, paper recommendations and an authenticated website.

Deferred, with their own future changes: the ATM straddle (kept in `design.md`
only as the vega-only comparison for the same events), strangles, debit
spreads, 25-delta calls, and the hold-through "IV crush" income strategy
Sharon intends to graduate to. Social sentiment is an optional licensed
experiment, never a launch dependency. No short premium, no autonomous
execution, no positions held through the announcement, no broker integration
for options, no public signup, no multi-tenant SaaS, no tick data, no Cloud SQL,
no always-on VM, no claim of validated profitability in this version.

## Delivery and decision gates

1. Read [contradictions.md](contradictions.md) and confirm or overturn each
   resolution; settle the vendor conversation (Q13) and the open questions in
   [questions.md](questions.md); complete the human-gated tasks H0–H3 in
   [hosting.md](hosting.md). Data access and rights come before spend.
2. Implement offline domain contracts and known-answer math; ingest a bounded,
   licensed historical universe; run the pre-registered sweep with the regime
   window as the held-out block.
3. Publish all results, including failures and the calibration table. Without
   an owner threshold the app stays in research mode and shows no actionable
   candidate.
4. Add the local UI, persistent recommendation and model state and paper
   tracking; paper trade; the owners set the threshold, the sleeve and the
   per-name cap from what they see.
5. Add the restricted cloud profile and deploy the tested image through
   Terraform from the CLI using the owner's project, budget, identity and
   licensed data. Verify restart, restore, a paper journey and destroy of the
   smoke environment.

## Risks and proposed defaults

The data shape we need (close bid/ask per contract per session) is not what the
key on file is entitled to, and no ThetaData account exists (C2). The regime
window leaves roughly four scoreable seasons, too few for the statistics the
first draft promised (C3), which is why the score replaces pass/fail. A 5-cent
spread inside a $200B cap ceiling may leave a universe of a dozen names (C4).
A long call's P&L is mostly delta unless proven otherwise, so the attribution
decides what the backtest showed (C1). Stops on end-of-day data overshoot (C9).

Proposed infrastructure target: **$0–5/month** at tiny usage with a **$10/month
planning ceiling** before market data; an estimate, not a price guarantee or an
enforced billing cap. [hosting.md](hosting.md) separates all cost buckets.
Thresholds in this change are engineering defaults for the owners to review;
none is represented as an empirically established trading edge.

## Reading order

1. [Decisions and open questions](questions.md)
2. [Contradictions to review](contradictions.md)
3. [Requirements extracted from the guide](source-analysis.md)
4. [Algorithms and architecture](design.md), [hosting and costs](hosting.md)
5. [Research and vendor evidence](research.md), [credentials](credentials-and-integration.md)
6. [Acceptance specs](specs/earnings-options/spec.md) and [implementation tasks](tasks.md)

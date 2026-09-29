---
change: 0018-pre-earnings-options-poc
milestone: next options research POC
depends_on: [0001-foundation-data-and-cli, 0003-local-persistence, 0004-web-ui, 0005-docker-distribution, 0020-keys-and-clean-uninstall]
status: implemented
---

# 0018. Pre-earnings IV-ramp long calls: point-in-time backtest, daily scan, paper recommendations, local CLI

## Outcome

Sharon and JJ can run `sobres options scan` on their own machine, see the day's
pre-earnings long-call candidates with a transparent score and the historical
evidence behind each component, mark their own paper entries and exits with
`sobres options position`, and see when a strategy version, a score version or a
recommendation changes. Every number comes from a reproducible, cost-aware,
point-in-time backtest whose entry day, exit day, stop, target and expiry rule
were swept over a pre-registered grid, so the owners choose the rules from data
rather than from the guide. An honest result may be **no candidate worth
taking**, and nothing is labelled actionable until the score version has a
held-out calibration table.

Everything runs locally: SQLite through the existing storage port, immutable
Parquet backfill files under the user data directory, the Massive key in the
`0600` config file, and the CLI as the primary surface. The local web UI that
0004 ships (`sobres serve`) may show the options views; nothing is hosted.

Status: implemented as code, tests and documentation, except the actual
historical run (B6), which waits on the Massive data subscriptions (H3). No
completed backtest exists yet and none is claimed. No paid subscriptions or
trades are created by the software. See [tasks.md](tasks.md).

## Why

The supplied guide describes buying options before earnings and selling before
the announcement. Sharon's decisions of 20 September 2026
([questions.md](questions.md)) narrow it: **long calls only** (the "IV ramp"
trade), mid-to-large-cap technology plus one data-chosen diversifier sector, a
5-cent spread as the liquidity test, ATM 50-delta calls expiring two weeks after
the report, timing and stops decided by the data, sizing inside a 5. 10%
per-name cap, and a scoring system before any pass/fail rule. Existing Sobres
equity backtests cannot prove any of this: they lack historical contract quotes,
event-time provenance and bid/ask execution.

## What changes

- **Data contracts** for point-in-time earnings events, option contracts, close
  bid/ask quotes, IV series, Greeks, market cap and sector, behind owned ports
  with capability declarations. Massive is the first adapter (options quotes
  and the Benzinga earnings feed); the port stays pluggable so a second vendor
  can be added later. Historical backfills become immutable local Parquet files
  under a request budget. Underlying stock prices keep coming from the existing
  keyless yfinance provider.
- **A frozen long-call baseline** (`iv-ramp-long-call-v1`), a pre-registered
  parameter sweep, Greeks attribution of every event's P&L, an equal-unit event
  ledger and a sleeve-explicit portfolio layer with a per-name cap.
- **Typed parameters with documented defaults** for the sleeve, per-name cap,
  training window, regime start, diversifier sector and score threshold, each
  with its default and reason in `--help` ([design.md](design.md#62-parameters-and-defaults)).
- **An optional Kelly sizing mode**, off by default, whose win probability and
  payoff odds are replayed from the name's last three to four prior events, and
  which can only reduce a position below the per-name cap. Paper only.
- **A versioned score** with recorded components, directions and weights and a
  held-out calibration table. The earlier pass/fail promotion gates are retained
  as a candidate rule for the owners to adopt after paper trading.
- **Registry-generated `options` commands**: `universe`, `calendar`, `iv`,
  `ramp`, `hedge-sector`, `scan`, `backtest`, `sweep`, `score`,
  `recommendations`, `models`, `promote`, `threshold`, `position`, with the local
  API routes and UI forms the registry derives.
- **Settings and doctor checks** for the options and earnings providers, the
  study-window start and per-run request budgets. `SOBRES_MASSIVE_API_KEY`
  already shipped in 1.3.0 (0020).
- **A written review of every place a decision fights the math, the data or the
  budget**: [contradictions.md](contradictions.md), with the resolution each
  spec assumes.

## Minimum data plan

For every part of 0018 to work, a user needs two Massive subscriptions, both
individual, non-professional use (prices fetched 28 September 2026):

| Plan | Price | Why it is required | Source |
|---|---|---|---|
| Massive Options Advanced | $199/month (20% off billed annually) | The only options tier with **Quotes** (NBBO bid/ask); 5+ years of history, which covers the March 2022 start pre-regime training needs; Flat Files for bulk backfill; Greeks/IV; daily open interest. The design buys at the ask and sells at the bid, so quotes are required. | https://massive.com/pricing?product=options |
| Massive Benzinga Earnings add-on | $99/month | Point-in-time earnings dates with `date_status` (projected or confirmed) and `last_updated`, history back to 2010-04-30. | https://massive.com/partners/benzinga, https://massive.com/docs/rest/partners/benzinga/earnings |

**Minimum: $298/month.** Cheaper tiers and what each lacks are listed in
[credentials-and-integration.md](credentials-and-integration.md). No Massive
Stocks plan is needed.

## Existing foundations and contract changes

Inspected merged base: `60f123a6f79ab2a2b803525c91ed93eaa3c47a3c` on `main`,
plus 0020 (1.3.0) for the Massive key. The React SPA, FastAPI registry routes
and SQLite backend exist; `api/jobs.py` uses an in-process worker, which is
enough for a single local user.

Reuse: 0002's conventions, `core/conventions.py` annualization and reporting
ideas, not its equity execution simulator; `core.risk.beta` for the sector
report; the yfinance fundamentals adapter for current market cap and sector,
flagged as current-only; 0009's forecasts are not evidence for an options
strategy; 0016's broker execution is whole-share equity scope and this change
adds no options orders. Release-engineering changes are independent. Planning
PR [#70](https://github.com/AI-Solutions-Lab-LLC/sobres/pull/70) carried the
18. 19 September draft; this revision supersedes its strategy, sizing and
validation sections.

## Scope and non-goals

Required POC: standard USD U.S. equity long calls, confirmed earnings, the
technology universe with an optional diversifier sector, daily research, a
realistic historical evaluation with a pre-registered sweep, a versioned score,
paper recommendations and paper position tracking, all from the local CLI.

Deferred, with their own future changes: the ATM straddle (kept in `design.md`
only as the vega-only comparison for the same events), strangles, debit
spreads, 25-delta calls, and the hold-through "IV crush" income strategy
Sharon intends to graduate to. Social sentiment is an optional licensed
experiment, never a launch dependency. No short premium, no autonomous
execution, no positions held through the announcement, no broker integration
for options, no hosted service, no multi-user workspace, no tick data, no
claim of validated profitability in this version.

## Out of scope: cloud (2026-09-28)

Owner decision, 28 September 2026: 0018 is local CLI first, with no cloud. The
earlier plan for a hosted profile (Cloud Run service and Jobs, Firestore,
Firebase / Identity Platform sign-in, GCS artifacts, Terraform, Secret Manager,
GitHub-to-GCP WIF, `deploy cloud-run`, `open --remote`, cloud backup runbooks
and hosting budgets) is dropped, along with `hosting.md` and the
`options-hosting` spec delta (git history keeps them). Closed issues #90 and #91
were the cloud slices. Code for three of those slices had already shipped in
1.2.0: the Firestore storage adapter (D1), Firebase managed sign-in (D3, ADR
0001), and `deploy cloud-run`, `secrets set|list`, `init --mode cloud`, the GCP
settings, the Terraform module and the `cloud` extra (D4). Change 0021
(`0021-local-first`) removes all of it in 2.0.0, which supersedes the two D4
tasks that were checked here; see #113 (this rewrite) and #114 (the decision to
remove the shipped cloud commands).

## Delivery and decision gates

1. Read [contradictions.md](contradictions.md) and confirm or overturn each
   resolution. Offline domain contracts and known-answer math proceed now.
2. Subscribe to the two Massive plans above before A2 live acceptance and B6.
3. Ingest a bounded historical universe; run the pre-registered sweep with the
   regime window as the held-out block.
4. Publish all results locally, including failures and the calibration table.
   Until that table exists every candidate stays in research mode.
5. Add persistent recommendation and model state and paper tracking; paper
   trade; the owners adjust the sleeve, cap and threshold parameters from what
   they see.

## Risks and proposed defaults

The data shape we need (close bid/ask per contract per session) requires
Options Advanced; the key on file today is not entitled to it (C2). The regime
window leaves roughly four scoreable seasons, too few for the statistics the
first draft promised (C3), which is why the score replaces pass/fail. A 5-cent
spread inside a $200B cap ceiling may leave a universe of a dozen names (C4).
A long call's P&L is mostly delta unless proven otherwise, so the attribution
decides what the backtest showed (C1). Stops on end-of-day data overshoot (C9).

Parameter defaults in this change are engineering starting points documented
in `--help`; none is represented as an empirically established trading edge.

## Reading order

1. [Decisions and open questions](questions.md)
2. [Contradictions to review](contradictions.md)
3. [Requirements extracted from the guide](source-analysis.md)
4. [Algorithms and architecture](design.md)
5. [Research and vendor evidence](research.md), [credentials](credentials-and-integration.md)
6. [Acceptance specs](specs/earnings-options/spec.md) and [implementation tasks](tasks.md)

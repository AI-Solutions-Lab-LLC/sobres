# Algorithms, evidence, and integration

All thresholds below are **proposed, versioned defaults** to freeze before
evaluation, not proven best practices or fitted results. The capability specs
are the acceptance contract; this design defines the initial algorithm precisely.
Revised 20 September 2026 to Sharon's decisions S1–S14 ([questions.md](questions.md));
the places where a decision fights the math, the data or the budget are argued
in [contradictions.md](contradictions.md) and only summarized here.

## 1. Data and time model

Use owned dataclasses/frames for `EarningsEventVersion`, `OptionContract`,
`OptionQuote`, `FeatureSnapshot`, `StrategyVersion`, `BacktestManifest`,
`RecommendationRevision`, and `PaperPosition`.

- Event identity: stable issuer/security ID, fiscal quarter, event version,
  announced release timestamp, BMO/AMC, source URL, confirmation status,
  `published_at`, `observed_at`, and `available_at`. BMO/AMC without a precise
  issuer time uses a conservative session boundary and an explicit uncertainty
  flag, never an invented confirmation timestamp. Estimated/unknown sessions
  cannot enter. Keep revisions; historical eligibility uses the version then known.
- Contract identity: vendor ID plus underlying security ID, expiry, right,
  strike, multiplier, deliverable, exercise style, settlement convention,
  currency and corporate-action version. MVP permits only standard USD
  100-share contracts and a standard expiry after the release chosen by the
  rule in section 2.4.
- Quote: bid/ask and sizes, underlying price and timestamps, volume/OI with
  publication times, vendor IV/Greeks with model/source, exchange session,
  ingestion time, entitlement/delay, and quality reason. Missing, stale,
  zero-bid, crossed, absent contract and closed-market are different states.
- Freeze raw-input checksums, licensed object locations, normalization version,
  calendar version, data revision cutoff and timezone. A replay resolves all
  identifiers through its immutable manifest, not today's ticker lookup.
- News/social features carry publication **and first availability** timestamps;
  late ingestion never becomes an earlier tradable observation. Store text only
  when permitted. FRED revised economic values require vintages if used as
  predictors; the baseline needs release dates, not retrospectively revised values.

All scheduling uses `America/New_York`, an exchange-session calendar with holidays
and early closes, and UTC persistence. T-1 is the last exchange session strictly
before the release's New York calendar date; T-k counts backward from there.
For both a Tuesday BMO and Tuesday AMC release, T-1 is Monday and T-2 is the
previous Friday (absent a holiday). This intentionally avoids AMC-day trading.
For a non-session release date, count earlier exchange sessions the same way.
All exits must precede the earliest plausible announced release time.

## 2. Frozen baseline `iv-ramp-long-call-v1`

One long call per event, bought during the pre-earnings window and sold before
the print. The straddle the guide leads with is a later variant
(`pre-earnings-straddle-v1`, section 5.4), kept so the vega-only version of the
same events can be compared once calls are done.

1. **Universe (S2, S8).** U.S.-listed common stock quoted in USD with standard
   100-share options. Sector is Information Technology, plus at most one
   *diversifier* sector recorded as an owner decision (section 2.9). Market
   capitalization at the signal cutoff is between `cap_min` = $5B and `cap_max`
   = $200B, both parameters; the universe command prints counts at 200B, 500B
   and no ceiling so the owners can raise the ceiling if the list is short. No
   minimum stock price. Market cap at a historical cutoff is the last reported
   shares outstanding strictly before the cutoff times the cutoff close;
   without a point-in-time share count the run is flagged `cap-as-of-today`
   (C12). Delisted and renamed securities stay in the historical ledger.
2. **Events.** Confirmed earnings events only, point-in-time as in section 1.
   The **study window** starts 20 January 2025 (S6). Pre-window history may be
   loaded for exploration and weight fitting only when the run is labelled
   `training: pre-regime` (Q17, C3); regime-only figures are always reported
   beside it.
3. **Schedule (S1, S4).** Entry day `E` and exit day `X` are counted in
   exchange sessions before the release's New York date (section 1). Both are
   sweep parameters: `E ∈ {T-15, T-10, T-7, T-5}` by default (a finer
   `T-15…T-5` grid is exploration only), `X ∈ {T-1, T-2}` with **T-1 primary**
   and T-2 the conservative sensitivity. Entry is at the close of `E` using only
   information available before that session opened; exit is at the close of
   `X`. No entry on the announcement date and no exit after it (C10). A missed
   entry fill is not replaced by a later entry.
4. **Contract (S5).** Expiry: the earliest standard expiry at least 14 calendar
   days after the release date (`expiry_rule = after_14d`); the guide's first
   expiry after the release (`first_after`) is a sensitivity. Strike: the call
   whose delta at the cutoff is nearest 0.50, using the vendor delta or the
   documented solver of section 2.7; if neither is available the strike nearest
   the underlying is used, ties to the lower strike, and the event is flagged
   `delta_unavailable`. The contract is held unchanged to exit; nothing rolls.
   A 25-delta call is reserved for the hold-through strategy and is out of scope.
5. **Liquidity (S8).** The selected call's quoted spread at the cutoff must be
   at most `spread_max` = $0.05 (absolute). `spread_max` is a sweep parameter
   over {$0.05, $0.10, $0.20, 10% of mid} because of C4; relative spread,
   open interest and the underlying's 20-session option volume are recorded and
   scored (section 3) but not gated. At execution the leg needs a positive,
   ordered bid/ask with displayed size at least the order quantity. Quote and
   underlying ages at the simulated close must be at most 60 seconds; EOD labels
   without those timestamps are research-only.
6. **Ramp history (S2).** A name needs at least **three** earlier confirmed
   events inside the study window, each fully completed and known by the
   cutoff. For each prior event, select the contract by the same expiry and
   strike rule, and measure the ramp as the change in that contract's IV from
   the same `E` to the same `X` without changing contracts. The count of
   positive ramps (0–3) and the median ramp are score inputs; fewer than three
   qualifying prior events is `insufficient_history` and ineligible. Ramp
   history is a hypothesis input, never proof of profitability.
7. **IV features.** Trailing 252 valid sessions of a consistent 30-calendar-day
   ATM IV, excluding the current observation, interpolated in total variance
   between the bracketing expiries and never extrapolated.
   `IVR = 100·(IV_now − min)/(max − min)`, `IVP = 100·count(IV_hist ≤ IV_now)/N`,
   neither clamped; a zero range, missing bracket, short history or invalid IV
   makes the feature *unavailable*, not zero. IV rank is a score component with
   a pre-registered direction (lower is better below 50), not a gate; the
   guide's "moderate IV rank" is tested, not assumed. IV from prices uses a
   documented American-option-aware solver with dividends and rates, or a
   vendor IV whose method is recorded; no European inversion relabelled as
   American, no missing rate defaulted to zero. P&L never comes from model
   values, only from observed quotes.
8. **Macro veto (S9).** Skip the event if T-1 or the planned exit is an
   officially scheduled FOMC decision, CPI, PCE or payrolls release. A calendar
   change after entry moves the exit earlier when feasible; otherwise the
   position is flagged `exit_required` and never extended.
9. **Diversifier sector (S10, C6).** A `hedge-sector` report computes each
   sector ETF's rolling 252-session beta and correlation to a technology proxy
   with `core.risk.beta`, prints them ranked, and states whether any beta is
   negative over the window. The owners record the chosen sector as a decision
   (Q15); until then the universe is technology only. The report and the UI
   call it a diversifier; "hedge" appears only if the measured beta is negative.
10. **Stops and targets (S4, S7, C9).** Evaluated at each session close from
    `E+1` to `X` against the bid, relative to the entry ask:
    `stop ∈ {none, −50%, iv_no_expansion}` and `target ∈ {none, +100%}` by
    default, with `−25%` and `+50%` in the exploration grid. `iv_no_expansion`
    exits at the first close on or after T-3 at which the held call's IV is at
    or below its entry IV — the guide's scratch rule expressed as a stop.
    Every stop-triggered exit records the overshoot beyond the stop level.
11. **Rank and abstention.** Filter by the gates above, then rank by the score
    of section 3; a tie breaks by lower spread, then stable issuer ID. Empty
    results carry reason counts. The scan shows one row per eligible event per
    entry day still ahead, so a name entering the window is visible before its
    first candidate entry day.

## 3. Scoring system (S12)

A candidate's score is a weighted sum of pre-registered components, each
normalized to 0–1 with a declared direction, computed only from information
available before the entry session opened:

| Component | Direction | Source |
|---|---|---|
| Ramp count, last three events | more positive ramps better | section 2.6 |
| Median prior ramp, IV points | larger better, capped at the 90th percentile of the training set | section 2.6 |
| Quoted spread, relative | tighter better | section 2.5 |
| Option volume, 20-session, and open interest on the contract | higher better, log-scaled | vendor |
| IV rank | closer to the lower half better; unavailable scores 0 and is flagged | section 2.7 |
| Trend: close above 20- and 50-session averages, distance to the 52-week high in ATR units | above both better; within 2% of the high with IVR over 60 worse | overlay features, section 5 |
| Macro proximity | a red day inside `E…X` worse even when not vetoed | section 2.8 |

Version 1 uses equal weights. A challenger fits the weights by ridge regression
of held-call net return on debit on the same components, inside purged training
folds only (section 4.4). Every version records its weights, its training block
and the events it saw. The report always includes a **calibration table**: score
deciles against realized median and mean net return on debit, hit rate and
event count, on the held-out block. A score is a research ordering. It becomes
a pass/fail threshold only when both owners record one (Q16); until then no
candidate is labelled actionable and every output says so.

## 4. Backtesting, sweeps and evidence

### 4.1 Event ledger

For each event the selected contract identity is fixed at entry. With
multiplier `M`, quantity `q`, commission `c` = $0.65 per contract per side:

```
gross     = q·M·(exit_bid − entry_ask)
fees      = 2·q·c                       # one leg, two contract-sides
net       = gross − fees
debit     = q·M·entry_ask + q·c         # capital committed at entry
return_on_debit = net / debit
```

Known answer: entry ask 2.40, exit bid 3.10, `M` = 100, `q` = 2 → gross $140.00,
fees $2.60, **net $137.40**, debit $481.30, return on debit 0.2855. Half-spread
stress with a $0.05 quoted spread on both sides subtracts $0.025 × 2 sides × 2
contracts × 100 = $10.00, leaving **$127.40**; the baseline already pays the
spread by buying at the ask and selling at the bid and is never charged twice.
Midpoint fills are a separate, labelled optimistic diagnostic.

Each event also carries a Greeks attribution (C1): with entry-day vega, delta,
theta and gamma, `vega·ΔIV + delta·ΔS + theta·Δt + ½·gamma·ΔS²` is compared
with the observed gross and the difference reported as residual. The report
states the share of net P&L explained by the vega term, in aggregate and by
season; a result whose profit is mostly delta is labelled so.

A missing entry means no fill. A missing exit for an entered call is
*unresolved*, never dropped and never filled at a last price; the run reports a
zero-liquidation downside bound (full debit loss) beside observed results.
Halts, early announcements and late calendar changes are recorded as breaches
with their adverse bound; hindsight never removes a position.

### 4.2 Portfolio layer (C5)

The equal-unit ledger (`q` = 1) is primary and sleeve-independent. The portfolio
layer takes an explicit positive USD `sleeve`, a `per_name_cap` defaulting to
5% and refused above 10% (S3), buys whole contracts up to the cap from
available paper cash, and processes events in deterministic date and score
order. Losses reduce cash; nothing resets. The report shows how many candidates
were unaffordable at that sleeve, the count and value of concurrent positions,
idle cash, and drawdown on daily equity marked at bids. No cohort weights, no
reserve, no sector allocation rule: the tech-versus-diversifier split is
reported, not enforced (S10). The sleeve appears in every result.

### 4.2a Optional Kelly sizing inside the cap (C13)

The per-name cap answers "what is the most one name may ever take". It does not
answer "how much of that cap this candidate's own history earns". An optional
`--sizing kelly` mode answers the second question with a fractional Kelly
budget. It is **off by default** (`--sizing fixed-cap`) because S3 makes sizing
a conversation, and it is a research and paper-trading tool that never sizes
real money.

**Edge estimate, from the same prior events the ramp history already replays.**
Take the name's last `N` in-window prior events, `3 <= N <= 4`, each fully
completed and known before the entry session opened. Replay each one under the
cell's own contract, entry and exit rule: enter at the `E` close ask, exit at
the `X` close bid, subtract $0.65 per contract per side. That yields a realized
net return on debit `r_i`, bounded below by `-1` because a long call's maximum
loss is its debit. The replay reuses section 2.6's machinery, so a name that is
`insufficient_history` for the ramp count is `kelly_unavailable` for the same
reason and by the same test.

**Parameters.** With `w` the count of `r_i > 0`:

```
p_hat = (w + 1) / (N + 2)                        # Laplace smoothing
b_hat = mean(r_i | r_i > 0) / mean(|r_i| | r_i <= 0)
f_star = p_hat - (1 - p_hat) / b_hat
f = kelly_fraction * max(f_star, 0)              # --kelly-fraction, default 0.25
```

Laplace smoothing is what stops three winning quarters from producing
`p_hat = 1` and a full-Kelly bet. Quarter Kelly is the default because `p_hat`
and `b_hat` from three or four events have wide standard errors and Kelly's
cost is asymmetric: overbetting compounds worse than underbetting.

**Application. Kelly only reduces.**

```
budget = min(f * sleeve, per_name_cap * sleeve, available_cash)
contracts = floor(budget / (ask * 100 + 0.65))
```

Every limit in section 4.2 still binds, the deterministic date-then-score
ordering is unchanged, and no `kelly_fraction` can lift a position above the
per-name cap. The equal-unit ledger stays primary and sleeve-independent, so
score calibration is computed on the same events whichever sizing mode ran.

**Unavailable is not "size it anyway".** Fewer than three replayable prior
events, no positive `r_i` (no mean win to form `b_hat`), a zero mean loss, or
`f_star <= 0` all yield `kelly_unavailable` and zero contracts in Kelly mode.
The candidate is not silently handed the cap. In `fixed-cap` mode nothing
changes, and the report counts both outcomes.

**Reporting.** Every sized row carries `p_hat`, `b_hat`, `f_star`,
`kelly_fraction`, `N` and each prior `r_i`, so a reader can recompute the
contract count by hand. `N = 3` logs at WARNING: it changes a number.

**What this is not.** Three or four quarterly observations per name is a small,
non-stationary sample, and by C1 a 50-delta call's return is mostly
`delta·ΔS`, so `p_hat` and `b_hat` partly measure past direction rather than the
ramp. Kelly's growth-optimality argument assumes repeated independent bets with
known odds, and none of those three conditions holds here. The mode is a sizing
discipline whose inputs are printed, not evidence of an edge, and it cannot make
a candidate actionable: only an owner-recorded score threshold does that.

**Later iterations, not this change.** `p_hat` is where macro and
economic-data conditioning enters: a scheduled-release regime prior, a
sector-level ramp base rate to shrink the per-name estimate toward, or the
learned challenger's calibrated probability from section 5.3. Each arrives as
its own change and must beat the replay-only `p_hat` on the held-out block of
section 4.4 before it may size anything.

### 4.3 Pre-registered sweep (S4, C8)

The default grid is `E` × `X` × `stop` × `target` × `expiry_rule` × `spread_max`
as listed in section 2 (4 × 2 × 3 × 2 × 2 × 4 = 192 cells; the spread
dimension only changes eligibility, so 48 cells of trades are evaluated
against 4 universes). Every cell is evaluated on identical events, every cell
appears in the report, and the report states the number of cells and a
multiplicity-adjusted p-value for the best cell (seeded bootstrap of the maximum
mean net return across the grid, 2,000 resamples, block length fixed before
the run). Cells are compared on the training block; the held-out block is
scored once for the cell the owners choose. A finer grid runs only with
`--exploration`, is labelled so in every artifact and cannot be cited as
evidence.

### 4.4 Chronological evaluation and leakage

Outer splits are by earnings season and frozen with the configuration hash.
All rolling features, scalers, ridge penalties, score weights and ramp history
use only earlier observations. Any event whose holding interval overlaps the
validation or test interval is purged; the embargo is at least the maximum
configured holding period (15 sessions). The last block is never touched by
selection. With the regime window this may be a single season (C3), which the
report states in words beside every held-out number. Every attempted variant
and every block boundary is persisted with the run.

### 4.5 Reporting

Two layers, always together: equal-unit event diagnostics and the chronological
portfolio simulation. Reported: attempted, eligible, filled and resolved counts
with reason codes; net expectancy; median and mean return on debit; hit rate;
worst ten events; cost drag; vega/delta/theta attribution; the calibration
table; universe size at each spread and cap threshold; segments by season,
sector, IV rank bucket, entry day and stop/target cell, each with its sample
size. Annualized figures, if shown, use daily portfolio equity and
`core/conventions.py`, never event-count annualization. Comparisons required in
every report: cash, each grid cell, conservative versus midpoint versus stress
fills, T-1 versus T-2, regime-only versus pre-regime training, and the straddle
variant on the same events once it exists. Failures stay in the report.

### 4.6 What is not claimed

No promotion gate is asserted in v1 (S12). Outputs are labelled research until
an owner-recorded threshold exists; "validated" never appears in the UI or the
CLI for this version. The gates from the 18 September draft (four held-out
seasons, 100 resolved events, 20 names, positive lower bootstrap bound, 20%
drawdown ceiling, three of four positive seasons) are retained in section 4.7
as the *candidate* pass/fail rule for the owners to adopt, revise or replace
after paper trading.

### 4.7 Candidate promotion rule (not active)

When the owners freeze a threshold: at least four held-out seasons, 100 resolved
filled events, 20 issuers; no unresolved exits or time leakage; a positive lower
95% block-bootstrap bound on conservative net return on debit; positive stress
mean; portfolio maximum drawdown at most 20% of the sleeve; positive net in at
least three of the four latest held-out seasons. Recording it is a new version
with fresh evaluation data; nothing loosens after seeing hold-out results.

## 5. Overlays, challengers and deferred variants

### 5.1 Recorded features

VIX trailing-year percentile; 20/60-session correlation and OLS beta of feature
IV changes versus VIX changes; IV minus 10/60-session historical volatility;
20/50/200-session moving averages and 5-session slopes; 14-session Wilder ATR;
trailing 52-week high/low distance in ATR units (all-time high only with full
listing history, otherwise unknown); call mid and debit as a share of spot;
event-expiry days to expiry; the latest eight completed earnings moves, defined
as the return from the last regular close before the release to the first
regular close after it. Post-event prices describe earlier events only.

### 5.2 Pre-registered overlay cuts

VIX top quartile ⇒ half size; IV/VIX correlation above 0.7 ⇒ skip; within 2% of
the trailing high with IVR over 60 ⇒ skip; bottom range decile with IVR over 70
⇒ skip; more than 2 ATR extension ⇒ half size. An overlay is retained only if it
improves conservative held-out results against the same-event baseline and is
stable across at least two seasons; a rule that never changes a trade is
reported as redundant, not as a benefit.

### 5.3 Learned challenger

Ridge regression of held-call net return on debit on pre-entry features with a
small predeclared penalty grid selected inside purged training folds; compared
with the training mean and the rule-only score; held-out calibration and error
reported. It can reorder eligible candidates and refit the score weights; it
cannot override a gate. No LLM stock picks and no automatic deployment after a
refit.

### 5.4 Deferred structures

`pre-earnings-straddle-v1` (the guide's lead structure) keeps its earlier
definition — same expiry rule, call and put at the same strike, four leg-sides
of commission, known answer $194.80 net and $114.80 under stress for asks 6+6
and bids 7+6 — and runs on the same events for the vega-only comparison of C1.
Strangles, debit spreads, 25-delta calls and the hold-through "IV crush" income
strategy each need their own change with selection, exercise and assignment
scenarios before anything is backtested.

### 5.5 Optional text features

Board and news counts, author counts, sentiment and mention z-scores follow the
earlier rules: publication and first-availability timestamps, licensed text
only, no sentiment score without a versioned model, unavailable is never zero,
and a model that needs an unavailable input abstains.

## 6. Repository placement and interfaces

| Area | Responsibility |
|---|---|
| `core/options/` | Pure feature math (IV rank/percentile, ramp, Greeks attribution), eligibility, score, session arithmetic, simulated fills and the two ledgers, sweep and evaluation; injected frames, clock values and seed; no I/O or logging |
| `data/options/`, `data/earnings/` | Owned `OptionsDataSource` and `EarningsCalendarSource` ports with capability declarations (`eod_quotes`, `iv_series`, `greeks`, `contract_reference`, `earnings_history`, `earnings_upcoming`), one adapter module per vendor, calendars, entitlement and quality normalization; vendor field names, units, pagination and auth never leave the adapter |
| `data/universe/` | Point-in-time market cap and sector resolution behind a `UniverseSource` port; the keyless yfinance fundamentals adapter (current-only, flagged) and a filings-backed adapter |
| `deploy/terraform/` and `cli/commands/deploy.py` | Terraform root and bootstrap modules for the hosted profile; the CLI wraps the `terraform` and `gcloud` binaries and never reimplements them |
| `data/storage/base.py`, `data/storage/adapters/` | Domain repositories, transactions, SQLite and limited Firestore implementations; database SDK imports only here |
| `data/artifacts/` | Artifact protocol, GCS adapter and a deterministic fake; quotes and backfills live here as Parquet, never in Firestore |
| `cli/commands/options.py` | Handlers following the existing context pattern: fetch → core → persist/publish; reused by API and Jobs; no numerical policy in adapters |
| `registry.py`, `settings.py`, `doctor.py` | One command/setting/check declaration; model validators for cross-field rules; credentials redacted; provider, terminal and cloud prerequisites diagnosed |
| Existing `api/` and `frontend/` | Auth, bounded job dispatch, rendering and forms, evidence links, recommendation and model history |

### 6.0 Command family

Every command is a registry declaration with a pydantic parameter model, a
typed result and `--format table|json|csv`; the API route and the UI form derive
from it and the parity suite fails on a missing one. Cross-field rules are
model validators. Long computations are `long_running` and take the progress
callback. Names follow the existing groups (`sobres <group> <verb>`).

| Command | Does | Notes |
|---|---|---|
| `options universe --as-of DATE [--cap-min 5e9 --cap-max 200e9 --sectors tech]` | The universe at a cutoff with counts at each cap ceiling and spread threshold | flags `cap-as-of-today`; C4, C12 |
| `options calendar --from DATE --to DATE [--tickers …]` | Confirmed and projected events with revision history | point-in-time versions |
| `options iv TICKER [--lookback 252]` | 30-day ATM IV series, IV rank, IV percentile, availability reasons | EO5 |
| `options ramp TICKER [--entry T-10 --exit T-1 --expiry after_14d]` | Ramp history per prior event under one rule | section 2.6 |
| `options hedge-sector [--proxy XLK --window 252]` | Sector ETF betas and correlations to tech | C6; prints a decision prompt, records nothing |
| `options scan [--as-of DATE] [--entry …] [--spread-max 0.05]` | Today's eligible events, one row per candidate entry day, with score components and reasons | daily job |
| `options backtest --entry T-10 --exit T-1 --stop none --target none --expiry after_14d --spread-max 0.05 [--sleeve 5000 --per-name-cap 0.05] [--training pre-regime]` | One cell: event ledger, attribution, portfolio layer | `long_running`; `--per-name-cap` above 0.10 is a usage error |
| `options sweep [--grid default\|--exploration]` | Every cell of the pre-registered grid, multiplicity-adjusted best cell, calibration table | `long_running`; exploration is labelled in every artifact |
| `options score [--version v1]` | Score components, weights, training block and the held-out calibration table | S12 |
| `options recommendations [--current\|--history]` | Published candidates with status, evidence links and the research label | OP1, OP4 |
| `options models [list\|show ID]` | Strategy and score versions with evidence and state | OP3 |
| `options promote ID` / `options threshold set SCORE` | Owner actions recorded with actor and reason; terminal-only | OP3, EO10 |
| `options position record\|list\|close` | Paper positions the users mark themselves; never a broker claim | EO8 |
| `deploy cloud-run check\|plan\|apply\|destroy` | Terraform-driven hosted profile | section 6.2; terminal-only |

Settings declared in the same change (each with a doctor check and an `obtain`
hint): `SOBRES_OPTIONS_PROVIDER` (`massive` \| `thetadata` \| `fixture`),
`SOBRES_MASSIVE_API_KEY` (secret), `SOBRES_THETADATA_USERNAME` and
`SOBRES_THETADATA_PASSWORD` (secrets; the terminal process is a runtime
dependency with its own `provider:thetadata-terminal` check),
`SOBRES_EARNINGS_PROVIDER`, `SOBRES_OPTIONS_STUDY_START` (default
`2025-01-20`), `SOBRES_OPTIONS_REQUEST_BUDGET` (per-run fetch cap), and the
hosted-profile settings from section 6.2: `SOBRES_GCP_PROJECT` and
`SOBRES_GCP_REGION` (no defaults; exit 3 naming the setting when a cloud command
needs them), `SOBRES_SECRETS_BACKEND` (`file` \| `gcp`), `SOBRES_CLOUD_ENV`
(`smoke` \| `poc`). None is read from `os.environ` directly; the existing
architecture tests enforce that.

**The CLI stays primary and the website never diverges from it.** Every
analysis the hosted site shows is a registry command JJ can run from the
terminal with identical numbers, and every new options or filings command gets
its route and view from the same declaration; the hosted allowlist removes only
terminal-only mutations (`promote`, `threshold set`, `deploy`, `secrets`) and
local-only operations, never an analysis. The parity suite fails the build on a
command missing from either surface, and a hosted view with no registry command
behind it is a build failure too.

Hosted exposure is a declared profile allowlist shared by schema, routes, forms
and parity tests. Desktop portfolio, equity, broker, settings and
database-export commands are absent from the hosted API; route-by-guess
attempts are rejected before opening local storage. The hosted startup never
opens an ephemeral default SQLite database or starts the in-process thread
worker for durable cloud jobs. New operational ports cover hosted users and
roles, shared watchlist and configuration, paper positions, runs and job
checkpoints, and publication pointers; SQLite implements them for local use,
Firestore implements only these and passes the shared conformance suite. GCS is
immutable dataset and report storage behind its own artifact port, never a
cache sidecar.

### 6.1 Massive provider adapter and extensible port

The current credential bindings, observed access gaps, conditional Alpaca OPRA
setup and required local/CI verification are in
[credentials-and-integration.md](credentials-and-integration.md). Massive remains
the selected options provider. Earnings procurement is reopened under H1b because
the owner requested a cheaper calendar; the baseline below remains until Q12 and
the adapter contract explicitly record an alternative. No second subscription is
assumed purchased or required merely because its key is available.

The port is designed against Massive's documentation first (Q12, human task H1);
procurement is reopened by S13 and contradiction C2, and a ThetaData adapter is
the second implementation the conformance suite must accept. Design the ports from Massive's options and Benzinga
Earnings documentation or live key; a port designed from the provider's
payload must still normalize the domain contract so a later adapter can be
added without leaking Massive's schema. The Massive adapter publishes a
capability declaration naming which required inputs it supplies: historical
bid/ask with sizes and timestamps, contract identity (OCC symbol or vendor ID
plus strike/expiry/right/multiplier/deliverable), corporate-action versions,
underlying quote, vendor IV/Greeks with method, OI/volume publication times,
earnings confirmation timestamps and revisions, rate limits, pagination and
history depth. One recorded-fixture conformance suite runs over every adapter;
missing capability is declared and shown as unavailable (OD1, OD6, OD9),
never emulated. Massive samples that cannot supply pre-announcement
regular-session bid/ask with timestamps cannot validate the baseline.

Earnings are quarterly in the ordinary course, but the release date and time
are not a fixed annual schedule. Fiscal calendars, 52/53-week years, weekends,
holidays, company scheduling and later changes can move an event; the release
can be before the open or after the close. The Massive Benzinga Earnings feed is
the primary calendar for the POC and must preserve `date`, `time`,
`date_status` and `last_updated` with the retrieval timestamp and raw payload.
The adapter must distinguish projected from confirmed events and retain every
revision rather than overwriting history.

The same feed must serve two explicit views: historical earnings records for
the research universe, and near-future projected/confirmed dates used for current
recommendations. The provider entitlement, actual earliest date, pagination,
and whether historical revisions are available as vintages must be verified
with a bounded probe before the backtest is accepted. A final historical event
date without its prior publication/revision history is not evidence of what was
known at an earlier simulated entry date.

For validation, sample confirmed events against the company's investor-relations
earnings release/calendar and the SEC EDGAR Form 8-K Item 2.02 filing or release
exhibit when available. The company release is the best evidence of the public
announcement time; the SEC filing is an independent filing record but can be
later than the release. Yahoo Finance may be used for an exploratory comparison
only and cannot promote an event to confirmed or supply the backtest's
point-in-time truth.

### 6.2 Terraform-driven deployment from the CLI

The hosted profile is provisioned only through Terraform, invoked by the CLI:
`sobres deploy cloud-run check|plan|apply|destroy`. The CLI shells out to the
`terraform` and `gcloud` binaries on `PATH`, at pinned minimum versions, and
streams their output. It never recreates resources with SDK calls and never
runs through HTTP or the SPA. `sobres doctor` diagnoses the cloud profile's
prerequisites: `gcloud` installed and authenticated (active account and
application-default credentials), project and region set, `terraform` inside
the pinned range, the state bucket reachable, the named Secret Manager secrets
present (existence only; values are never read) and the runtime service
accounts' IAM bindings. Every failing line carries its fix, including the exact
`gcloud` command for a missing secret.

`plan` writes a saved plan file and prints the resource summary. `apply` applies
exactly that saved plan and rejects a stale one. `destroy` runs a destroy plan,
prints every resource it will remove, requires the project ID typed back, and
leaves the artifact bucket, the backup bucket, the Firestore database and the
state bucket in place unless `--include-data` is passed and confirmed a second
time after a verified export. Secret values are never arguments to the CLI, never
Terraform inputs and never on disk: `sobres doctor --cloud` names each missing
secret, `sobres secrets set <setting>` takes it at a no-echo prompt and forwards
it from memory to `gcloud secrets versions add --data-file=-` (H2), and Terraform
manages only the secret containers and access bindings. `sobres deploy cloud-run
test --env <name>` verifies the deployed instance from the operator's machine:
health, an allowlisted sign-in with the operator's `gcloud` identity token, a
rejected unlisted identity, and a bounded read journey through the hosted API;
`sobres open --remote <name>` opens the hosted site. The project and region come
from `SOBRES_GCP_PROJECT` and `SOBRES_GCP_REGION`, which have no defaults. [hosting.md](hosting.md) lists
the module layout and the practices it must follow.

### 6.3 Alpaca integration reference

Use the official Alpaca Python SDK documentation as the integration reference:
<https://alpaca.markets/sdks/python/>. Account entitlements and dataset coverage
still need separate verification. When using the existing 0016 paper-broker
profile, use the maintained `alpaca-py` SDK and
its documented client/request models as the integration reference. Do not
reverse-engineer dashboard requests or invent a parallel HTTP client. Pin the
SDK version, isolate it behind the repository-owned broker port, and preserve
the existing paper/live boundary: paper credentials use
`https://paper-api.alpaca.markets`, live credentials are out of scope for this
POC, and the app must never imply that a paper recommendation became a broker
order without an observed response.

The implementation task must consult the SDK's authentication, trading-client,
account, order, position and error-handling documentation; record the exact
SDK version and endpoint in the adapter; and add recorded paper fixtures plus a
bounded paper-account smoke test. The Alpaca key ID and secret are supplied by
the owner through Secret Manager under H0, never committed or passed as CLI
arguments.

For an optional future Alpaca options data adapter, use `OptionHistoricalDataClient`
and the market-data host, explicitly declaring the requested feed. Do not treat
indicative quotes as OPRA or a paper-account success as market-data entitlement.
Alpaca earnings-calendar support has not been verified; do not invent an endpoint.
Neither this reference nor the credential audit expands 0018 into options order
execution. See H1a/H1b for the separate data and earnings procurement decisions.

## 7. Model/recommendation publication

Publish artifacts first under immutable IDs, verify checksums, then atomically
commit a revision/current pointer. Uncommitted
objects are harmless orphans removed only after a grace period. A revision carries
event/model IDs, contracts, as-of times, expiration/deadline, gate reasons, size,
max debit/loss, evidence summary, missing inputs and research disclaimer.

Lifecycle: candidate → published → revised/invalidated/expired; paper positions
separately open/closed/overdue. New event times invalidate unsafe old revisions;
links always show current status and retain history. Model states are
draft/evaluated/rejected/promoted/retired with evidence and owner audit trail.

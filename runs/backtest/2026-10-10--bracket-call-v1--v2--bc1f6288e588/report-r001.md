# Backtest: bracket-call-v1 v2

0028 scan-report bracket calls, held through the pre-earnings IV ramp

## 1. Run

| Field | Value |
|---|---|
| Run id | `bc1f6288e588` |
| Created (UTC) | 2026-10-10 03:05 |
| Strategy file sha256 | `1af5f328604e01fd85434c9de7d5adb27505d7a2339e4027918496e699ec8d69` |
| Window (release dates) | 2023-10-01 to 2026-09-30 |
| Selection seasons | 2023Q4, 2024Q1, 2024Q2, 2024Q3, 2024Q4, 2025Q1, 2025Q2, 2025Q3, 2025Q4, 2026Q1 |
| Held-out seasons | 2026Q2, 2026Q3 |
| Purged by the 21-day embargo | 6 events |
| Universe | cap_max 200000000000.0, cap_min 5000000000.0, index sp500, market us, names 425, sectors all |
| Data flags | cap-as-of-today, earnings-latest-version, index-as-of-today, sector-as-of-today, replay-selection-only, retrospective, snapshot-quote-provenance-requires-audit, coverage_imbalance |
| Data fingerprint | `e75f588b9cfc81ff5af5f3adc4f21afd3670b6343bf8d9e6c283cf7e9d3ed121` |
| Optimizer / trials / objective | none / 3 / mean_return_lcb |
| Seed | 20261008 |
| sobres / git | 2.6.0 / `806ea80` |
| Provider requests this run | 0 |

## 2. Verdict

**research/inconclusive**

- portfolio-level multiplicity and independent confirmation unavailable
- held-out seasons not opened
- reality-check p is not below 0.05
- deflated Sharpe is not above 0.95
- probability of backtest overfitting is not below 0.5
- underpowered: fewer resolved events than needed for a 5% edge
- data limitation: cap-as-of-today
- data limitation: earnings-latest-version
- data limitation: index-as-of-today
- data limitation: sector-as-of-today
- data limitation: replay-selection-only
- data limitation: retrospective
- data limitation: snapshot-quote-provenance-requires-audit
- data limitation: coverage_imbalance

## 3. Strategy and as-is parameters

For every confirmed earnings event with a known session (BO/AC), on the 0028 report date
(11 NYSE sessions before the session in which the market reacts) take the bracketing calls
on the first expiry 10 or more sessions after the release: the largest strike below the
close (ITM) and the smallest strike above it (OTM). Buy one contract of each at the ask at
the next session's close, and sell at the bid at the close of the session before the
reaction session (the 0028 target date). Names with an ex-dividend date before expiry, or
fewer than three prior events with a measured IV ramp, are skipped, as the report does.
Every GICS sector is in the universe; the technology-only rule is gone (0030).

| # | Parameter | As-is | Search space | Meaning |
|---|---|---|---|---|
| 1 | `leg` | bracket | bracket, itm, otm | Calls bought: both bracket legs, or one. |
| 2 | `entry_offset` | 10 | 6, 7, 8, 9, 10 | Entry fill, sessions before the reaction session (10 = the session after the report). |
| 3 | `exit_offset` | 1 | 1, 2, 3 | Scheduled exit, sessions before the reaction session (1 = the 0028 target date). |
| 4 | `fill` | ask_bid | ask_bid, mid, mid_quarter_spread | Cost assumption: ask in and bid out (honest default), mid, or mid plus or minus a quarter spread. |
| 5 | `take_profit` | none | none, bs_target, +50%, +100% | Early exit seen at a close and filled at the next close; bs_target sells once the bid reaches the 0028 Black-Scholes target price. |
| 6 | `stop_loss` | none | none, -30%, -50% | Stop seen at a close on the exit mark, filled at the next close. |
| 7 | `min_ramp_points` | none | none, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0 | Enter only when the median IV ramp of the last three events is at least this many IV points; none keeps negative ramps, as the 0028 report does. |
| 8 | `max_rel_spread` | none | none, 0.10, 0.25 | Skip a leg whose spread over mid at the cutoff is wider than this. |
| 9 | `dividend_policy` | exclude | exclude, include | exclude skips names with an ex-dividend date before expiry (0028); include trades them without a target price. |
| 10 | `expiry_rule` | after_10bd | after_10bd | Expiry of the bracket: the first listed expiry 10 or more sessions after the release (fixed in v1). |

## 4. Sample

- `excluded:atomic_entry_unavailable`: 1
- `excluded:dividend`: 13
- `excluded:insufficient_history`: 80
- `excluded:no_close`: 2
- `excluded:provider_error`: 2
- `excluded:request_budget_exhausted`: 1269
- `unresolved:no_exit_quote`: 1

## 5. Baseline: the strategy as it runs today

### As-is parameters, selection seasons

| Measure | Value |
|---|---|
| Inference | Stopped run: partial descriptive results only. |
| Portfolio metrics | Portfolio risk metrics unavailable without a funded daily equity path. |
| Unweighted mean / weight effective n | -21.2% / 118.8 |
| Events / resolved / unresolved / excluded | 1494 / 126 / 1 / 1367 |
| Trades (legs) resolved | 252 |
| Weighted mean return on debit (n = resolved) | -21.0% |
| Exploratory 95% CI (whole quarters, block=2) | n/a to n/a |
| One-sided p, H0: mean <= 0 | n/a |
| t-statistic (unavailable: dependent event sample) | n/a |
| Standard deviation | 58.5% |
| p5 / p25 / p50 / p75 / p95 | -88.3% / -68.4% / -31.9% / +9.6% / +68.7% |
| Unweighted win rate (iid Wilson 95%, descriptive) | 32.5% (25.0% to 41.1%) |
| Expected profit per event (1 contract per leg) | $-248.88 (sd $1,119.03) |
| Profit per $1,000 of debit | $-183.55 |
| Sum of individual trade P&L (not an account return) | $-30,407.60 |
| Profit factor | 0.45 |
| CVaR 5% (mean of worst 5% of events) | -93.6% |
| Worst / best event | -99.3% / +321.7% |
| Seasons / mean P&L per season | 2 / n/a |
| Sharpe per season (annualized) | n/a (n/a) |
| Sortino per season | n/a |
| Funded portfolio max drawdown (unavailable) | n/a |
| Worst season P&L | n/a |
| One-year P&L, p5 / p25 / p50 / p75 / p95 (4 seasons resampled) | n/a / n/a / n/a / n/a / n/a |
| Mean if every unresolved event lost its whole debit | -21.5% |

#### By season

| Group | n | Mean | Median |
|---|---|---|---|
| 2023Q4 | 83 | -26.2% | -34.9% |
| 2024Q1 | 43 | -11.6% | -19.5% |

#### By leg

| Group | n | Mean | Median |
|---|---|---|---|
| ITM | 126 | -20.1% | -27.6% |
| OTM | 126 | -23.6% | -36.1% |

#### By sector

| Group | n | Mean | Median |
|---|---|---|---|
| Communication Services | 7 | +0.5% | +13.1% |
| Consumer Discretionary | 10 | -1.4% | -1.6% |
| Consumer Staples | 9 | -1.5% | -4.3% |
| Energy | 4 | -70.0% | -72.6% |
| Financials | 17 | -26.9% | -32.8% |
| Health Care | 16 | -15.7% | -36.6% |
| Industrials | 18 | -40.3% | -40.3% |
| Information Technology | 20 | +0.2% | +5.9% |
| Materials | 10 | -21.9% | -24.1% |
| Real Estate | 9 | -64.7% | -74.2% |
| Utilities | 6 | -22.1% | -13.4% |

#### Black-Scholes target price (0028) against the realized exit

n = 252 scheduled exits; bias (exit minus target) $-0.07; mean absolute error $3.26; exit at or above target 42.9%.

## 6. Sample size and power

From the baseline: sigma 57.3%, 69 events per season, intraclass correlation 0.0148, design effect 2.01. Resolved n = 126, effective n = 63. Minimum detectable edge at alpha 0.05 one-sided, power 80%: 18.0%.

| Edge to detect | Events needed (iid) | Events needed (with design effect) | Have |
|---|---|---|---|
| +2% | 5,076 | 10,202 | 126 |
| +5% | 813 | 1,633 | 126 |
| +10% | 204 | 409 | 126 |

underpowered at a 5% edge

Planning sensitivity (unequal-cluster m* = sum(n_q²)/N; fitted ICC is unstable with few quarters). These event-count approximations do not make a two-quarter holdout adequately powered.

| Assumed ICC | Design effect | Events for 5% edge |
|---|---|---|
| 0.0 | 1.00 | 813 |
| 0.005 | 1.34 | 1090 |
| 0.01 | 1.68 | 1368 |
| 0.02 | 2.37 | 1923 |

## 7. Search

3 trials, ranked by `mean_return_lcb`. Top 10, every cost assumption shown for sensitivity:

| # | state | leg | entry_offset | exit_offset | fill | take_profit | stop_loss | min_ramp_points | max_rel_spread | dividend_policy | expiry_rule | n | mean | p25 | p50 | p75 | p95 | objective |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | request_budget_exhausted | bracket | 10 | 1 | ask_bid | none | none | none | none | exclude | after_10bd | 126 | -21.0% | -68.4% | -31.9% | +9.6% | +68.7% | n/a |
| 1 | request_budget_exhausted | bracket | 10 | 1 | mid | none | none | none | none | exclude | after_10bd | 126 | -9.1% | -56.0% | -22.0% | +21.1% | +77.3% | n/a |
| 2 | request_budget_exhausted | bracket | 10 | 1 | mid_quarter_spread | none | none | none | none | exclude | after_10bd | 126 | -15.3% | -60.3% | -27.3% | +14.2% | +74.5% | n/a |
## 8. Overfitting diagnostics

Unavailable: aligned funded portfolio returns are not stored. Event rows cannot supply confirmatory RC, DSR or PBO. Adaptive searches remain descriptive.

## 9. Held-out seasons

Not opened. Run `sobres backtest holdout <run>` once to open them.

## 10. Leakage controls

| Control | Status | Proof |
|---|---|---|

## 11. Data caveats

- Index membership is today's list (survivorship bias): names that left the index are missing, names that joined late are included for seasons before they joined.
- Market cap and sector are today's values (cap-as-of-today, sector-as-of-today).
- Earnings dates are the calendar's latest version of each event, not the version known at the cutoff; only confirmed events with a known BMO/AMC session are used.
- Fills use historical close quotes. Legacy cached timestamps cannot be verified; no intraday fills, no queue position, one contract per leg.
- Unresolved events (no quote on a needed session) are not in the means; the report also gives a bound retaining realized legs and losing the debit of unresolved funded legs.
- Replay of retained selection inputs: 681d56ce9503
- Resolved weighted frame coverage 8.5%; resolved-only means may have nonresponse bias.

---

Research only, not investment advice. Simulated fills at end-of-day quotes; past results do not predict future ones.

## 12. Sampling and monitoring

Data mode: retrospective. See [sample.md](sample.md) for candidate inclusion probabilities and weights. Weighting represents the sampled frame, not historical index members missing from it.

Statistical early stopping is unavailable without a validated quarterly portfolio series; event means and ordinary p-values never trigger it. Deterministic feasibility and quote-budget stops remain active. Stopped runs are incomplete and unranked.

Run status: `request_budget_exhausted`.

```json
[
  {
    "completed": 150,
    "decision": "continue",
    "quarter": "2023Q4",
    "remaining": 1350,
    "requests": 728,
    "resolved": 83
  }
]
```

## 13. Reproduce and query

`sobres backtest report bc1f6288e588` restores the stored revision bytes. [SQL queries](queries.sql); [trials](trials.md); [bundle index](README.md).

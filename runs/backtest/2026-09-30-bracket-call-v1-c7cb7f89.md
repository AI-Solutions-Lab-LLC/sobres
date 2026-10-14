# Backtest: bracket-call-v1 v1

0028 scan-report bracket calls, held through the pre-earnings IV ramp

## 1. Run

| Field | Value |
|---|---|
| Run id | `c7cb7f89a5c4` |
| Created (UTC) | 2026-10-09 03:21 |
| Strategy file sha256 | `1af5f328604e01fd85434c9de7d5adb27505d7a2339e4027918496e699ec8d69` |
| Window (release dates) | 2023-10-01 to 2026-09-30 |
| Selection seasons | 2023Q4, 2024Q1, 2024Q2, 2024Q3, 2024Q4, 2025Q1, 2025Q2, 2025Q3, 2025Q4, 2026Q1 |
| Held-out seasons | 2026Q2, 2026Q3 |
| Purged by the 21-day embargo | 29 events |
| Universe | cap_max 200000000000.0, cap_min 5000000000.0, index sp500, market us, names 440, sectors all |
| Data flags | cap-as-of-today, earnings-latest-version, index-as-of-today, sector-as-of-today |
| Data fingerprint | `445ba72ef17002265662d6589e4eab5b4e614ea285b09129de11503b3a76a84e` |
| Optimizer / trials / objective | optuna-tpe / 147 / mean_return_lcb |
| Seed | 20261008 |
| sobres / git | 2.6.0 / `b36b003` |
| Provider requests this run | 73 |

## 2. Verdict

**research/inconclusive**

- held-out seasons not opened
- reality-check p is not below 0.05
- deflated Sharpe is not above 0.95
- underpowered: fewer resolved events than needed for a 5% edge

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

- `excluded:dividend`: 390
- `excluded:insufficient_history`: 1264
- `excluded:load_error`: 29
- `excluded:no_close`: 13
- `excluded:no_expiry`: 27
- `excluded:provider_error`: 32
- `unresolved:no_entry_quote`: 21
- `unresolved:no_exit_quote`: 39

## 5. Baseline: the strategy as it runs today

### As-is parameters, selection seasons

| Measure | Value |
|---|---|
| Events / resolved / unresolved / excluded | 4291 / 2476 / 60 / 1755 |
| Trades (legs) resolved | 4952 |
| Mean return on debit (n = resolved) | -12.5% |
| 95% CI of the mean (block bootstrap) | -16.3% to -8.7% |
| One-sided p, H0: mean <= 0 | 1.0000 |
| t-statistic (iid, cross-check) | -11.68 |
| Standard deviation | 53.5% |
| p5 / p25 / p50 / p75 / p95 | -83.6% / -50.8% / -20.1% / +16.4% / +78.3% |
| Win rate (Wilson 95%) | 35.7% (33.8% to 37.6%) |
| Expected profit per event (1 contract per leg) | $-207.42 (sd $1,767.67) |
| Profit per $1,000 of debit | $-100.99 |
| Total simulated P&L | $-513,580.60 |
| Profit factor | 0.60 |
| CVaR 5% (mean of worst 5% of events) | -90.0% |
| Worst / best event | -99.3% / +355.6% |
| Seasons / mean P&L per season | 10 / $-51,358.06 |
| Sharpe per season (annualized) | -0.99 (-1.98) |
| Sortino per season | -0.73 |
| Max drawdown of cumulative P&L, 1 contract per leg | $520,717.80 |
| Worst season P&L | $-155,339.20 |
| One-year P&L, p5 / p25 / p50 / p75 / p95 (4 seasons resampled) | $-381,618.80 / $-273,811.35 / $-199,994.80 / $-128,119.20 / $-30,912.00 |
| Mean if every unresolved event lost its whole debit | -14.6% |

#### By season

| Group | n | Mean | Median |
|---|---|---|---|
| 2023Q4 | 245 | -24.4% | -38.3% |
| 2024Q1 | 213 | +4.1% | -1.7% |
| 2024Q2 | 254 | -14.6% | -18.4% |
| 2024Q3 | 256 | +2.2% | -11.6% |
| 2024Q4 | 259 | -9.4% | -19.9% |
| 2025Q1 | 218 | -15.6% | -21.3% |
| 2025Q2 | 261 | -5.9% | -11.0% |
| 2025Q3 | 264 | -16.7% | -24.3% |
| 2025Q4 | 277 | -29.8% | -36.6% |
| 2026Q1 | 229 | -12.1% | -22.0% |

#### By leg

| Group | n | Mean | Median |
|---|---|---|---|
| ITM | 2476 | -12.2% | -18.2% |
| OTM | 2476 | -12.5% | -23.6% |

#### By sector

| Group | n | Mean | Median |
|---|---|---|---|
| Communication Services | 97 | -11.0% | -18.1% |
| Consumer Discretionary | 277 | -9.1% | -17.1% |
| Consumer Staples | 130 | -4.8% | -12.3% |
| Energy | 70 | -27.7% | -44.6% |
| Financials | 352 | -16.4% | -24.2% |
| Health Care | 371 | -14.9% | -21.3% |
| Industrials | 370 | -10.7% | -20.0% |
| Information Technology | 431 | -8.1% | -13.6% |
| Materials | 97 | -22.9% | -29.8% |
| Real Estate | 193 | -22.0% | -28.6% |
| Utilities | 88 | +3.3% | -6.3% |

#### Black-Scholes target price (0028) against the realized exit

n = 4944 scheduled exits; bias (exit minus target) $0.88; mean absolute error $4.23; exit at or above target 49.7%.

## 6. Sample size and power

From the baseline: sigma 53.5%, 248 events per season, intraclass correlation 0.0357, design effect 9.80. Resolved n = 2476, effective n = 253. Minimum detectable edge at alpha 0.05 one-sided, power 80%: 8.4%.

| Edge to detect | Events needed (iid) | Events needed (with design effect) | Have |
|---|---|---|---|
| +2% | 4,420 | 43,316 | 2,476 |
| +5% | 708 | 6,931 | 2,476 |
| +10% | 177 | 1,733 | 2,476 |

underpowered at a 5% edge

## 7. Search

147 trials, ranked by `mean_return_lcb`. Top 10, every cost assumption shown for sensitivity:

| # | state | leg | entry_offset | exit_offset | fill | take_profit | stop_loss | min_ramp_points | max_rel_spread | dividend_policy | expiry_rule | n | mean | p25 | p50 | p75 | p95 | objective |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 145 | cost_sensitivity | bracket | 10 | 1 | mid | none | none | none | none | exclude | after_10bd | 2476 | +6.6% | -37.6% | -2.0% | +39.5% | +112.2% | 0.0376 |
| 99 | complete | itm | 6 | 1 | ask_bid | bs_target | none | 4.0 | 0.10 | include | after_10bd | 791 | -2.5% | -25.7% | -5.4% | +16.8% | +62.0% | -0.0504 |
| 90 | complete | itm | 6 | 1 | ask_bid | bs_target | -50% | 3.0 | 0.10 | include | after_10bd | 956 | -2.9% | -26.7% | -5.8% | +15.9% | +62.1% | -0.0517 |
| 94 | complete | itm | 6 | 1 | ask_bid | bs_target | -50% | 4.0 | 0.10 | include | after_10bd | 792 | -2.7% | -26.1% | -5.5% | +16.8% | +61.9% | -0.0518 |
| 123 | complete | itm | 6 | 1 | ask_bid | +50% | -30% | 4.0 | 0.10 | include | after_10bd | 792 | -2.6% | -32.7% | -9.3% | +22.7% | +73.9% | -0.0539 |
| 101 | complete | itm | 6 | 1 | ask_bid | bs_target | -30% | 4.0 | 0.10 | include | after_10bd | 792 | -3.0% | -27.1% | -6.1% | +15.9% | +60.8% | -0.0542 |
| 141 | complete | itm | 6 | 1 | ask_bid | +50% | -50% | 4.0 | 0.10 | include | after_10bd | 792 | -2.5% | -31.7% | -6.8% | +23.2% | +72.3% | -0.0543 |
| 51 | complete | itm | 6 | 1 | ask_bid | none | none | 4.0 | 0.10 | include | after_10bd | 791 | -2.5% | -31.7% | -7.3% | +22.5% | +67.9% | -0.0551 |
| 106 | complete | itm | 6 | 1 | ask_bid | bs_target | none | 3.0 | 0.10 | exclude | after_10bd | 847 | -3.3% | -25.3% | -6.1% | +15.2% | +61.9% | -0.0570 |
| 126 | complete | itm | 6 | 1 | ask_bid | +50% | none | 3.0 | 0.10 | exclude | after_10bd | 847 | -3.0% | -31.9% | -8.7% | +21.4% | +75.6% | -0.0577 |

Best trial: #99, parameters `leg=itm`, `entry_offset=6`, `exit_offset=1`, `fill=ask_bid`, `take_profit=bs_target`, `stop_loss=none`, `min_ramp_points=4.0`, `max_rel_spread=0.10`, `dividend_policy=include`, `expiry_rule=after_10bd`

### Best trial #99

| Measure | Value |
|---|---|
| Events / resolved / unresolved / excluded | 4291 / 791 / 1 / 3499 |
| Trades (legs) resolved | 791 |
| Mean return on debit (n = resolved) | -2.5% |
| 95% CI of the mean (block bootstrap) | -6.4% to +1.5% |
| One-sided p, H0: mean <= 0 | 0.9005 |
| t-statistic (iid, cross-check) | -1.89 |
| Standard deviation | 37.5% |
| p5 / p25 / p50 / p75 / p95 | -57.8% / -25.7% / -5.4% / +16.8% / +62.0% |
| Win rate (Wilson 95%) | 41.7% (38.3% to 45.2%) |
| Expected profit per event (1 contract per leg) | $-50.87 (sd $796.93) |
| Profit per $1,000 of debit | $-40.26 |
| Total simulated P&L | $-40,240.30 |
| Profit factor | 0.72 |
| CVaR 5% (mean of worst 5% of events) | -70.3% |
| Worst / best event | -96.1% / +289.3% |
| Seasons / mean P&L per season | 10 / $-4,024.03 |
| Sharpe per season (annualized) | -0.48 (-0.96) |
| Sortino per season | -0.47 |
| Max drawdown of cumulative P&L, 1 contract per leg | $51,709.10 |
| Worst season P&L | $-19,542.80 |
| One-year P&L, p5 / p25 / p50 / p75 / p95 (4 seasons resampled) | $-43,074.50 / $-26,493.70 / $-14,048.10 / $-3,961.50 / $9,209.30 |
| Mean if every unresolved event lost its whole debit | -2.6% |

## 8. Overfitting diagnostics

| Measure | Value | Pass if |
|---|---|---|
| Reality-check p over 145 trials at the honest cost | 1.0000 | < 0.05 |
| Deflated Sharpe ratio | 0.000 (SR -0.0672, SR0 0.1954) | > 0.95 |
| Probability of backtest overfitting (252 CSCV splits) | 0.365 | < 0.5 |

## 9. Held-out seasons

Not opened. Run `sobres backtest holdout <run>` once to open them.

## 10. Leakage controls

| Control | Status | Proof |
|---|---|---|
| Strategy reads only through a point-in-time view | enforced | tests/core/test_backtest_lab.py::test_bh8_read_after_cutoff_raises |
| Post-cutoff data cannot change an entry decision | property-tested | ::test_bh9_perturbing_post_cutoff_data_changes_no_decision |
| Entry fills strictly after the cutoff session | enforced | ::test_bh10_fill_is_never_on_the_cutoff_session |
| Bracket and target price chosen from report-date data only | by construction | core/backtest_lab/bracket_call.py::target_price |
| Ramp uses only prior events completed before the report date | by construction | core/options/features.py::ramp_history (cutoff = report date) |
| Optimizer never sees held-out seasons | enforced | ::test_bh25_optimizer_never_sees_holdout_events |
| Selection events within 21 days of the held-out block purged | enforced | core/backtest_lab/harness.py::split |
| Held-out seasons opened once | enforced | tests/cli/test_backtest.py::test_bh35 |
| Multiplicity across trials | reported | reality check, deflated Sharpe, PBO |

## 11. Data caveats

- Index membership is today's list (survivorship bias): names that left the index are missing, names that joined late are included for seasons before they joined.
- Market cap and sector are today's values (cap-as-of-today, sector-as-of-today).
- Earnings dates are the calendar's latest version of each event, not the version known at the cutoff; only confirmed events with a known BMO/AMC session are used.
- Fills are end-of-day close quotes (last NBBO at or before 16:00 New York); no intraday fills, no queue position, one contract per leg.
- Unresolved events (no quote on a needed session) are not in the means; the report also gives the mean if each lost its whole debit.
- index sp500: 503 S&P 500 constituents as of 2026-10-03 (https://en.wikipedia.org/wiki/List_of_S&P_500_companies); membership is as of that date, not point-in-time, so names that left the index earlier are not considered

---

Research only, not investment advice. Simulated fills at end-of-day quotes; past results do not predict future ones.

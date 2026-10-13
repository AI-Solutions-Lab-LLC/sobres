# Backtest: bracket-call-v1 v1

0028 scan-report bracket calls, held through the pre-earnings IV ramp

## 1. Run

| Field | Value |
|---|---|
| Run id | `a367b8a908f5` |
| Created (UTC) | 2026-10-09 03:04 |
| Strategy file sha256 | `e842336d53e19876a45ca2aabb7f9c981486233f4d7c386f93452787208d4dd2` |
| Window (release dates) | 2023-10-01 to 2026-09-30 |
| Selection seasons | 2023Q4, 2024Q1, 2024Q2, 2024Q3, 2024Q4, 2025Q1, 2025Q2, 2025Q3, 2025Q4, 2026Q1 |
| Held-out seasons | 2026Q2, 2026Q3 |
| Purged by the 21-day embargo | 29 events |
| Universe | cap_max 200000000000.0, cap_min 5000000000.0, index sp500, market us, names 440, sectors all |
| Data flags | cap-as-of-today, earnings-latest-version, index-as-of-today, sector-as-of-today |
| Data fingerprint | `81205413a3ba49fc1b5358f84863baa7c4484a148b86588ea1c8f96f27e5f2c0` |
| Optimizer / trials / objective | optuna-tpe / 142 / mean_return_lcb |
| Seed | 20261008 |
| sobres / git | 2.6.0 / `3ef54ee` |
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
| 5 | `take_profit` | none | none, bs_target, +50%, +100% | Close-evaluated early exit; bs_target sells once the bid reaches the 0028 Black-Scholes target price. |
| 6 | `stop_loss` | none | none, -30%, -50% | Close-evaluated stop on the exit mark. |
| 7 | `min_ramp_points` | 0.0 | 0.0, 1.0, 2.0, 3.0, 4.0, 5.0 | Enter only when the median IV ramp of the last three events is at least this many IV points. |
| 8 | `max_rel_spread` | none | none, 0.10, 0.25 | Skip a leg whose spread over mid at the cutoff is wider than this. |
| 9 | `dividend_policy` | exclude | exclude, include | exclude skips names with an ex-dividend date before expiry (0028); include trades them without a target price. |
| 10 | `expiry_rule` | after_10bd | after_10bd | Expiry of the bracket: the first listed expiry 10 or more sessions after the release (fixed in v1). |

## 4. Sample

- `excluded:dividend`: 390
- `excluded:insufficient_history`: 1263
- `excluded:load_error`: 29
- `excluded:no_close`: 13
- `excluded:no_expiry`: 27
- `excluded:provider_error`: 38
- `excluded:ramp_below_minimum`: 185
- `unresolved:no_entry_quote`: 20
- `unresolved:no_exit_quote`: 36

## 5. Baseline: the strategy as it runs today

### As-is parameters, selection seasons

| Measure | Value |
|---|---|
| Events / resolved / unresolved / excluded | 4291 / 2290 / 56 / 1945 |
| Trades (legs) resolved | 4580 |
| Mean return on debit (n = resolved) | -11.5% |
| 95% CI of the mean (block bootstrap) | -15.2% to -7.7% |
| One-sided p, H0: mean <= 0 | 1.0000 |
| t-statistic (iid, cross-check) | -10.31 |
| Standard deviation | 53.4% |
| p5 / p25 / p50 / p75 / p95 | -83.3% / -49.4% / -19.5% / +17.8% / +78.4% |
| Win rate (Wilson 95%) | 36.7% (34.7% to 38.7%) |
| Expected profit per event (1 contract per leg) | $-191.44 (sd $1,809.59) |
| Profit per $1,000 of debit | $-90.99 |
| Total simulated P&L | $-438,399.00 |
| Profit factor | 0.64 |
| CVaR 5% (mean of worst 5% of events) | -89.7% |
| Worst / best event | -99.3% / +355.6% |
| Seasons / mean P&L per season | 10 / $-43,839.90 |
| Sharpe per season (annualized) | -0.95 (-1.91) |
| Sortino per season | -0.72 |
| Max drawdown of cumulative P&L, 1 contract per leg | $447,401.80 |
| Worst season P&L | $-133,854.80 |
| One-year P&L, p5 / p25 / p50 / p75 / p95 (4 seasons resampled) | $-325,175.85 / $-235,451.30 / $-170,049.00 / $-105,100.05 / $-18,555.80 |
| Mean if every unresolved event lost its whole debit | -13.6% |

#### By season

| Group | n | Mean | Median |
|---|---|---|---|
| 2023Q4 | 211 | -22.8% | -37.4% |
| 2024Q1 | 197 | +6.2% | -0.2% |
| 2024Q2 | 246 | -14.5% | -18.2% |
| 2024Q3 | 251 | +1.0% | -11.7% |
| 2024Q4 | 254 | -9.9% | -20.8% |
| 2025Q1 | 209 | -14.6% | -21.2% |
| 2025Q2 | 251 | -4.5% | -8.8% |
| 2025Q3 | 233 | -15.3% | -24.1% |
| 2025Q4 | 243 | -27.7% | -34.7% |
| 2026Q1 | 195 | -12.5% | -23.6% |

#### By leg

| Group | n | Mean | Median |
|---|---|---|---|
| ITM | 2290 | -11.1% | -17.5% |
| OTM | 2290 | -11.5% | -21.9% |

#### By sector

| Group | n | Mean | Median |
|---|---|---|---|
| Communication Services | 95 | -10.4% | -18.1% |
| Consumer Discretionary | 258 | -8.1% | -15.3% |
| Consumer Staples | 120 | -4.3% | -12.3% |
| Energy | 56 | -31.4% | -45.9% |
| Financials | 303 | -14.9% | -21.8% |
| Health Care | 352 | -13.9% | -21.2% |
| Industrials | 349 | -9.8% | -19.9% |
| Information Technology | 425 | -7.9% | -13.6% |
| Materials | 86 | -19.9% | -26.4% |
| Real Estate | 171 | -19.9% | -26.3% |
| Utilities | 75 | +4.5% | -4.7% |

#### Black-Scholes target price (0028) against the realized exit

n = 4572 scheduled exits; bias (exit minus target) $0.92; mean absolute error $4.35; exit at or above target 49.7%.

## 6. Sample size and power

From the baseline: sigma 53.4%, 229 events per season, intraclass correlation 0.0319, design effect 8.27. Resolved n = 2290, effective n = 277. Minimum detectable edge at alpha 0.05 one-sided, power 80%: 8.0%.

| Edge to detect | Events needed (iid) | Events needed (with design effect) | Have |
|---|---|---|---|
| +2% | 4,403 | 36,388 | 2,290 |
| +5% | 705 | 5,823 | 2,290 |
| +10% | 177 | 1,456 | 2,290 |

underpowered at a 5% edge

## 7. Search

142 trials, ranked by `mean_return_lcb`. Top 10, every cost assumption shown for sensitivity:

| # | state | leg | entry_offset | exit_offset | fill | take_profit | stop_loss | min_ramp_points | max_rel_spread | dividend_policy | expiry_rule | n | mean | p25 | p50 | p75 | p95 | objective |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 140 | cost_sensitivity | bracket | 10 | 1 | mid | none | none | 0.0 | none | exclude | after_10bd | 2290 | +7.4% | -35.7% | -0.4% | +39.9% | +111.8% | 0.0453 |
| 94 | complete | otm | 9 | 1 | ask_bid | +50% | none | 5.0 | 0.10 | include | after_10bd | 598 | +0.1% | -37.5% | -3.2% | +45.2% | +78.1% | -0.0353 |
| 89 | complete | otm | 9 | 1 | ask_bid | +50% | none | 5.0 | 0.10 | exclude | after_10bd | 546 | +0.3% | -38.1% | -3.2% | +46.8% | +80.2% | -0.0363 |
| 99 | complete | otm | 9 | 1 | ask_bid | +50% | none | 4.0 | 0.10 | include | after_10bd | 746 | -0.8% | -39.5% | -4.2% | +43.7% | +77.7% | -0.0436 |
| 123 | complete | otm | 9 | 1 | ask_bid | +50% | none | 3.0 | 0.10 | include | after_10bd | 861 | -0.8% | -40.9% | -4.2% | +48.1% | +77.9% | -0.0439 |
| 73 | complete | otm | 9 | 1 | ask_bid | +50% | -50% | 5.0 | 0.10 | exclude | after_10bd | 546 | -0.8% | -50.5% | -4.8% | +46.1% | +80.2% | -0.0460 |
| 125 | complete | otm | 10 | 1 | ask_bid | +50% | none | 3.0 | 0.10 | include | after_10bd | 861 | -1.3% | -44.4% | -7.2% | +51.0% | +83.1% | -0.0488 |
| 83 | complete | bracket | 9 | 1 | ask_bid | +50% | none | 5.0 | 0.10 | exclude | after_10bd | 696 | -2.1% | -38.2% | -7.0% | +31.2% | +73.2% | -0.0520 |
| 45 | complete | itm | 9 | 1 | ask_bid | +50% | none | 5.0 | 0.10 | exclude | after_10bd | 597 | -1.9% | -37.0% | -6.9% | +30.9% | +71.8% | -0.0525 |
| 42 | complete | itm | 9 | 1 | ask_bid | +50% | none | 5.0 | 0.10 | include | after_10bd | 651 | -1.9% | -36.5% | -7.1% | +27.9% | +71.6% | -0.0525 |

Best trial: #94, parameters `leg=otm`, `entry_offset=9`, `exit_offset=1`, `fill=ask_bid`, `take_profit=+50%`, `stop_loss=none`, `min_ramp_points=5.0`, `max_rel_spread=0.10`, `dividend_policy=include`, `expiry_rule=after_10bd`

### Best trial #94

| Measure | Value |
|---|---|
| Events / resolved / unresolved / excluded | 4291 / 598 / 0 / 3693 |
| Trades (legs) resolved | 598 |
| Mean return on debit (n = resolved) | +0.1% |
| 95% CI of the mean (block bootstrap) | -5.6% to +5.9% |
| One-sided p, H0: mean <= 0 | 0.5072 |
| t-statistic (iid, cross-check) | 0.05 |
| Standard deviation | 49.3% |
| p5 / p25 / p50 / p75 / p95 | -75.9% / -37.5% / -3.2% / +45.2% / +78.1% |
| Win rate (Wilson 95%) | 47.3% (43.4% to 51.3%) |
| Expected profit per event (1 contract per leg) | $1.50 (sd $555.50) |
| Profit per $1,000 of debit | $1.63 |
| Total simulated P&L | $895.60 |
| Profit factor | 1.01 |
| CVaR 5% (mean of worst 5% of events) | -83.4% |
| Worst / best event | -95.0% / +176.2% |
| Seasons / mean P&L per season | 10 / $89.56 |
| Sharpe per season (annualized) | -0.01 (-0.02) |
| Sortino per season | -0.01 |
| Max drawdown of cumulative P&L, 1 contract per leg | $16,266.70 |
| Worst season P&L | $-10,178.70 |
| One-year P&L, p5 / p25 / p50 / p75 / p95 (4 seasons resampled) | $-20,336.30 / $-7,764.30 / $1,507.10 / $9,768.90 / $19,679.70 |
| Mean if every unresolved event lost its whole debit | n/a |

## 8. Overfitting diagnostics

| Measure | Value | Pass if |
|---|---|---|
| Reality-check p over 140 trials at the honest cost | 0.9740 | < 0.05 |
| Deflated Sharpe ratio | 0.000 (SR 0.0021, SR0 0.2508) | > 0.95 |
| Probability of backtest overfitting (252 CSCV splits) | 0.242 | < 0.5 |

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

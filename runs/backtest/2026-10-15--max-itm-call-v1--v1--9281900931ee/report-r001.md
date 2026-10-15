# Backtest: max-itm-call-v1 v1

0031 max in-the-money call, fixed take-profit and stop, out by S-1

## 1. Run

> **The universe was chosen by today's spreads (2026-10-14 universe file): names that were liquid in the past and are not now are left out, so results may look better than live trading.**

> **price_basis: intraday (entries at the report's closing mid; exits at the NBBO mid at or before 12:00 and 15:00 ET, else the last trade)**

| Field | Value |
|---|---|
| Run id | `9281900931ee` |
| Created (UTC) | 2026-10-15 20:03 |
| Strategy file sha256 | `26771e5ab0d37008bead34fd0cc8c2e92ace05d89af538bb2cab5cbba19854e1` |
| Window (release dates) | 2023-10-01 to 2026-09-30 |
| Selection seasons | 2023Q4, 2024Q1, 2024Q2, 2024Q3, 2024Q4, 2025Q1, 2025Q2, 2025Q3, 2025Q4, 2026Q1 |
| Held-out seasons | 2026Q2, 2026Q3 |
| Purged by the 21-day embargo | 0 events |
| Universe | cap_max None, cap_min None, market us, names 9, price_basis intraday, sectors all, universe_file {'path': 'runs\\liquid-universe\\2026-10-14.json', 'date': '2026-10-14', 'sha256': '8a6365ed437a6462b73962bd0f4854ec7889b9e19db3d81b0f293bb79f80dbc1'} |
| Data flags | cap-as-of-today, earnings-latest-version, retrospective, sector-as-of-today, universe-by-todays-spreads, coverage_imbalance |
| Data fingerprint | `0f3e15d8777ddd5d38eda457b3c8ee6f683ed2f3b2c41e2d6b8dafe4ce5a2564` |
| Optimizer / trials / objective | none / 2 / mean_return_lcb |
| Seed | 20261008 |
| sobres / git | 2.8.0 / `b097035` |
| Provider requests this run | 1,124 |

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
- data limitation: retrospective
- data limitation: sector-as-of-today
- data limitation: universe-by-todays-spreads
- data limitation: coverage_imbalance

## 3. Strategy and as-is parameters

For every confirmed earnings event with a known session (BO/AC) whose ticker is in the
--universe-file (names whose calls near the money quoted within $0.05 on the day that file was
made), at the close 11 NYSE sessions before the reaction session (0028's report day: T-11 for a
release before the open, T-10 after the close) take the max in-the-money call: the highest
strike below the close on the first listed expiry 10 or more sessions after the release. Its
target is the 0028 Target Call Price from that close. Buy at that close's mid plus $0.025 when
the target is above the mid, for the fewest whole contracts whose premium is at least $1,000.
Sell at the first 12:00 or 15:00 ET check from the next session at which the mark is at or above
entry + 75% of (target - entry), or at or below 70% of the entry, else at 15:00 on S-1; the fill
is the mark minus $0.025, with $0.65 per contract per side. A mark is the NBBO mid at or before
the check, else the last trade; without intraday data every check is a session's close and the
run says so. Names with an ex-dividend date before expiry, or fewer than three prior events
with a measured IV ramp, are skipped, as the 0028 report does.

| # | Parameter | As-is | Search space | Meaning |
|---|---|---|---|---|
| 1 | `take_profit_share` | 0.75 | 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0 | Share of the max projected profit (target minus entry) at which the call is sold. |
| 2 | `stop_loss` | 0.3 | 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5 | Loss on the entry price at which the call is sold. |
| 3 | `entry_offset` | 11 | 9, 10, 11 | Entry at a close, sessions before the reaction session; 11 is the report's own close (T-11 BO / T-10 AC). At most 11: the contract and target come from that close. |
| 4 | `fill` | half_spread | half_spread, mid_raw | Cost: the mark plus or minus half the gate's $0.05 spread (honest default), or the raw mark (a labelled sensitivity). |

## 4. Sample

- `excluded:dividend`: 3
- `excluded:insufficient_history`: 33
- `excluded:no_close`: 1
- `excluded:no_projected_profit`: 36
- `excluded:no_scan_quote`: 2
- `excluded:no_strike`: 1

## 5. Baseline: the strategy as it runs today

### As-is parameters, selection seasons

| Measure | Value |
|---|---|
| Inference | Unavailable: fewer than ten resolved quarters. |
| Portfolio metrics | Portfolio risk metrics unavailable without a funded daily equity path. |
| Unweighted mean / weight effective n | -8.1% / 12.0 |
| Events / resolved / unresolved / excluded | 88 / 12 / 0 / 76 |
| Trades (legs) resolved | 12 |
| Weighted mean return on debit (n = resolved) | -8.1% |
| Exploratory 95% CI (whole quarters, block=2) | n/a to n/a |
| One-sided p, H0: mean <= 0 | n/a |
| t-statistic (unavailable: dependent event sample) | n/a |
| Standard deviation | 17.8% |
| p5 / p25 / p50 / p75 / p95 | -37.3% / -11.5% / -2.5% / +1.8% / +9.7% |
| Unweighted win rate (iid Wilson 95%, descriptive) | 33.3% (13.8% to 60.9%) |
| Expected profit per event (1 contract per leg) | $-89.07 (sd $193.67) |
| Profit per $1,000 of debit | $-82.93 |
| Sum of individual trade P&L (not an account return) | $-1,068.80 |
| Profit factor | 0.20 |
| CVaR 5% (mean of worst 5% of events) | -38.7% |
| Worst / best event | -38.7% / +14.5% |
| Seasons / mean P&L per season | 8 / n/a |
| Sharpe per season (annualized) | n/a (n/a) |
| Sortino per season | n/a |
| Funded portfolio max drawdown (unavailable) | n/a |
| Worst season P&L | n/a |
| One-year P&L, p5 / p25 / p50 / p75 / p95 (4 seasons resampled) | n/a / n/a / n/a / n/a / n/a |
| Mean if every unresolved event lost its whole debit | n/a |

#### By season

| Group | n | Mean | Median |
|---|---|---|---|
| 2023Q4 | 1 | -4.0% | -4.0% |
| 2024Q1 | 1 | +0.9% | +0.9% |
| 2024Q2 | 2 | -19.4% | -19.4% |
| 2024Q3 | 2 | +6.2% | +6.2% |
| 2024Q4 | 2 | -14.1% | -14.1% |
| 2025Q1 | 2 | +0.8% | +0.8% |
| 2025Q2 | 1 | -2.5% | -2.5% |
| 2025Q3 | 1 | -38.7% | -38.7% |

#### By leg

| Group | n | Mean | Median |
|---|---|---|---|
| ITM:intraday | 12 | -8.1% | -2.5% |

#### By sector

| Group | n | Mean | Median |
|---|---|---|---|
| Communication Services | 8 | -14.0% | -3.3% |
| Financials | 3 | +5.9% | +5.8% |
| Real Estate | 1 | -3.0% | -3.0% |

#### Sized trades: at least $1,000 of premium each, commissions on top

Trades are unequal (one contract may cost up to almost $2,000), so the dollar results and the premium-weighted return sit beside the per-trade statistics.

| Measure | Value |
|---|---|
| Trades | 12 |
| Total premium | $12,809.50 |
| Total P&L | $-1,068.80 |
| Premium-weighted return (total P&L / total premium) | -8.3% |
| Peak open trades | 2 |
| Peak premium deployed | $2,164.00 |

| Event | Entry | Exit | Contracts | Premium | P&L | Return on premium |
|---|---|---|---|---|---|---|
| SNAP-2023Q3 | 2023-10-10 | 2023-10-11 | 9 | $1,084.50 | $-43.20 | -4.0% |
| SNAP-2023Q4 | 2024-01-23 | 2024-01-24 | 6 | $1,134.00 | $10.20 | +0.9% |
| SNAP-2024Q1 | 2024-04-11 | 2024-04-15 | 8 | $1,128.00 | $-410.40 | -36.4% |
| SOFI-2024Q1 | 2024-04-12 | 2024-04-23 | 11 | $1,001.00 | $-25.30 | -2.5% |
| SOFI-2024Q2 | 2024-07-15 | 2024-07-16 | 13 | $1,040.00 | $152.10 | +14.6% |
| SNAP-2024Q2 | 2024-07-18 | 2024-07-19 | 6 | $1,125.00 | $-22.80 | -2.0% |
| SNAP-2024Q3 | 2024-10-15 | 2024-10-21 | 8 | $1,096.00 | $-374.40 | -34.2% |
| SOFI-2024Q3 | 2024-10-14 | 2024-10-15 | 12 | $1,068.00 | $62.40 | +5.8% |
| SNAP-2024Q4 | 2025-01-21 | 2025-01-22 | 9 | $1,026.00 | $46.80 | +4.6% |
| RITM-2024Q4 | 2025-01-22 | 2025-01-23 | 24 | $1,020.00 | $-31.20 | -3.1% |
| SNAP-2025Q1 | 2025-04-14 | 2025-04-15 | 7 | $1,043.00 | $-26.60 | -2.6% |
| SNAP-2025Q2 | 2025-07-22 | 2025-07-25 | 8 | $1,044.00 | $-406.40 | -38.9% |

## 6. Sample size and power

From the baseline: sigma 17.8%, 2 events per season, intraclass correlation 0.0000, design effect 1.00. Resolved n = 12, effective n = 12. Minimum detectable edge at alpha 0.05 one-sided, power 80%: 12.8%.

| Edge to detect | Events needed (iid) | Events needed (with design effect) | Have |
|---|---|---|---|
| +2% | 490 | 490 | 12 |
| +5% | 79 | 79 | 12 |
| +10% | 20 | 20 | 12 |

underpowered at a 5% edge

Planning sensitivity (unequal-cluster m* = sum(n_q²)/N; fitted ICC is unstable with few quarters). These event-count approximations do not make a two-quarter holdout adequately powered.

| Assumed ICC | Design effect | Events for 5% edge |
|---|---|---|
| 0.0 | 1.00 | 79 |
| 0.005 | 1.00 | 79 |
| 0.01 | 1.01 | 79 |
| 0.02 | 1.01 | 80 |

## 7. Search

2 trials, ranked by `mean_return_lcb`. Top 10, every cost assumption shown for sensitivity:

| # | state | take_profit_share | stop_loss | entry_offset | fill | n | mean | p25 | p50 | p75 | p95 | objective |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | too_few_trades | 0.75 | 0.3 | 11 | half_spread | 12 | -8.1% | -11.5% | -2.5% | +1.8% | +9.7% | n/a |
| 1 | cost_sensitivity | 0.75 | 0.3 | 11 | mid_raw | 12 | -3.4% | -7.6% | +1.9% | +9.1% | +16.1% | n/a |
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
- Resolved weighted frame coverage 13.6%; resolved-only means may have nonresponse bias.

---

Research only, not investment advice. Simulated fills at end-of-day quotes; past results do not predict future ones.

## 12. Sampling and monitoring

Data mode: retrospective. See [sample.md](sample.md) for candidate inclusion probabilities and weights. Weighting represents the sampled frame, not historical index members missing from it.

Statistical early stopping is unavailable without a validated quarterly portfolio series; event means and ordinary p-values never trigger it. Deterministic feasibility and quote-budget stops remain active. Stopped runs are incomplete and unranked.

Run status: `complete`.

```json
[]
```

## 13. Reproduce and query

`sobres backtest report 9281900931ee` restores the stored revision bytes. [SQL queries](queries.sql); [trials](trials.md); [bundle index](README.md).

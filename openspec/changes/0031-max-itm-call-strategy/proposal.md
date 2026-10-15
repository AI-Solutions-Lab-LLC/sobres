---
change: 0031-max-itm-call-strategy
depends_on: [0018-pre-earnings-options-poc, 0026-us-listed-universe, 0027-timeouts-and-index-universe, 0028-daily-earnings-report, 0029-excel-template-exports, 0030-backtesting-harness]
status: proposed
---

# 0031. Max in-the-money call on all NYSE and NASDAQ names: one rule set, traded and backtested

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/199 (implementation). Spec review: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/200.
Owner decisions: [questions.md](questions.md) (2026-10-14).
Predecessors: [0018](../0018-pre-earnings-options-poc/) (strategy, $0.05 gate, paper state),
[0026](../0026-us-listed-universe/) and [0027](../0027-timeouts-and-index-universe/) (listing
gate, `--index`), [0028](../0028-daily-earnings-report/) (reaction session, bracket,
`after_10bd`, target call price), [0029](../0029-excel-template-exports/) (workbooks, tracker),
[0030](../0030-backtesting-harness/) (named strategies, replay, reports).

This is a planning change. None of the commands or scenarios below exist until its
implementation PR lands.

## Outcome

One rule set is used for the daily scan, the paper trade and the backtest:

| Rule | Setting |
|---|---|
| Universe | Every common stock with a primary listing on the **NYSE** or **NASDAQ**, any market cap |
| Liquidity gate | The Largest ITM and Smallest OTM calls on the chosen expiry both quote a spread of **$0.05 or less** at the report day's close, which is also the entry. The contract bought must pass as well |
| Contract | The **max in-the-money call**: always the highest strike below the close (0028's Largest ITM) |
| Expiry | 0028's `after_10bd`: the earliest listed expiry 10 or more sessions after the release. No fallback |
| Scan | 0028's report day, **11 sessions before the reaction session**: **T-11** for a release before the open, **T-10** after the close (D13) |
| Entry | At **that day's close**, at the report's closing mid, when the target is above it: the report is that day's buy list (D13) |
| Take profit | Option price at or above entry + **75%** of the max projected profit fixed at entry |
| Stop loss | Option price at or below **70%** of the entry price (a 30% loss) |
| Checks | **12:00 and 15:00 ET** each session after the entry (exits only) |
| Time stop | **15:00 ET** on the session before the reaction session (T-1) |
| Backtest size | **At least $1,000** of premium per trade, with the fewest whole contracts that reach it |
| Backtest universe | The names that pass the $0.05 gate in a liquidity scan made today |
| Backtest prices | Mid at the check time, else the last trade before it, from intraday data. Without intraday data, the daily close, labelled an approximation |

```bash
sobres options scan-report --out runs/options-scan-report         # the day's buy list, at the close
sobres options check --at 12:00                                    # exits
sobres options check --at 15:00                                    # exits; on S-1 the time exit
sobres options liquid-universe --out runs/liquid-universe          # today's $0.05 names
sobres backtest run max-itm-call-v1 --universe-file runs/liquid-universe/2026-10-14.json \
    --start 2025-01-20 --seed 20261014
```

## Why

The backtest has to test the trade the owners make. Today they differ on four points. The
daily scan uses the Nasdaq-100 inside a $5B–$200B band, while the backtest uses the S&P 500.
The trade buys both bracket legs. The entry is one session earlier. The position is held to
the scheduled exit with no intraday stop or target. The owners also want a wider universe,
filtered by option liquidity instead of company size: a tight spread is what makes the
trade cheap to enter and exit.

## What changes

1. **`--index nyse-nasdaq`**: a bundled snapshot of every NYSE and NASDAQ common stock (ETFs,
   test issues, rights, warrants, units and preferreds excluded), refreshed by a script from the
   Nasdaq Trader symbol directory, as 0027 does for index constituents. It is the default for
   `options scan-report`, `options check`, `options liquid-universe` and the new strategy.
2. **No cap band by default** for those commands. `--cap-min`/`--cap-max` still narrow it.
3. **The report is the day's buy list (D13).** It keeps 0028's timing (reaction session 11
   sessions after the run date, ramp window `S-11` to `S-1`, target date `S-1`), and its
   candidates are bought at the run date's close. JSON `buy` carries the entry decision.
4. **The $0.05 spread gate** on the report day's closing NBBO for the Largest ITM, the
   Smallest OTM and the contract bought. A failure is the Exclude Reason
   `Spread Wide: <group>`, and the row's option columns stay filled so the owners can see
   the quotes.
5. **The max ITM contract**: always 0028's Largest ITM, named in the table and in JSON as
   `buy`. The workbook template's columns do not change.
6. **`options check --at 12:00|15:00`**: a registry command that reads current quotes and
   says, for each open paper position, `hold`, `take_profit`, `stop_loss` or `time_exit`.
   It never records a position or a closure and never places an order.
7. **Saved at record:** `options position record` also stores the target call price and the
   max projected profit, so later checks use the values fixed at entry.
8. **An intraday quote read** on the options port, `quote_at(contract_ids, at)`: the
   current NBBO live, and the NBBO at or before `at` (else the last trade) historically.
   Massive implements it; the fixture source records it; the conformance suite covers it.
9. **`options liquid-universe`**: today's liquidity scan over `nyse-nasdaq`, writing a dated
   JSON list of the names that pass the gate on a fixed reference expiry.
10. **Strategy `max-itm-call` v1** in `core/backtest_lab/`, with `strategies/max-itm-call-v1.toml`.
    It enters at the report close and replays the exits at the 12:00 and 15:00 checks, with
    `--universe-file` taking
    the liquidity scan. Fills cost half the gate's spread, $0.025, per side plus commission.
11. **At-least-$1,000 sizing** for the `max-itm-call` backtest. It replaces 0018's sleeve
    and per-name cap for this strategy's replay only; `options check` does not size.
    The backtest reports dollar P&L per trade and in total, and return on the premium paid.
12. **Skill and docs:** the `options-scan-report` skill runs the checks, and documents a
    local scheduler for 12:00 and 15:00 ET. `docs/` and `CHANGELOG.md` describe the change.

## Non-goals

- Placing orders, recording positions automatically, or recording closures. sobres stays
  research and paper only (0018 EO8, 0016's broker execution is separate).
- Cloud scheduling (0021). The checks run on the owner's machine, at the times they set.
- Point-in-time option liquidity. The backtest universe is today's liquid names; the report
  says so (Risks).
- Historical NBBO spreads in the backtest. The gate is applied once, today; the replay does
  not re-test past spreads.
- Puts, spreads, both bracket legs, or a roll through earnings.
- Changing `bracket-call-v1`. It stays as registered, for comparison.

## Risks

- **Survivorship and look-ahead bias.** Choosing names by today's spreads leaves out
  names that were liquid then and are not now (delisted, acquired, gone thin). Results
  will likely look better than live trading. Every backtest report states this in its
  headline, not in a footnote (non-negotiable 4).
- **Request volume.** `nyse-nasdaq` holds about 6,000 names. The daily scan reads chains only
  for names with an event at `S-11` (tens per day), but `options liquid-universe` reads one
  chain per name. It is bounded by 0025's request budget, checkpoints, and resumes.
- **Intraday data entitlement.** Live checks need current quotes; a delayed feed is labelled
  with its delay. Historical NBBO at a time of day may not be in the Massive plan; the backtest
  then uses the last trade, then the daily close, and labels each fill with its source.
- **Mid fills flatter results.** The half-spread cost ($0.025 per side) is on by default. A
  sensitivity run without it is labelled as such.
- **Unequal trade sizes.** Whole contracts put each trade's premium between $1,000 and just
  under $2,000 (two contracts at $9.975 cost $1,995). Dollar totals lean toward the larger
  trades, so the report also gives return on premium per trade and the premium-weighted return.
- **A 75% target on a small projected profit.** A target price barely above the entry gives a
  tiny take-profit level. An entry whose max projected profit is zero or negative is not
  taken (`No Projected Profit`).

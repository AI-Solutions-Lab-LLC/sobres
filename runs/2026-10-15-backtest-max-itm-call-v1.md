# sobres backtest: max-itm-call-v1 on today's $0.05 universe, 2026-10-15

First complete run of the 0031 strategy (the max in-the-money call, bought at the scan report's
close, T-11 before the open / T-10 after the close, sold at 75% of the projected profit, a 30%
stop, or 15:00 ET on S-1). Research only: nothing here is a trade.

## Bottom line

- **Only 9 of 5,615 NYSE and NASDAQ names pass the $0.05 gate** on both bracket calls today:
  BBD, F, NAT, NLY, NOK, RIG, RITM, SNAP, SOFI. The gate is very strict, and it favours
  low-priced names whose option quotes are a penny or two wide.
- **12 trades in three years, mean −8.1% per trade** after the half-spread cost, −3.4% at the
  raw mid. Premium-weighted −8.3% ($−1,068.80 on $12,809.50 of premium). Win rate 4 of 12.
- **Most events are not entered**: 36 of 88 project no profit at the report close (the
  target, from today's IV plus the ramp, is not above the mid), 33 lack three prior events.
- **Verdict: research/inconclusive.** Twelve trades cannot detect any edge (about 86 are needed
  for a 5% one). The universe is chosen by today's spreads, which flatters results. This run
  says the rules work end to end; it does not say the strategy makes money.

## Run

| | |
|---|---|
| sobres | 2.8.0 from branch `feat/0031-max-itm-call`, `.venv` editable install |
| Liquid universe | `sobres options liquid-universe --out runs/liquid-universe` (scan date 2026-10-14, about 70 minutes) |
| Backtest | `sobres backtest run max-itm-call-v1 --universe-file runs/liquid-universe/2026-10-14.json --data-mode retrospective --sample-per-quarter 0 --max-requests 60000 --monitor off --out runs/backtest` |
| Window | releases 2023-10-01 to 2026-09-30; held-out seasons 2026Q2 and 2026Q3 not opened |
| Price basis | intraday: entry at the report's closing mid, exits at the NBBO mid at 12:00 and 15:00 ET |
| Provider requests | 1,124 option quote requests for the backtest |
| Run id | `9281900931ee` ([report](backtest/2026-10-15--max-itm-call-v1--v1--9281900931ee/report-r001.md)) |

## Liquid universe (2026-10-14)

| Outcome | Names |
|---|---|
| pass | 9 |
| spread_wide | 2,822 |
| no_expiry (no monthly expiry 10+ sessions out, mostly no listed options) | 2,197 |
| no_strike | 545 |
| provider_error | 39 |
| no_close | 3 |

File: [`liquid-universe/2026-10-14.json`](liquid-universe/2026-10-14.json).

## Events

| Outcome | Events |
|---|---|
| resolved (traded) | 12 |
| no_projected_profit | 36 |
| insufficient_history | 33 |
| dividend | 3 |
| no_scan_quote | 2 |
| no_strike | 1 |
| no_close | 1 |

Ten of the twelve trades are SNAP or SOFI; three losses of 34% to 39% (stops that gapped)
outweigh the small gains.

## Problems hit

- The first attempt applied the bracket strategy's $5B–$200B cap band (7 names), against 0031
  MX2. Fixed on the branch (the generated CLI passes every default, so the defaults now mean
  "no band" for `max-itm-call`), and rerun; the earlier bundle was discarded.

## Next

- Widen the gate (for example $0.10) or allow a per-name spread rule, to give the backtest
  enough events; both are spec changes.
- Rerun after earnings season adds events; open the held-out seasons once a candidate rule is
  chosen.

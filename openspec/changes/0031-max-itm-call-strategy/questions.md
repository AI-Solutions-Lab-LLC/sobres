# Owner decisions (2026-10-14)

Answers given in conversation on 2026-10-14, with how this change applies them. Every reading
the change assumed (A1 to A8) is now confirmed or withdrawn; each names the scenario that pins it.

| # | Topic | Owner's answer | Applied as |
|---|---|---|---|
| D1 | Universe | All of NASDAQ and all of the NYSE, regardless of market cap. | `--index nyse-nasdaq`, no cap band by default (MX1, MX2). |
| D2 | Liquidity | Buy only when the bid-ask spread is at most $0.05 (pennies, not percent), for the max ITM and min OTM options on an expiry set beforehand. Confirmed with A3: only stocks whose calls closest to the money quote within $0.05. | Gate on Largest ITM and Smallest OTM, the bought contract being the Largest ITM, compared in cents (MX4). |
| D3 | Gate timing | On the scan date and at entry; $0.05 is the maximum at any point where we enter or decide to enter. | Scan-date closing NBBO, then the live NBBO at the 12:00 entry check (MX4, MX11). |
| D4 | Contract | Buy only max ITM calls. (The first answer added the exactly-at-the-money call within a 1% tolerance; D12 replaces that.) | The highest strike below the close (MX3). |
| D5 | Expiry | Owner asked for a recommendation. | Keep 0028's `after_10bd`, no fallback expiry. Recommended because the position never holds through the print, so a later expiry decays less during the hold (design 2). |
| D6 | Entry | T-9 for releases before the open, T-8 for releases after the close. Replaced by D13. | Superseded. |
| D7 | Exit | Sell at 75% of the max projected profit; stop loss at 30%; sell at T-1 if neither happens. Max projected profit is fixed at entry. | Levels on the option price, fixed at entry (MX6–MX9). |
| D8 | Check times | Hourly at first, then limited to 12:00 and 15:00 ET. | Two checks per session (MX6, MX10). |
| D9 | Backtest universe | Scan today for names with a $0.05 spread and backtest only those. | `options liquid-universe` and `--universe-file` (MX12, MX13). |
| D10 | Backtest prices | Mid or last; no historical bid-ask. | Mid at or before the check time when quotes exist, else the last trade, else the daily close as a labelled approximation (MX14). |
| D11 | Sizing | First "weight each trade by its cash value", withdrawn; then $1,000 plus or minus 5%, replaced by: a $1,000 minimum, with no more contracts than needed to get closest to $1,000. | The fewest whole contracts whose premium is at least $1,000; never skipped for size (MX18, MX19). |
| D12 | Contract, revised | Always the highest ITM strike (replaces the 1% at-the-money rule and its tie-break, A4). | 0028's Largest ITM, `max { K : K < close }` in cents; a strike equal to the close is not bought (MX3, MXR2). |

| D13 | Timing, revised (2026-10-15) | Back to 0028's T-11 before the open / T-10 after the close for the report, the backtest and everywhere; the IV ramp in line with it. The report is for purchases of that day, bought at that day's close. | Report membership and ramp window at `S-11` (0028 unchanged); entry at the report close at the closing mid; `options check` decides exits only; the backtest enters at the `S-11` close, `entry_offset` 9 to 11 (MX5, MXR1, MXR3, MX8, MX14). |
| D14 | Spec matches code (2026-10-15) | Document the check's reasons, the quote age and the open choices. | `not_managed` for pre-0031, `--strategy none` or no target above entry; `age_min` is the quote's age (MX11); `position record` defaults to `--strategy max-itm-call` with `--target-price`; the time exit falls back to the recorded exit deadline (design 7). |

## Confirmed readings (2026-10-14)

| # | Reading | Pinned by |
|---|---|---|
| A1 | Withdrawn: the scan stays at 0028's `S-11` and the entry is its close (D13). | MX5 |
| A2 | T-1 is `S-1`, the 0028 target date: the day before a BO release, and the release day itself (15:00, before the after-close print) for an AC release. | MX9 |
| A3 | "NYSE" means NYSE proper. NYSE American and NYSE Arca listings are out. | MX1 |
| A4 | Withdrawn: there is no 1% band, so no tie-break (D12). | MX3 |
| A5 | The take-profit and stop compare the mid at the check time live, the same price the backtest uses. With the $0.05 gate, mid and bid differ by at most $0.025 per share. | MX6 |
| A6 | Backtest fills pay $0.025 per side (half the gate's maximum spread, so the worst ask and bid the gate allows) plus 0018's $0.65 commission. | MX15 |
| A7 | The liquidity scan's reference expiry is the earliest standard monthly expiry 10 or more sessions after the scan date. | MX12 |
| A8 | The $1,000 minimum is on the premium only; commissions are charged on top. | MX18 |

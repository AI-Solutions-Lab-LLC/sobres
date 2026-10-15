# Owner decisions (2026-10-14)

Answers given in conversation on 2026-10-14, with how this change applies them. Rows marked
**assumed** are readings the owner has not confirmed yet; each names the scenario that pins it.

| # | Topic | Owner's answer | Applied as |
|---|---|---|---|
| D1 | Universe | All of NASDAQ and all of the NYSE, regardless of market cap. | `--index nyse-nasdaq`, no cap band by default (MX1, MX2). |
| D2 | Liquidity | Buy only when the bid-ask spread is at most $0.05 (pennies, not percent), for the max ITM and min OTM options on an expiry set beforehand. | Gate on Largest ITM, Smallest OTM and the bought contract, compared in cents (MX4). |
| D3 | Gate timing | On the scan date and at entry; $0.05 is the maximum at any point where we enter or decide to enter. | Scan-date closing NBBO, then the live NBBO at the 12:00 entry check (MX4, MX11). |
| D4 | Contract | Buy only max ITM calls. When possible, buy the exactly-at-the-money call instead, also called max ITM. Tolerance 1%. | Nearest strike within 1% of the close; else the highest strike below it (MX3). |
| D5 | Expiry | Owner asked for a recommendation. | Keep 0028's `after_10bd`, no fallback expiry. Recommended because the position never holds through the print, so a later expiry decays less during the hold (design 2). |
| D6 | Entry | T-9 for releases before the open, T-8 for releases after the close. | Both are `S-9`, with `S` the reaction session (MX5). |
| D7 | Exit | Sell at 75% of the max projected profit; stop loss at 30%; sell at T-1 if neither happens. Max projected profit is fixed at entry. | Levels on the option price, fixed at entry (MX6–MX9). |
| D8 | Check times | Hourly at first, then limited to 12:00 and 15:00 ET. | Two checks per session (MX6, MX10). |
| D9 | Backtest universe | Scan today for names with a $0.05 spread and backtest only those. | `options liquid-universe` and `--universe-file` (MX12, MX13). |
| D11 | Sizing | First "weight each trade by its cash value", withdrawn; then each investment is $1,000 plus or minus 5%. | Whole contracts nearest $1,000 of premium, kept only within $950–$1,050, else `size_out_of_band` (MX18). |
| D10 | Backtest prices | Mid or last; no historical bid-ask. | Mid at or before the check time when quotes exist, else the last trade, else the daily close as a labelled approximation (MX14). |

## Assumed, to confirm

| # | Reading | Why | Pinned by |
|---|---|---|---|
| A1 | The scan runs after the close of `S-10`, the session before entry. | Entry is at 12:00 on `S-9`; the scan needs a close to price from. 0028's report runs at `S-11` today. | MX5 |
| A2 | T-1 is `S-1`, the 0028 target date: the day before a BO release, and the release day itself (15:00, before the after-close print) for an AC release. | It keeps 0028's target date and the projected profit on the same day as the exit. | MX9 |
| A3 | "NYSE" means NYSE proper. NYSE American and NYSE Arca listings are out. | The owner named the NYSE. Arca lists mostly ETFs, which are excluded anyway. | MX1 |
| A4 | Ties within the 1% band go to the lower strike (in the money). | "Max in the money" leans ITM. | MX3 |
| A5 | The take-profit and stop compare the mid at the check time live, the same price the backtest uses. | One price for both, as D10 asks. | MX6 |
| A6 | Backtest fills pay $0.025 per side (half the gate's spread) plus 0018's $0.65 commission. | Non-negotiable 4: costs on by default. | MX15 |
| A8 | The $950–$1,050 band is on the premium only; commissions are charged on top. A price with no whole-contract size in the band is skipped, never sized outside it. | "Investment" read as the option premium. | MX18 |
| A7 | The liquidity scan's reference expiry is the earliest standard monthly expiry 10 or more sessions after the scan date. | A name has no earnings date to anchor `after_10bd` on a scan of the whole universe. | MX12 |

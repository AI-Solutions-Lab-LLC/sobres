# Design

The owner's decisions are in [questions.md](questions.md) (D1 to D12, assumptions A1 to A8).
The spec deltas are the contract. This file says how, and what was rejected.

Notation follows 0028: `S` is the reaction session (the release date for a BO release on a
session; the first session after it otherwise), `S-n` is `n` NYSE sessions before `S`
(0018 `SessionCalendar`), and times are New York (ET).

## 1. Universe: `--index nyse-nasdaq`

A bundled snapshot, like 0027's index constituents, so nothing is fetched at run time and the
snapshot date travels with every result.

- **Source.** The Nasdaq Trader symbol directory: `nasdaqlisted.txt` (every NASDAQ listing)
  and `otherlisted.txt` (other venues, with an `Exchange` code). Both are public and keyless.
  `scripts/refresh_index_constituents.py` gains a `nyse-nasdaq` step and writes the list into
  `index_constituents.json` beside the existing indexes, with its own `as_of` and `source`.
- **Kept.** NASDAQ rows, and `otherlisted.txt` rows with `Exchange = N` (NYSE proper, A3).
- **Dropped.** `ETF = Y`, `Test Issue = Y`, and security names marked as a warrant, right,
  unit, or preferred (the directory's naming convention; the filter list is in the script and
  pinned by a test on a recorded copy of both files). About 6,000 names remain.
- **No cap band.** `options scan-report`, `options check`, `options liquid-universe` and
  `max-itm-call` default to no `--cap-min` and no `--cap-max`. A cap flag still narrows the
  universe. 0026's US-listing test still runs (`--market us`), as a guard on the snapshot.
- **Age.** `sobres doctor` gets an `nyse-nasdaq snapshot` line that warns past 90 days and
  names the refresh script as its fix.

Rejected: reading the directory at run time. It adds a provider, a doctor check, a failure mode
and a moving universe to every run. A dated bundled list gives the same answer for a rerun.
Rejected: NYSE American and NYSE Arca (A3). The owner named the NYSE.

## 2. Expiry (D5, recommended)

`after_10bd` from 0028 is unchanged: the earliest listed expiry with at least 10 sessions after
the release. If its bracket fails the spread gate, the name is skipped. No later expiry is tried.

Why this one: the position always closes by `S-1`, before the print, so the expiry only needs
to carry the pre-earnings IV build-up. An expiry 10 or more sessions after the release loses
little to time decay over an 8 to 9 session hold. The first weekly after the release would
gain more from the build-up, but would decay faster and hit the 30% stop more often. A fixed
rule with no fallback keeps the expiry "set beforehand" and the same in live use and replay.

## 3. Contract: the max in-the-money call (D4, D12)

On the `after_10bd` expiry, with `S0` the scan date's close, in cents:

```
max_itm = max { K : K < S0 }        0028's Largest ITM; always this strike (D12)
```

The bought contract is always 0028's `Largest ITM`. A strike equal to the close is at the money,
not in the money, so it is never bought; the strike below it is. 0028's three groups (exact ATM,
Largest ITM, Smallest OTM) are still computed and shown. With no strike below the close, the
row has 0028's `No Strike: Largest ITM` and nothing is bought.

| Close | Strikes | Bought |
|---|---|---|
| 101.30 | 95, 100, 102.5, 105 | 100 |
| 100.60 | 100, 101 | 100 |
| 100.00 | 99, 100, 101 | 99 (100 is at the money) |
| 94.00 | 95, 100 | none: `No Strike: Largest ITM` |

Rejected: the earlier reading of D4, the nearest strike within 1% of the close even when it is
above the close. The owner replaced it on 2026-10-14 (D12): an out-of-the-money call has no
intrinsic value and decays faster over the hold.

## 4. Liquidity gate (D2, D3)

`spread_ok(q) = round(100 · ask) − round(100 · bid) ≤ 5` on a valid quote (0018's validity:
positive bid, ask ≥ bid). It is applied to the **Largest ITM**, the **Smallest OTM**, and the
**bought contract**, at two points:

1. **Scan date**, on the closing NBBO already read for the report (no new request). A failure
   adds `Spread Wide: <group>` to Exclude Reason. Unlike other reasons it blanks nothing: the
   owners see the quotes that failed.
2. **Entry**, on the live NBBO read by `options check --at 12:00`. A failure is `skip`, reason
   `spread_wide` and the group.

A missing Smallest OTM (no strike above the close) fails the gate: there is nothing to check.

## 5. Timeline (D13, A2)

Owner decision of 2026-10-15 (D13), replacing D6 and A1: the report keeps 0028's timing and is
the list of that day's purchases, bought at that day's close.

```
S-11 close    options scan-report lists the event (T-11 BO, T-10 AC); bracket, max ITM,
              target price and gate at the close; candidates are bought at that close's mid
S-10 12:00 … S-2 15:00    exit checks at 12:00 and 15:00 each session
S-1  12:00    exit check
S-1  15:00    time exit, whatever the price
```

Worked example (October 2026; Columbus Day trades):

| Release | `S` | Report and entry: `S-11` close | Time exit `S-1` 15:00 |
|---|---|---|---|
| BO Wed 10/21 | Wed 10/21 | Tue 10/06 (T-11) | Tue 10/20 |
| AC Wed 10/21 | Thu 10/22 | Wed 10/07 (T-10) | Wed 10/21 (before the print) |

0028's membership (`report_date = session_before(S, 11)`) and its ramp window (`S-11` to
`S-1`) are unchanged. The target date stays `S-1`. Because the entry is the report's own close,
the gate, the target and the entry price all come from one closing NBBO: there is no separate
entry check.

Rejected: a scan after the `S-10` close and a 12:00 entry check on `S-9` (the first draft, D6
and A1). It put a day between the target and the entry and needed a live re-check of the gate.

## 6. Projected profit and exit levels (D7)

Fixed at entry and never recomputed:

```
target    = 0028 Target Call Price of the bought contract, from the report day's close and IV
P0        = entry price            (live: the price recorded; report and backtest: the closing mid)
M         = target − P0            max projected profit, per share
TP        = P0 + 0.75 · M          take-profit level
SL        = 0.70 · P0              stop level (30% loss)
```

`M ≤ 0` means the target is not above the entry: no entry, reason `No Projected Profit`.

At each check `c` after the entry, with `p_c` the price at `c` (A5: the mid):

1. `p_c ≥ TP` → `take_profit`
2. `p_c ≤ SL` → `stop_loss`
3. `c` is `S-1` 15:00 → `time_exit`
4. otherwise `hold`

The two levels cannot both hold, since `SL < P0 < TP` when `M > 0`. A gap past a level exits at
the price seen, and the overshoot is recorded (0018 EO4).

Worked example: target 6.00, entry mid 4.00, so `M = 2.00`, `TP = 5.50`, `SL = 2.80`.

| Check | Mid | Decision |
|---|---|---|
| S-10 12:00 | 4.30 | hold |
| S-10 15:00 | 5.10 | hold |
| S-9 12:00 | 5.50 | take_profit (equal to TP) |

With 2.80 at S-10 15:00 instead, the decision is `stop_loss`. With no level reached, the
position exits at `S-1` 15:00.

## 7. Live checks: `options check`

`sobres options check --at 12:00|15:00 [--as-of DATE] [--format ...]`.
Registry key `options.check`, typed result, CLI/API/UI from the declaration.

- **Exits only.** Entries are the scan report's candidates at its close (D13), so the check has
  no entry rows and no universe flags. JSON `buy` on the report carries the entry price, the
  take-profit and the stop (`excluded`, `no_quote`, `spread_wide` or `no_projected_profit` when
  a row is not a candidate).
- **Exits:** every open paper position recorded under `max-itm-call`, decided by section 6
  with its saved `target` and `P0`. A position recorded before 0031, with `--strategy none`,
  or with no target above its entry is `not_managed`.
- **Quote age.** Each row carries `quoted_at` and `age_min`, the quote's age at the check
  time. The provider reports no feed delay of its own, so the age is what the check can state.
  A quote more than 15 minutes old, or none, logs a WARNING and is labelled `stale`.
- **The time exit's date** is `S-1` of the position's event. If the calendar no longer has the
  event, the position's recorded exit deadline stands in.
- The command decides nothing on its own: it never records a position or a closure and never
  sends an order. The owner records with `options position record` and `close`, as now.
- `position record` stores `target_price` and `strategy` with the position (a forward-only
  migration; the conformance suite covers both columns and NULL for older rows). It defaults
  to `--strategy max-itm-call` and computes the target as the report did, from the report day's
  close; `--target-price` saves a value read off the Options Scanner instead, and
  `--strategy none` records a position the check never manages.

Scheduling is local (0021). The skill shows Windows Task Scheduler, cron and launchd entries
for 12:00 and 15:00 ET on weekdays; the command itself skips non-sessions with exit 0.

## 8. Intraday quotes on the options port

```python
def quote_at(self, contract_ids: Sequence[str], at: datetime, budget: RequestBudget) -> QuoteBatch
```

Returns, per contract, the NBBO at or before `at`, else the last trade at or before `at`, each
tagged with `source` (`nbbo`, `last_trade`) and `quoted_at`. `at` in the future or now is the
current snapshot. A new capability flag `intraday` says whether the source can answer at all.

- **Massive:** the NBBO from the quotes endpoint (`timestamp.lte`, newest first, limit 1) and,
  only when there is none, the last trade from the trades endpoint with the same query: one or
  two requests per contract. A current time reads the latest quote the plan's feed allows.
  `probe_entitlements` gains an `options intraday` line (the trades read), and `sobres doctor`
  shows it.
  Implementation note: the trades endpoint replaced the first draft's hourly aggregates. It
  answers "last trade at or before" exactly, where a bar close is only the last trade of an
  hour.
- **Fixture source:** recorded payloads under `tests/fixtures/`.
- **Conformance:** an `at` between two quotes returns the earlier one; no quote returns the last
  trade; neither returns nothing, never a zero.

## 9. Backtest universe: `options liquid-universe` (D9, A7)

A registry command that scans `nyse-nasdaq` today. For each name it reads the close, picks the
reference expiry (the earliest standard monthly at least 10 sessions out), and applies section 4
to that expiry's Largest ITM and Smallest OTM on the last closing NBBO. Its output is
`<out>/<R>.json`: the date, the index snapshot date, the reference-expiry rule, the passing
tickers, and the failures counted by reason. It reads about three requests per name under
0025's budget, checkpoints every 100 names, and resumes from the checkpoint.

`backtest run max-itm-call-v1 --universe-file F` restricts events to F's tickers. The run
manifest records F's path, date and hash. Without `--universe-file` the run exits 2 and names
the command that makes one.

## 10. Strategy `max-itm-call` v1 (replay)

A new kind in `core/backtest_lab/max_itm_call.py`, pure, reading through 0030's
`PointInTimeView`. `bracket-call-v1` is untouched.

- **Event selection:** confirmed events with a known session whose ticker is in the universe
  file, with 0028's dividend and three-event history rules.
- **Contract:** section 3, at the `S-11` close, on `after_10bd`.
- **Entry (D13):** at the close of `S - entry_offset`, as-is 11 (the report's own close), at
  its closing mid; `entry_offset` searches 9 to 11. A later close is allowed, an earlier one
  is not: the contract and target come from the `S-11` close.
- **Spread gate:** not re-tested; the universe file stands in for it, and the report says so.
- **Prices at a check (D10):** mid of the NBBO at or before the check, else the last trade at or
  before it (`quote_at`). With no `intraday` capability, every exit check is a session's close,
  and every trade and the report headline say `price_basis: daily_close`.
- **Fills (A6):** entry at `P0 + 0.025`, exit at `p_c − 0.025`, plus $0.65 commission per
  contract per side. Levels compare the mid, not the fill. A `fill = mid_raw` sensitivity drops
  the half-spread and is labelled as such.
- **Fill timing:** a level seen at a check fills at that check's price. This differs from 0030
  design 4 (a stop seen at a close fills at the next close). There, the close revealed the
  level after trading ended. Here the check happens during trading, and the live owner sells at
  that check. The gate keeps the spread to $0.05, which the half-spread cost covers.
- **Missing price at a check:** the check is skipped and counted. A missing `S-1` 15:00 uses
  0030's missing-exit loss bound.

Worked trade (section 6's example, take-profit at 5.50): entry fill 4.025, exit fill 5.475,
P&L per contract `(5.475 − 4.025) · 100 − 2 · 0.65 = 143.70`. Stopped at 2.80 instead:
`(2.775 − 4.025) · 100 − 1.30 = −126.30`. These are per contract. At a 4.025 fill the
sizing rule (section 11) buys 3 contracts for 1,207.50, so the take-profit trade makes
`(5.475 − 4.025) · 300 − 6 · 0.65 = 431.10`.

The strategy file `strategies/max-itm-call-v1.toml` declares these defaults as `as_is`, with
search ranges for `take_profit_share` (0.50–1.00), `stop_loss` (0.20–0.50) and `entry_offset`
(9–11, entry at that session's close), so 0030's optimizer can study them without changing the
registered default. Under D13 the as-is entry is 11, the report's own close; an offset above 11
would enter before the close that fixes the contract and the target.

## 11. Sizing: at least $1,000 per trade (D11)

In the backtest only, with `f = P0 + 0.025` the entry fill per share and `c = round(10000 · f)`
the premium of one contract in cents:

```
n = ceil(100000 / c)        the fewest whole contracts whose premium reaches $1,000
```

The $1,000 is premium; commissions are charged on top (A8). No trade is skipped for its size.
Each trade stands alone: there is no sleeve, per-name cap or cash limit for this strategy, and
0018's sizing modes do not apply to it.

| Fill | n | Premium |
|---|---|---|
| 0.495 | 21 | 1,039.50 |
| 2.475 | 5 | 1,237.50 |
| 2.50 | 4 | 1,000.00 |
| 4.025 | 3 | 1,207.50 |
| 9.975 | 2 | 1,995.00 |
| 10.025 | 1 | 1,002.50 |
| 12.00 | 1 | 1,200.00 |

The premium is always at least $1,000 but can be almost $2,000, when one contract costs just
under $1,000 (9.975 above). Trades are therefore unequal, so the report shows each trade's
premium and return on premium, and the premium-weighted return (total P&L over total premium)
next to the per-trade statistics.

Rejected: weighting trades by their cash value (the owner's first thought, withdrawn).
Rejected: $1,000 ± 5% with skips outside the band (the owner's second rule, replaced). Whole
contracts leave most prices from $3 to $10 with no size in the band.

## 12. Placement

| What | Where |
|---|---|
| Max ITM selection, gate, levels, decisions | `core/options/max_itm.py` (pure) |
| Membership offset | `core/options/calendar.py` (`REPORT_OFFSET = 10`) |
| Replay | `core/backtest_lab/max_itm_call.py` |
| `quote_at`, capability, Massive and fixture adapters | `data/options/` |
| Snapshot | `data/index_constituents.json`, `scripts/refresh_index_constituents.py` |
| `options check`, `options liquid-universe` | `cli/commands/options.py` (adapters only) |
| Migration | `data/storage/` migrations, conformance suite |

## 13. Alternatives rejected

- **A percentage spread gate.** The owner chose $0.05 in cents (D2). 0018's sensitivity table
  still shows the percent thresholds.
- **Re-testing past spreads in the backtest.** There are no historical bid/ask quotes for most
  of the history the owners have (D10). Pretending would hide the bias, not fix it.
- **Hourly checks.** The owner first asked for hourly, then chose 12:00 and 15:00 (D8). Two
  checks need under a third of the requests and still catch a midday move.
- **Recomputing the target each day.** D7 fixes it at entry, so a falling IV cannot move the
  target out of reach after the fact.

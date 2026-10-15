# backtesting-harness. delta (0031)

## ADDED Requirements

### Requirement: Today's liquid universe

`options liquid-universe` SHALL be a registry command that scans `nyse-nasdaq` on the last
closing NBBO, applies the $0.05 gate to the Largest ITM and Smallest OTM calls on the earliest
standard monthly expiry 10 or more sessions after the scan date, and writes `<out>/<R>.json`
holding the date, the index snapshot date, the expiry rule, the passing tickers and the failures
counted by reason. It SHALL respect 0025's request budget and resume from its checkpoint.

#### Scenario: MX12 Liquidity scan
- **WHEN** it runs on 2026-10-14 over a fixture of three names: A with both calls at $0.05 wide, B with a Smallest OTM $0.07 wide, and C with no listed monthly 10 sessions out
- **THEN** the file SHALL list A only, with `spread_wide` 1 and `no_expiry` 1, and the reference expiry 2026-11-20
- **AND** a run stopped after B and restarted SHALL read no request for A or B again

### Requirement: The backtest uses the liquid universe

`backtest run` of `max-itm-call-v1` SHALL require `--universe-file` and SHALL admit only that
file's tickers. The manifest SHALL record the file's path, date and hash, and the report's
headline SHALL state that the universe was chosen by today's spreads, which leaves out names that
were liquid in the past and are not now, so results may look better than live trading.

#### Scenario: MX13 Universe file required and stated
- **WHEN** the run starts without `--universe-file`, and again with the MX12 file
- **THEN** the first SHALL exit 2 naming `options liquid-universe`, and the second SHALL replay only A's events
- **AND** the report's first section SHALL carry the survivorship statement and the file's date

### Requirement: Prices at the 12:00 and 15:00 checks

The replay SHALL price each check with the mid of the NBBO at or before it, else the last trade
at or before it, from `quote_at`, and SHALL record each price's source. With no `intraday`
capability every exit check SHALL be a session's close (the entry is the `S-11` close either
way, D13), label every trade and the report headline `price_basis: daily_close`,
and log one WARNING. A check with no price SHALL be skipped and counted.

#### Scenario: MX14 Mid, last, daily
- **WHEN** a replayed event closes 3.95 / 4.05 on `S-11`, has only a trade at 4.30 before 15:00 on `S-10`, and no price at 12:00 on `S-10`
- **THEN** the entry mark SHALL be the 4.00 closing mid, the `S-10` 15:00 mark 4.30 (`last_trade`), and the `S-10` 12:00 check SHALL be skipped and counted
- **AND** the same run on a source without `intraday` SHALL be labelled `daily_close` throughout

### Requirement: Fills with costs on

Replay fills SHALL be the check's mark plus $0.025 on entry and minus $0.025 on exit, with
$0.65 commission per contract per side, and SHALL execute at the check that saw the level.
Levels SHALL compare marks, not fills. A `mid_raw` sensitivity SHALL drop the half-spread and be
labelled as such.

#### Scenario: MX15 Known-answer trade
- **WHEN** the MX6 trade replays: entry mark 4.00, take-profit seen at a mark of 5.50
- **THEN** the fills SHALL be 4.025 and 5.475 and the P&L per contract SHALL be 143.70
- **AND** the MX7 stop at a mark of 2.80 SHALL give −126.30

### Requirement: At least $1,000 per trade, with the fewest contracts

Each `max-itm-call` trade SHALL buy the smallest whole number of contracts `n ≥ 1` whose premium
`100 · n · fill` is at least $1,000, computed in cents. No trade SHALL be skipped for its size.
Commissions SHALL be charged on top and SHALL not count toward the $1,000. No sleeve, per-name
cap or cash limit SHALL apply.

#### Scenario: MX18 Fewest contracts reaching $1,000
- **WHEN** entry fills are 0.495, 2.475, 2.50, 4.025, 9.975, 10.025 and 12.00
- **THEN** the sizes SHALL be 21, 5, 4, 3, 2, 1 and 1, with premiums 1,039.50, 1,237.50, 1,000.00, 1,207.50, 1,995.00, 1,002.50 and 1,200.00

### Requirement: Dollar results of sized trades

Because trade sizes differ, the `max-itm-call` report SHALL give each trade's premium, dollar
P&L and return on premium, the totals, the premium-weighted return (total P&L over total
premium), the peak number of open trades and the peak premium deployed.

#### Scenario: MX19 Totals over unequal premiums
- **WHEN** the MX18 trades are replayed
- **THEN** the report SHALL show a total premium of 8,682.00 over 7 trades
- **AND** the premium-weighted return SHALL equal total dollar P&L divided by 8,682.00

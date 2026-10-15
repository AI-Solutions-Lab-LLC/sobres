# options-check. delta (0031)

## ADDED Requirements

### Requirement: Checks at 12:00 and 15:00 ET

`options check` SHALL be a registry command (`options.check`) taking `--at` with the values
`12:00` and `15:00` only, `--as-of`, `--tickers` and `--format table|json|csv`. It SHALL read
current quotes through the options port and SHALL never record a position, record a closure or
send an order. Run on a non-session it SHALL exit 0 and say so.

#### Scenario: MX10 Two check times only
- **WHEN** `options check --at 13:00` runs, or `options check --at 15:00` runs on Saturday 2026-10-17
- **THEN** the first SHALL exit 2 naming `12:00` and `15:00`, and the second SHALL exit 0 stating that 2026-10-17 is not a session
- **AND** the CLI/API parity suite SHALL find a route and a form for `options.check`

### Requirement: Entry decisions at 12:00

At `--at 12:00`, the check SHALL list every event whose entry session `S-9` is today, each with
`enter` (and its `P0` at the live mid, the ask, the take-profit and stop levels) or `skip` with
`spread_wide`, `no_projected_profit` or `no_quote`. Each row SHALL carry `quoted_at` and the
feed's delay, and a quote more than 15 minutes from the check time SHALL be labelled `stale`
and log one WARNING.

#### Scenario: MX11 Enter, skip and stale
- **WHEN** at 12:00 on 2026-10-08 the BO 2026-10-21 name's bracket quotes within $0.05 with target 6.00 and mid 4.00, a second name's Largest ITM quotes 3.30 / 3.36, and a third's quote is stamped 11:40
- **THEN** the first SHALL be `enter` with `P0` 4.00, take-profit 5.50 and stop 2.80, the second `skip` / `spread_wide`, and the third SHALL be labelled `stale`
- **AND** stdout SHALL be identical at every log level

### Requirement: Exit decisions for open positions

At either time, the check SHALL decide every open paper position recorded under
`max-itm-call` from the target and entry price saved when it was recorded, as `hold`,
`take_profit`, `stop_loss` or `time_exit`. `options position record` SHALL save the target
price and the strategy with the position; a position recorded before 0031 SHALL be listed as
`not_managed` and never decided.

#### Scenario: MX16 Saved levels drive the decision
- **WHEN** a position recorded at 4.00 with saved target 6.00 shows a mid of 5.60 at the 15:00 check, and a pre-0031 position is open
- **THEN** the first SHALL be `take_profit`, and the second SHALL be `not_managed`
- **AND** the store SHALL be unchanged after the check
